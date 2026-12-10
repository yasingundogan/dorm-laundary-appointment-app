"""E-posta doğrulama, şifre sıfırlama/değiştirme, oturum kapatma, giriş kilidi, görevli paneli, check-in,
kurutma hakkı, çamaşırhane değişimi, görev adresi ve makineler sayfasındaki yeni yönlendirmeler."""
import re
from datetime import timedelta

import pytest

from app import app
from conftest import SABIT_AN, randevu_ekle
import db
import zaman

SIFRE = "password123"


def kayit(client, email="a@test.co", phone="05550000001", oda=None):
    data = {"first_name": "Ayse", "last_name": "Kaya", "email": email, "phone": phone, "room": "A-1",
            "password": SIFRE, "confirm_password": SIFRE, "kvkk": "1"}
    if oda:
        data["laundry_room_id"] = oda
    return client.post("/kayit", data=data)


def giris(client, email="a@test.co", sifre=SIFRE, ip="127.0.0.1"):
    return client.post("/giris", data={"email": email, "password": sifre}, environ_base={"REMOTE_ADDR": ip})


def girisli(client):
    with client.session_transaction() as sess:
        return "student_id" in sess


def baglanti(kutu, yol):
    """Son e-postadaki /dogrula/... ya da /sifre-sifirla/... bağlantısının yolu."""
    return re.search(rf"http://localhost(/{yol}/\S+)", kutu[-1][2]).group(1)


def sid(test_db, email="a@test.co"):
    return test_db.execute("SELECT student_id FROM students WHERE student_mail = ?", (email,)).fetchone()[0]


@pytest.fixture
def makineler(test_db):
    w = test_db.execute("INSERT INTO machines (machine_no, machine_type) VALUES (1, 'washer')").lastrowid
    d = test_db.execute("INSERT INTO machines (machine_no, machine_type) VALUES (1, 'dryer')").lastrowid
    test_db.commit()
    return {"washer": w, "dryer": d}


# ---- E-posta doğrulama ----
@pytest.mark.dogrulamasiz
def test_dogrulanmadan_giris_yapilamaz_baglantiyla_acilir(client, test_db, eposta_kutusu):
    html = kayit(client).headers["Location"]
    assert html.endswith("/giris")
    assert eposta_kutusu[-1][0] == "a@test.co" and "doğrula" in eposta_kutusu[-1][1]

    res = giris(client)
    assert "henüz doğrulamadın" in res.get_data(as_text=True) and "yeniden gönder" in res.get_data(as_text=True)
    assert not girisli(client)

    res = client.get(baglanti(eposta_kutusu, "dogrula"), follow_redirects=True)
    assert "E-posta adresin doğrulandı" in res.get_data(as_text=True)
    giris(client)
    assert girisli(client)


@pytest.mark.dogrulamasiz
def test_gecersiz_dogrulama_baglantisi(client, test_db):
    kayit(client)
    res = client.get("/dogrula/sahte-token", follow_redirects=True)
    assert "geçersiz ya da süresi dolmuş" in res.get_data(as_text=True)
    assert test_db.execute("SELECT email_dogrulandi_at FROM students").fetchone()[0] is None


@pytest.mark.dogrulamasiz
def test_yanlis_sifreyle_dogrulanmamis_oldugu_soylenmez(client, test_db):
    kayit(client)
    assert "doğrulamadın" not in giris(client, sifre="yanlis-sifre").get_data(as_text=True)


@pytest.mark.dogrulamasiz
def test_dogrulama_yeniden_gonderilir_dakikada_bir(client, test_db, eposta_kutusu, monkeypatch):
    kayit(client)
    client.post("/dogrulama-gonder", data={"email": "a@test.co"})
    assert len(eposta_kutusu) == 1                                    # kayıttan hemen sonra: yeni e-posta yok
    monkeypatch.setattr(zaman, "simdi", lambda: SABIT_AN + timedelta(minutes=2))
    client.post("/dogrulama-gonder", data={"email": "a@test.co"})
    client.post("/dogrulama-gonder", data={"email": "yok@test.co"})  # kayıtsız adrese gitmez
    assert [e[0] for e in eposta_kutusu] == ["a@test.co", "a@test.co"]


