"""WhatsApp randevu hatırlatması: izin, 1 saat kuralı, tek gönderim, görev adresi. Meta'ya gerçek istek atılmaz."""
from datetime import timedelta

import pytest

import db
import whatsapp
import zaman
from conftest import SABIT_AN


@pytest.fixture
def ortam(client, test_db, monkeypatch):
    """İzinli öğrenci A, izinsiz öğrenci B, bir çamaşır makinesi; Meta isteği taklit edilir."""
    monkeypatch.setenv("CRON_KEY", "gizli")
    monkeypatch.setenv("WA_TOKEN", "token")
    monkeypatch.setenv("WA_PHONE_ID", "123")
    giden = []

    def sahte_istek(govde):
        if govde["to"] in ortam_hatali:
            raise OSError("zaman aşımı")
        giden.append(govde)

    ortam_hatali = set()
    monkeypatch.setattr(whatsapp, "_istek", sahte_istek)

    ogrenciler = {}
    for harf, tel in (("A", "0555 000 00 01"), ("B", "05550000002")):
        ogrenciler[harf] = test_db.execute(
            "INSERT INTO students (student_name, student_surname, student_phone_no, student_mail, room_no, student_password_hash)"
            " VALUES (?, 'Test', ?, ?, 'A-1', 'x')", (f"Ogrenci{harf}", tel, f"{harf.lower()}@test.co")).lastrowid
    w = test_db.execute("INSERT INTO machines (machine_no, machine_type) VALUES (2, 'washer')").lastrowid
    test_db.commit()
    db.whatsapp_onayi_yaz(ogrenciler["A"], True)
    return {"client": client, "db": test_db, "giden": giden, "hatali": ortam_hatali, "w": w, **ogrenciler}


def randevu(o, ogrenci, baslangic, olusturma=None, status="active"):
    olusturma = olusturma or baslangic - timedelta(days=1)
    rid = o["db"].execute(
        "INSERT INTO appointments (student_id, machine_id, start_time, end_time, program, status, created_at, check_in_at)"
        " VALUES (?, ?, ?, ?, 'colored', ?, ?, ?)",
        (ogrenci, o["w"], zaman.metin(baslangic), zaman.metin(baslangic + timedelta(hours=1)), status, zaman.metin(olusturma),
         zaman.metin(baslangic))
    ).lastrowid
    o["db"].commit()
    return rid


def gorev(o, anahtar="gizli"):
    return o["client"].post("/gorev/hatirlatmalar", headers={"X-Cron-Key": anahtar})


# ---- Telefon biçimi ----
@pytest.mark.parametrize("girdi", ["05551234567", "0555 123 45 67", "+90 555 123 45 67", "905551234567"])
def test_numara_bicimi(girdi):
    assert whatsapp.numara(girdi) == "905551234567"


# ---- Görev adresi ----
def test_cron_key_yanlissa_404(ortam):
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=30))
    assert gorev(ortam, "yanlis").status_code == 404 and ortam["giden"] == []


def test_cron_key_yoksa_404(ortam, monkeypatch):
    monkeypatch.delenv("CRON_KEY")
    assert gorev(ortam, "").status_code == 404


# ---- Kimlere, ne zaman gider ----
def test_izinli_ogrenciye_sablon_gider(ortam):
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=60))          # 25.11 Çarşamba 13:00
    res = gorev(ortam)
    assert res.status_code == 200 and res.get_json() == {"gonderilen": 1, "hata": 0}
    (mesaj,) = ortam["giden"]
    assert mesaj["to"] == "905550000001"
    assert mesaj["template"]["name"] == "randevu_hatirlatma" and mesaj["template"]["language"]["code"] == "tr"
    degerler = [p["text"] for p in mesaj["template"]["components"][0]["parameters"]]
    assert degerler == ["25.11 Çarşamba 13:00", "Çamaşır makinesi 2"]