# ---- Şifre sıfırlama ----
def test_sifre_sifirlama_akisi(client, test_db, eposta_kutusu, monkeypatch):
    kayit(client)
    monkeypatch.setattr(zaman, "simdi", lambda: SABIT_AN + timedelta(minutes=2))  # kayıt e-postasından 1 dk sonra
    diger = app.test_client()
    giris(diger)
    assert girisli(diger)

    res = client.post("/sifremi-unuttum", data={"email": "a@test.co"}, follow_redirects=True)
    assert "bir hesap varsa" in res.get_data(as_text=True)
    yol = baglanti(eposta_kutusu, "sifre-sifirla")
    assert client.get(yol).status_code == 200

    res = client.post(yol, data={"password": "yenisifre1", "confirm_password": "baska12345"})
    assert res.status_code == 400 and "eşleşmiyor" in res.get_data(as_text=True)
    client.post(yol, data={"password": "yenisifre1", "confirm_password": "yenisifre1"})

    assert "hatalı" in giris(client).get_data(as_text=True)              # eski şifre artık geçmez
    giris(client, sifre="yenisifre1")
    assert girisli(client)
    diger.get("/profil")
    assert not girisli(diger)                                             # başka cihazdaki oturum kapandı
    res = client.get(yol, follow_redirects=True)                          # bağlantı tek kullanımlık
    assert "daha önce kullanılmış" in res.get_data(as_text=True)


def test_kayitsiz_adrese_sifirlama_gitmez_ama_ayni_mesaj(client, test_db, eposta_kutusu):
    eposta_kutusu.clear()
    res = client.post("/sifremi-unuttum", data={"email": "yok@test.co"}, follow_redirects=True)
    assert "bir hesap varsa" in res.get_data(as_text=True) and eposta_kutusu == []


def test_giris_sayfasinda_sifremi_unuttum_baglantisi(client):
    html = client.get("/giris").get_data(as_text=True)
    assert 'href="/sifremi-unuttum"' in html and "Yurt görevlisine başvur" not in html


# ---- Şifre değiştirme ve oturumlar ----
def test_profilden_sifre_degisince_diger_oturumlar_kapanir(client, test_db):
    kayit(client)
    giris(client)
    diger = app.test_client()
    giris(diger)

    res = client.post("/profil/sifre", data={"current_password": "yanlis", "password": "yenisifre1",
                                             "confirm_password": "yenisifre1"}, follow_redirects=True)
    assert "Mevcut şifren yanlış" in res.get_data(as_text=True)
    client.post("/profil/sifre", data={"current_password": SIFRE, "password": "yenisifre1", "confirm_password": "yenisifre1"})

    assert client.get("/profil").status_code == 200                       # bu oturum açık kalır
    assert diger.get("/profil").status_code == 302                        # diğeri kapandı


def test_silinen_hesabin_diger_cihazdaki_oturumu_kapanir(client, test_db, makineler):
    kayit(client)
    giris(client)
    diger = app.test_client()
    giris(diger)
    client.post("/profil/sil", data={"password": SIFRE})

    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    diger.post("/randevu", data={"machine_id": makineler["dryer"], "start_time": zaman.metin(yarin)})
    assert test_db.execute("SELECT COUNT(*) FROM appointments").fetchone()[0] == 0
    assert not girisli(diger)


# ---- Giriş kilidi ----
def test_baskasi_yanlis_sifreyle_hesabi_kilitleyemez(client, test_db):
    kayit(client)
    for _ in range(5):
        giris(client, sifre="yanlis", ip="10.0.0.9")                      # saldırgan
    assert giris(client, ip="10.0.0.9").status_code == 429
    giris(client, ip="10.0.0.1")                                          # öğrencinin kendi bağlantısı
    assert girisli(client)


def test_ayni_ipden_cok_hesaba_deneme_sinirlanir(client, test_db):
    for i in range(20):
        giris(client, email=f"kisi{i}@test.co", sifre="Sifre123", ip="10.0.0.9")
    assert giris(client, email="baska@test.co", ip="10.0.0.9").status_code == 429


# ---- Giriş yapmış kullanıcı yönlendirmesi ----
def test_girisliyken_ana_sayfa_ve_giris_makinelere_gider(client, test_db):
    assert client.get("/").headers["Location"].endswith("/giris")
    kayit(client)
    giris(client)
    assert client.get("/").headers["Location"].endswith("/makineler")
    assert client.get("/giris").headers["Location"].endswith("/makineler")


# ---- Görevli paneli ----
@pytest.fixture
def gorevli_ortam(client, test_db, makineler):
    """Öğrenci A arıza bildirmiş ve yarın için randevusu var; görevli G giriş yapmış."""
    ogrenci = app.test_client()
    kayit(ogrenci)
    giris(ogrenci)
    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    rid = randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin, "colored")
    ogrenci.post(f"/makine/{makineler['washer']}/ariza", data={"description": "Su boşaltmıyor"})
    report_id = test_db.execute("SELECT report_id FROM fault_reports").fetchone()[0]

    kayit(client, "g@test.co", "05550000002")
    assert db.gorevli_yap("g@test.co")
    giris(client, "g@test.co")
    return {"rid": rid, "report_id": report_id, "ogrenci": ogrenci}


def test_gorevli_olmayan_paneli_goremez(client, test_db):
    kayit(client)
    giris(client)
    assert client.get("/gorevli").status_code == 404
    assert "Görevli</span>" not in client.get("/makineler").get_data(as_text=True)


def test_gorevli_girisi_panele_gider(client, gorevli_ortam):
    assert client.get("/").headers["Location"].endswith("/gorevli")
    assert client.get("/giris").headers["Location"].endswith("/gorevli")


def test_gorevli_randevu_alamaz_ve_siraya_giremez(client, test_db, makineler, gorevli_ortam):
    """Düğme gizli olsa da istek elle gönderilebilir: engel sunucuda olmalı."""
    yarin = SABIT_AN + timedelta(days=1)
    html = client.post("/randevu", follow_redirects=True, data={
        "machine_id": makineler["dryer"], "start_time": zaman.metin(yarin.replace(hour=14))}).get_data(as_text=True)
    assert "Görevli hesabıyla randevu alınamaz." in html
    # Yarın 10:00 çamaşır makinesi öğrencide dolu: görevli sıraya da giremez
    client.post("/sira", data={"machine_id": makineler["washer"], "start_time": zaman.metin(yarin.replace(hour=10))})
    gorevli_id = test_db.execute("SELECT student_id FROM students WHERE student_mail = 'g@test.co'").fetchone()[0]
    assert test_db.execute("SELECT count(*) FROM appointments WHERE student_id = ?", (gorevli_id,)).fetchone()[0] == 0
    assert test_db.execute("SELECT count(*) FROM waitlist WHERE student_id = ?", (gorevli_id,)).fetchone()[0] == 0

    sayfa = client.get(f"/makineler?gun={yarin:%Y-%m-%d}&saat=14").get_data(as_text=True)
    assert "için randevu al" not in sayfa and "Haftalık" not in sayfa
    assert "Arıza bildir" in sayfa


def test_gorevli_arizayi_onaylar_randevu_iptal_ve_bildirim(client, test_db, makineler, gorevli_ortam):
    html = client.get("/gorevli").get_data(as_text=True)
    assert "Su boşaltmıyor" in html and "Ayse Kaya" in html and "Görevli</span>" in html
    client.post(f"/gorevli/ariza/{gorevli_ortam['report_id']}/onayla")

    assert test_db.execute("SELECT out_of_order FROM machines WHERE machine_id = ?", (makineler["washer"],)).fetchone()[0] == 1
    assert test_db.execute("SELECT status FROM fault_reports").fetchone()[0] == "confirmed"
    assert test_db.execute("SELECT status FROM appointments WHERE appointment_id = ?",
                           (gorevli_ortam["rid"],)).fetchone()[0] == "cancelled"
    html = gorevli_ortam["ogrenci"].get("/bildirimler").get_data(as_text=True)
    assert "Randevun iptal edildi" in html and "arızalandı" in html

    client.post(f"/gorevli/makine/{makineler['washer']}/onarildi")
    assert test_db.execute("SELECT out_of_order FROM machines WHERE machine_id = ?", (makineler["washer"],)).fetchone()[0] == 0