@pytest.mark.parametrize("dakika", [61, 0, -30])   # henüz erken / şimdi başladı / geçmiş
def test_pencere_disindakine_gitmez(ortam, dakika):
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=dakika))
    gorev(ortam)
    assert ortam["giden"] == []


def test_izinsiz_ogrenciye_gitmez(ortam):
    randevu(ortam, ortam["B"], SABIT_AN + timedelta(minutes=30))
    gorev(ortam)
    assert ortam["giden"] == []


def test_iptal_edilene_gitmez(ortam):
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=30), status="cancelled")
    gorev(ortam)
    assert ortam["giden"] == []


def test_son_bir_saatte_alinan_randevuya_gitmez(ortam):
    bas = SABIT_AN + timedelta(minutes=50)
    randevu(ortam, ortam["A"], bas, olusturma=bas - timedelta(minutes=59))
    gorev(ortam)
    assert ortam["giden"] == []


def test_iki_kez_calisinca_tek_mesaj(ortam):
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=30))
    gorev(ortam)
    gorev(ortam)
    assert len(ortam["giden"]) == 1


def test_izin_kapatilinca_gitmez(ortam):
    db.whatsapp_onayi_yaz(ortam["A"], False)
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=30))
    gorev(ortam)
    assert ortam["giden"] == []


def test_bir_hata_digerlerini_durdurmaz(ortam):
    db.whatsapp_onayi_yaz(ortam["B"], True)
    ortam["hatali"].add("905550000001")
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=20))
    randevu(ortam, ortam["B"], SABIT_AN + timedelta(minutes=40))
    res = gorev(ortam)
    assert res.status_code == 200 and res.get_json() == {"gonderilen": 1, "hata": 1}
    assert [m["to"] for m in ortam["giden"]] == ["905550000002"]


def test_gorev_csrf_acikken_de_calisir(ortam, monkeypatch):
    from app import app
    monkeypatch.setitem(app.config, "CSRF_ACIK", True)
    randevu(ortam, ortam["A"], SABIT_AN + timedelta(minutes=30))
    assert gorev(ortam).status_code == 200 and len(ortam["giden"]) == 1


# ---- Profil: izin kutusu ----
def _giris(client, email="p@test.co"):
    client.post("/kayit", data={"first_name": "P", "last_name": "Q", "email": email, "phone": "05550000009", "room": "A-1",
                                "password": "password123", "confirm_password": "password123", "kvkk": "1"})
    client.post("/giris", data={"email": email, "password": "password123"})


def test_profilden_whatsapp_izni_acilir_ve_kapanir(client, test_db):
    _giris(client)
    temel = {"first_name": "P", "last_name": "Q", "phone": "05550000009", "room": "A-1"}
    izin = lambda: test_db.execute("SELECT whatsapp_onay_at FROM students WHERE student_mail = 'p@test.co'").fetchone()[0]
    assert izin() is None                                                   # varsayılan kapalı
    assert 'name="whatsapp"' in client.get("/profil/duzenle").get_data(as_text=True)
    client.post("/profil/duzenle", data={**temel, "whatsapp": "1"})
    assert izin() == "2026-11-25 12:00:00"
    client.post("/profil/duzenle", data={**temel, "whatsapp": "1"})        # açıkken tekrar kaydetmek izin anını değiştirmez
    assert izin() == "2026-11-25 12:00:00"
    client.post("/profil/duzenle", data=temel)
    assert izin() is None


def test_kvkk_whatsapp_aktarimini_anlatir(client):
    html = client.get("/kvkk").get_data(as_text=True)
    assert "WhatsApp" in html and "Meta" in html


def test_hesap_silinince_whatsapp_izni_kalkar(client, test_db):
    _giris(client)
    client.post("/profil/duzenle", data={"first_name": "P", "last_name": "Q", "phone": "05550000009", "room": "A-1", "whatsapp": "1"})
    client.post("/profil/sil", data={"password": "password123"})
    assert test_db.execute("SELECT whatsapp_onay_at FROM students").fetchone()[0] is None