def test_gorevli_arizayi_reddeder(client, test_db, makineler, gorevli_ortam):
    client.post(f"/gorevli/ariza/{gorevli_ortam['report_id']}/reddet")
    assert test_db.execute("SELECT status FROM fault_reports").fetchone()[0] == "rejected"
    assert test_db.execute("SELECT out_of_order FROM machines WHERE machine_id = ?", (makineler["washer"],)).fetchone()[0] == 0


def test_gorevli_baska_camasirhaneyi_yonetemez(client, test_db, gorevli_ortam):
    test_db.execute("INSERT INTO laundry_rooms (laundry_room_id, dorm_name, block_name) VALUES (2, 'Merkez Yurdu', 'B Blok')")
    test_db.execute("UPDATE students SET laundry_room_id = 2 WHERE student_mail = 'g@test.co'")
    test_db.commit()
    assert client.post(f"/gorevli/ariza/{gorevli_ortam['report_id']}/onayla").status_code == 404
    assert client.post(f"/gorevli/ariza/{gorevli_ortam['report_id']}/reddet").status_code == 404


# ---- Kullanım istatistikleri (WP-09) ----
def test_gorevli_panelinde_istatistikler_gorunur(client, test_db, makineler, gorevli_ortam):
    html = client.get("/gorevli").get_data(as_text=True)
    assert "Kullanım istatistikleri" in html
    assert "Saatlere göre randevular" in html and "10:00" in html     # fixture'daki randevu yarın 10:00
    assert "Makine başına tamamlanan randevu" in html and "Kurutma 1" in html  # hiç kullanılmayan makine de listede


def test_iptal_ozeti_ariza_iptalini_ve_baska_camasirhaneyi_saymaz(client, test_db, makineler):
    kayit(client)
    ogrenci = sid(test_db)
    yarin = (SABIT_AN + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    gec = randevu_ekle(test_db, ogrenci, makineler["washer"], yarin.replace(hour=10), "colored")
    erken = randevu_ekle(test_db, ogrenci, makineler["washer"], yarin.replace(hour=12), "colored")
    ariza = randevu_ekle(test_db, ogrenci, makineler["washer"], yarin.replace(hour=14), "colored")
    randevu_ekle(test_db, ogrenci, makineler["washer"], yarin.replace(hour=16), "colored", status="no_show")
    iptal = "UPDATE appointments SET status = 'cancelled', cancel_reason = ?, cancelled_at = ? WHERE appointment_id = ?"
    test_db.execute(iptal, ("student", zaman.metin(yarin.replace(hour=10) - timedelta(minutes=10)), gec))
    test_db.execute(iptal, ("student", zaman.metin(yarin.replace(hour=12) - timedelta(hours=3)), erken))
    test_db.execute(iptal, ("out_of_order", zaman.metin(yarin.replace(hour=14) - timedelta(minutes=5)), ariza))
    # Başka çamaşırhanedeki randevu bu görevlinin istatistiğine girmez
    test_db.execute("INSERT INTO laundry_rooms (laundry_room_id, dorm_name, block_name) VALUES (2, 'Merkez Yurdu', 'B Blok')")
    b_makine = test_db.execute("INSERT INTO machines (laundry_room_id, machine_no, machine_type) VALUES (2, 1, 'washer')").lastrowid
    test_db.commit()
    randevu_ekle(test_db, ogrenci, b_makine, yarin.replace(hour=18), "colored", status="no_show")

    ozet = db.iptal_ozeti(1)
    assert (ozet["toplam"], ozet["iptal"], ozet["son_dakika"], ozet["gelmedi"]) == (4, 2, 1, 1)


def test_istatistikler_bos_camasirhanede_bozulmaz(client, test_db, makineler, gorevli_ortam):
    test_db.execute("DELETE FROM appointments")
    test_db.commit()
    html = client.get("/gorevli").get_data(as_text=True)
    assert "Henüz randevu yok." in html and "None" not in html

def test_ariza_fotografini_yalnizca_kendi_gorevlisi_gorur(client, test_db, gorevli_ortam, tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, "UPLOAD_DIR", str(tmp_path))
    (tmp_path / "f.png").write_bytes(b"\x89PNG\r\n\x1a\nfoto")
    test_db.execute("UPDATE fault_reports SET photo_path = 'f.png'")
    test_db.commit()
    adres = f"/gorevli/ariza/{gorevli_ortam['report_id']}/foto"

    res = client.get(adres)
    assert res.status_code == 200 and res.data == b"\x89PNG\r\n\x1a\nfoto"
    assert gorevli_ortam["ogrenci"].get(adres).status_code == 404          # öğrenci (bildiren bile olsa) göremez
    test_db.execute("INSERT INTO laundry_rooms (laundry_room_id, dorm_name, block_name) VALUES (2, 'Merkez Yurdu', 'B Blok')")
    test_db.execute("UPDATE students SET laundry_room_id = 2 WHERE student_mail = 'g@test.co'")
    test_db.commit()
    assert client.get(adres).status_code == 404                              # başka çamaşırhanenin görevlisi göremez


def test_gorevli_yap_komutu(test_db, client):
    kayit(client)
    runner = app.test_cli_runner()
    assert runner.invoke(args=["gorevli-yap", "A@test.co"]).exit_code == 0
    assert test_db.execute("SELECT is_staff FROM students").fetchone()[0] == 1
    assert runner.invoke(args=["gorevli-yap", "yok@test.co"]).exit_code != 0


# ---- Check-in ----
def test_basladima_basilan_randevu_devam_eder(client, test_db, makineler):
    kayit(client)
    giris(client)
    rid = randevu_ekle(test_db, sid(test_db), makineler["washer"], SABIT_AN - timedelta(minutes=10), "colored", checkin=False)
    html = client.get("/makineler").get_data(as_text=True)
    assert f'/randevu/{rid}/basladim' in html and "12:05'e kadar bas" in html
    client.post(f"/randevu/{rid}/basladim")
    assert test_db.execute("SELECT check_in_at FROM appointments").fetchone()[0] == zaman.metin(SABIT_AN)
    assert f'/randevu/{rid}/basladim' not in client.get("/makineler").get_data(as_text=True)


def test_basladima_basilmazsa_gelinmedi_ve_sira_bilgilenir(client, test_db, makineler, monkeypatch):
    kayit(client)
    kayit(app.test_client(), "b@test.co", "05550000002")
    a, b = sid(test_db), sid(test_db, "b@test.co")
    simdi = SABIT_AN.replace(hour=11, minute=20)
    monkeypatch.setattr(zaman, "simdi", lambda: simdi)
    rid = randevu_ekle(test_db, a, makineler["dryer"], simdi.replace(minute=0), checkin=False)   # 11:00-13:00 kurutma
    db.siraya_gir(b, makineler["dryer"], zaman.metin(simdi.replace(hour=12, minute=0)))

    client.get("/giris")                                                  # periyodik işler çalışır
    assert test_db.execute("SELECT status FROM appointments WHERE appointment_id = ?", (rid,)).fetchone()[0] == "no_show"
    mesajlar = {r[0]: r[1] for r in test_db.execute("SELECT student_id, kind FROM notifications")}
    assert mesajlar == {a: "iptal", b: "sira"}


def test_baskasinin_randevusuna_ve_zamani_degilken_check_in_olmaz(client, test_db, makineler):
    kayit(client)
    kayit(app.test_client(), "b@test.co", "05550000002")
    giris(client)
    baskasi = randevu_ekle(test_db, sid(test_db, "b@test.co"), makineler["washer"], SABIT_AN - timedelta(minutes=5),
                           "colored", checkin=False)
    assert client.post(f"/randevu/{baskasi}/basladim").status_code == 404
    yarin = randevu_ekle(test_db, sid(test_db), makineler["dryer"], SABIT_AN + timedelta(days=1), checkin=False)
    res = client.post(f"/randevu/{yarin}/basladim", follow_redirects=True)
    assert "ilk 15 dakikasında" in res.get_data(as_text=True)


# ---- Kurutma hakkı, tam saat, çamaşırhane değişimi ----
def test_kurutma_haftada_iki(client, test_db, makineler):
    kayit(client)
    giris(client)
    for gun in (1, 2, 3):
        an = (SABIT_AN + timedelta(days=gun)).replace(hour=10)
        res = client.post("/randevu", data={"machine_id": makineler["dryer"], "start_time": zaman.metin(an)},
                          follow_redirects=True)
    assert "Bu hafta 2 kurutma hakkını kullandın." in res.get_data(as_text=True)
    assert "Kurutma: <strong>0 / 2</strong>" in client.get("/profil").get_data(as_text=True)


def test_randevu_tam_saatte_baslar(client, test_db, makineler):
    kayit(client)
    giris(client)
    an = (SABIT_AN + timedelta(days=1)).replace(hour=10, minute=30)
    res = client.post("/randevu", data={"machine_id": makineler["dryer"], "start_time": zaman.metin(an)}, follow_redirects=True)
    assert "tam saatte başlar" in res.get_data(as_text=True)


def test_camasirhane_degisince_eski_randevular_iptal(client, test_db, makineler):
    test_db.execute("INSERT INTO laundry_rooms (laundry_room_id, dorm_name, block_name) VALUES (2, 'Merkez Yurdu', 'B Blok')")
    test_db.commit()
    kayit(client, oda=1)
    giris(client)
    rid = randevu_ekle(test_db, sid(test_db), makineler["washer"], SABIT_AN + timedelta(days=1), "colored")
    res = client.post("/profil/duzenle", follow_redirects=True, data={
        "first_name": "Ayse", "last_name": "Kaya", "phone": "05550000001", "room": "B-1", "laundry_room_id": 2})
    assert "1 randevun iptal edildi" in res.get_data(as_text=True)
    assert test_db.execute("SELECT status FROM appointments WHERE appointment_id = ?", (rid,)).fetchone()[0] == "cancelled"


# ---- Makineler sayfası ----
def test_ziyaretciye_giris_cagrisi_ve_ilk_bos_saat(client, test_db, makineler):
    html = client.get(f"/makineler?gun={(SABIT_AN + timedelta(days=1)):%Y-%m-%d}&saat=10").get_data(as_text=True)
    assert 'aria-label="Bu makineye randevu almak için giriş yap">Giriş yap →</a>' in html
    assert "İlk boş saat:" not in html                                    # seçili saatte iki tip de boş: gerek yok


def test_ilk_bos_saat_bagi(client, test_db, makineler):
    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    kayit(client)
    randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin, "colored")
    html = client.get(f"/makineler?gun={yarin:%Y-%m-%d}&saat=10").get_data(as_text=True)
    assert re.search(r'saat=11[^"]*">11:00</a>', html)                    # 10:00 dolu: ilk boş çamaşır 11:00


# ---- Görev adresi (dış zamanlayıcı) ----
@pytest.mark.parametrize("anahtar, durum", [("gizli", 200), ("yanlis", 404), ("", 404)])
def test_gorev_adresi_cron_key_ister(client, monkeypatch, anahtar, durum):
    from app import app
    monkeypatch.setitem(app.config, "CSRF_ACIK", True)   # CSRF açıkken de çalışmalı
    monkeypatch.setenv("CRON_KEY", "gizli")
    assert client.post("/gorev/hatirlatmalar", headers={"X-Cron-Key": anahtar}).status_code == durum


def test_cron_key_yoksa_gorev_kapali(client, monkeypatch):
    monkeypatch.delenv("CRON_KEY", raising=False)
    assert client.post("/gorev/hatirlatmalar", headers={"X-Cron-Key": ""}).status_code == 404


# ---- Makineler: sıradaki randevu kartı, saatlerde boş sayısı, yapışkan seçici ----
def test_siradaki_randevu_karti_ve_iptal(client, test_db, makineler):
    kayit(client)
    giris(client)
    assert 'class="siradaki' not in client.get("/makineler").get_data(as_text=True)    # randevu yok: kart yok
    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    rid = randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin, "white")
    randevu_ekle(test_db, sid(test_db), makineler["dryer"], yarin + timedelta(days=1))  # daha sonraki: kartta değil
    html = client.get("/makineler").get_data(as_text=True)
    kart = html[html.index('class="siradaki'):html.index("</section>", html.index('class="siradaki'))]
    assert "Yarın 10:00–11:00" in kart and "Çamaşır makinesi 1 · Beyaz" in kart
    assert "#ikon-takvim" in kart and "Bu haftaki randevuların" not in html     # haftalık liste kaldırıldı
    assert f'data-kalan="{int((yarin - SABIT_AN).total_seconds())}"' in kart and "Kurutma" not in kart

    res = client.post(f"/randevu/{rid}/iptal", data={"geri": "makineler"})
    assert res.headers["Location"].endswith("/makineler")
    assert "Kurutma makinesi 1" in client.get("/makineler").get_data(as_text=True).split('class="secici"')[0]


def test_saatlerde_bos_makine_sayisi(client, test_db, makineler):
    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    kayit(client)
    randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin, "colored")                      # 10:00 çamaşır dolu
    randevu_ekle(test_db, sid(test_db), makineler["dryer"], yarin.replace(hour=12))                 # 12-14 kurutma dolu
    randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin.replace(hour=12), "colored")     # 12:00 ikisi de dolu
    html = client.get(f"/makineler?gun={yarin:%Y-%m-%d}&saat=9").get_data(as_text=True)
    assert 'aria-label="10:00, 1 boş makine"' in html and "10:00<small>1 boş</small>" in html
    assert 'aria-label="12:00, hiç boş makine"' in html and "12:00<small>dolu</small>" in html
    assert 'class="saat yok"' in html


def test_gun_ve_saat_secici_listenin_disinda_tek_kutuda(client, test_db, makineler):
    html = client.get("/makineler").get_data(as_text=True)
    secici = html.index('class="secici"')
    assert secici < html.index('id="gunler"') < html.index('id="saatler"') < html.index('id="liste"')


# ---- Makineler: açılışta ilk boş saat, dolu kartta boşalma saati, telefonda üç sütun ----
def test_secimsiz_acilista_ilk_bos_saat_secilir(client, test_db, makineler):
    # Sabit an Çarşamba 12:00: bugünün ilk açık saati 13:00. 13 ve 14'te iki makine de dolu -> 15:00 seçilir.
    kayit(client)
    bugun = SABIT_AN.replace(hour=13)
    randevu_ekle(test_db, sid(test_db), makineler["dryer"], bugun)                               # 13-15 kurutma
    for h in (13, 14):
        randevu_ekle(test_db, sid(test_db), makineler["washer"], bugun.replace(hour=h), "colored")
    html = client.get("/makineler").get_data(as_text=True)
    assert 'aria-current="time">15:00' in html
    assert 'aria-current="time">13:00' in client.get(f"/makineler?gun={bugun:%Y-%m-%d}&saat=13").get_data(as_text=True)


def test_dolu_kartta_bosalma_saati(client, test_db, makineler):
    yarin = (SABIT_AN + timedelta(days=1)).replace(hour=10)
    kayit(client)
    randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin, "colored")
    randevu_ekle(test_db, sid(test_db), makineler["washer"], yarin.replace(hour=11), "colored")   # arka arkaya: 12'de boşalır
    kapanis = 20 if yarin.weekday() < 5 else 17
    randevu_ekle(test_db, sid(test_db), makineler["dryer"], yarin.replace(hour=kapanis - 2))       # kapanışa kadar
    html = client.get(f"/makineler?gun={yarin:%Y-%m-%d}&saat=10").get_data(as_text=True)
    assert "12:00 itibarıyla boş" in html
    html = client.get(f"/makineler?gun={yarin:%Y-%m-%d}&saat={kapanis - 1}").get_data(as_text=True)
    assert "Gün sonuna kadar dolu" in html


def test_telefonda_uc_sutun_liste_gorunumu_yok(client, test_db, makineler):
    html = client.get("/makineler").get_data(as_text=True)
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in html and "data-gorunum" not in html
