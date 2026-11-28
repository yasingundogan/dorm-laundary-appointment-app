"""İş akışları: kuralları (kurallar.py) veritabanıyla (db.py) birleştirir.

Web sayfaları (web/) yalnızca formu okur, buradaki fonksiyonları çağırır ve sonucu gösterir.
Görevli paneli ya da ileride bir API de aynı fonksiyonları kullanır.
"""
import secrets
import sqlite3
import time
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

import db
import kurallar
import whatsapp
import zaman


# ---- Öğrenci / çamaşırhane ----

def ogrenci_camasirhanesi(student_id):
    """Öğrencinin çamaşırhanesi (id). Oturumda tutulmaz: profilden değişebilir."""
    return db.ogrenci_getir(student_id)["laundry_room_id"]


def camasirhane_sec(form):
    """Formdan gelen çamaşırhane id'si; tek çamaşırhane varsa seçim gerekmez. Geçersizse None."""
    odalar = {r["laundry_room_id"] for r in db.camasirhaneler()}
    secim = form.get("laundry_room_id", type=int)
    if secim is None and len(odalar) == 1:
        return next(iter(odalar))
    return secim if secim in odalar else None


def camasirhane_adi(laundry_room_id):
    return next(f"{r['dorm_name']} · {r['block_name']}" for r in db.camasirhaneler()
                if r["laundry_room_id"] == laundry_room_id)


def haftalik_hak(student_id, gun_metni):
    """gun_metni'nin (YYYY-MM-DD...) içinde olduğu haftanın kalan çamaşır ve kurutma hakkı; geçersiz tarihte None."""
    try:
        gun = datetime.strptime(gun_metni[:10], "%Y-%m-%d")
    except ValueError:
        return None
    pazartesi, pazar = kurallar.hafta_araligi(gun)
    kalan = {tip: max(toplam - db.haftalik_randevu_sayisi(student_id, gun_metni[:10], tip), 0)
             for tip, toplam in kurallar.HAFTALIK_HAK.items()}
    return {
        "kalan": kalan["washer"], "toplam": kurallar.HAFTALIK_HAK["washer"],
        "kurutma_kalan": kalan["dryer"], "kurutma_toplam": kurallar.HAFTALIK_HAK["dryer"],
        "aralik": f"{pazartesi:%d.%m} – {pazar:%d.%m}",
    }


def ilk_bos_an(laundry_room_id, gunler, simdi, student_id):
    """Randevu alınabilen makinesi olan en yakın gün ve saat (datetime); hiç yoksa ilk günün ilk açık saati.
    Makineler sayfası gün/saat seçilmeden açılınca kullanılır."""
    makineler = db.makineler(laundry_room_id)
    for gun in gunler:
        serit = gun_seridi(makineler, laundry_room_id, gun, simdi, student_id)
        for saat in kurallar.baslangic_saatleri(gun, simdi):
            if any(dict(hucreler)[saat] == "uygun" for hucreler in serit.values()):
                return gun.replace(hour=saat)
    return gunler[0].replace(hour=kurallar.baslangic_saatleri(gunler[0], simdi)[0])


def gun_seridi(makineler, laundry_room_id, gun, simdi, student_id):
    """O günün zaman şeridi (bkz. kurallar.serit_hesapla)."""
    randevular = [(r["machine_id"], zaman.oku(r["start_time"]), zaman.oku(r["end_time"]), r["student_id"])
                  for r in db.gun_dolulugu(laundry_room_id, f"{gun:%Y-%m-%d}")]
    return kurallar.serit_hesapla(makineler, randevular, gun, simdi, student_id)


# ---- Randevu ----

def randevu_olustur(student_id, machine_id, start_time, program):
    """Randevu alır. (bitis, None) ya da (None, hata mesajı) döner.
    Haftalık hak ve çakışma kontrolleri kayıtla aynı kilitli işlemde yapılır: aynı anda gelen iki istek
    ikisi birden "müsait" görüp çakışan (ör. 14:00 ve 15:00 kurutma) randevu yazamaz."""
    makine = db.makine_getir(machine_id)
    try:
        baslangic = zaman.oku(start_time)
    except ValueError:
        return None, "Geçersiz saat."
    simdi = zaman.simdi()
    hata = kurallar.randevu_hatasi(makine, ogrenci_camasirhanesi(student_id), baslangic, program, simdi)
    if hata:
        return None, hata

    if makine["machine_type"] == "dryer":
        program = None  # kurutmada program yok
    bitis = kurallar.bitis_saati(baslangic, makine["machine_type"], program)
    bas, bit = zaman.metin(baslangic), zaman.metin(bitis)
    try:
        with db.islem() as conn:
            hak = kurallar.HAFTALIK_HAK[makine["machine_type"]]
            if db.haftalik_randevu_sayisi(student_id, bas, makine["machine_type"], conn) >= hak:
                tur = "kurutma" if makine["machine_type"] == "dryer" else "çamaşır"
                return None, f"Bu hafta {hak} {tur} hakkını kullandın."
            if not db.makine_musait_mi(machine_id, bas, bit, conn):
                return None, "Bu makine o saatte dolu."
            if not db.ogrenci_musait_mi(student_id, bas, bit, conn):
                return None, "Bu saatte zaten başka bir randevun var."
            db.randevu_ekle(student_id, machine_id, bas, bit, program, conn)
    except sqlite3.IntegrityError:
        return None, "Bu makine o saatte az önce doldu."
    return bitis, None


def randevu_iptal_et(appointment_id, student_id):
    """None: iptal edildi. "yok": randevu yok ya da başkasının. "olmaz": başlamış/aktif değil.
    İptal edilen saati bekleyenlere aynı işlemde bildirim gider."""
    with db.islem() as conn:
        randevu = db.randevu_getir(appointment_id, conn)
        if randevu is None or randevu["student_id"] != student_id:
            return "yok"
        if not kurallar.iptal_edilebilir_mi(randevu, zaman.simdi()):
            return "olmaz"
        db.randevu_iptal(appointment_id, conn)
        db.sirayi_bilgilendir(appointment_id, conn)
    return None


def _yikama(randevu_id, machine_type, machine_no, program, baslangic, bitis, simdi, demo=False, checkin=False):
    """checkin: öğrenci henüz 'Başladım'a basmadı ve süresi dolmadı (pencerede düğme gösterilir)."""
    tur = "Kurutma" if machine_type == "dryer" else "Çamaşır"
    return {
        "id": randevu_id, "tur": machine_type, "makine": f"{tur} makinesi {machine_no}",
        "program": {"colored": "Renkli", "white": "Beyaz"}.get(program),
        "baslangic": f"{baslangic:%H:%M}", "bitis": f"{bitis:%H:%M}", "demo": demo,
        "checkin": checkin, "checkin_son": f"{baslangic + kurallar.CHECKIN_SURESI:%H:%M}",
        **kurallar.yikama_durumu(baslangic, bitis, simdi),
    }


def calisan_yikama(student_id):
    """Ana ekrandaki durum penceresi için öğrencinin çalışan (ya da son 30 dakikada biten) çamaşırı; yoksa None."""
    simdi = zaman.simdi()
    r = db.calisan_randevu(student_id, zaman.metin(simdi), zaman.metin(simdi - kurallar.HAZIR_GOSTERIM_SURESI))
    if r is None:
        return None
    return _yikama(r["appointment_id"], r["machine_type"], r["machine_no"], r["program"],
                   zaman.oku(r["start_time"]), zaman.oku(r["end_time"]), simdi,
                   checkin=kurallar.checkin_acik_mi(r, simdi))


GUN_KISA = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def siradaki_randevu(student_id):
    """Makineler sayfasının üstündeki "Sıradaki randevun" kartı için veri; başlamamış randevu yoksa None.
    kalan_sn sunucudan gelir: telefonun saati yanlış olsa da geri sayım doğru kalır."""
    simdi = zaman.simdi()
    r = db.siradaki_randevu(student_id, zaman.metin(simdi))
    if r is None:
        return None
    bas, bit = zaman.oku(r["start_time"]), zaman.oku(r["end_time"])
    fark = (bas.date() - simdi.date()).days
    gun = "Bugün" if fark == 0 else "Yarın" if fark == 1 else f"{GUN_KISA[bas.weekday()]} {bas.day} {AY_KISA[bas.month - 1]}"
    tur = "Kurutma" if r["machine_type"] == "dryer" else "Çamaşır"
    return {
        "id": r["appointment_id"], "tur": r["machine_type"], "makine": f"{tur} makinesi {r['machine_no']}",
        "program": {"colored": "Renkli", "white": "Beyaz"}.get(r["program"]),
        "gun": gun, "saat": f"{bas:%H:%M}–{bit:%H:%M}", "kalan_sn": int((bas - simdi).total_seconds()),
    }


def demo_yikama(student_id, machine_type, kalan_sn):
    """Test için: öğrencinin çamaşırhanesindeki ilk makinede, kalan_sn saniye sonra bitecek sahte bir çamaşır.
    Veritabanına bir şey yazılmaz."""
    makine = next((m for m in db.makineler(ogrenci_camasirhanesi(student_id)) if m["machine_type"] == machine_type), None)
    if makine is None:
        return None
    program = None if machine_type == "dryer" else "colored"
    simdi = zaman.simdi()
    bitis = simdi + timedelta(seconds=kalan_sn)
    baslangic = bitis - timedelta(hours=kurallar.randevu_suresi(machine_type, program))
    return _yikama(f"demo-{machine_type}", machine_type, makine["machine_no"], program, baslangic, bitis, simdi, demo=True)


def checkin(appointment_id, student_id):
    """'Başladım'. None: kaydedildi. "yok": randevu yok ya da başkasının. "olmaz": check-in zamanı değil."""
    with db.islem() as conn:
        randevu = db.randevu_getir(appointment_id, conn)
        if randevu is None or randevu["student_id"] != student_id:
            return "yok"
        if not kurallar.checkin_acik_mi(randevu, zaman.simdi()):
            return "olmaz"
        db.checkin_yap(appointment_id, conn)
    return None


def camasirhane_degisti(student_id, eski_laundry_room_id):
    """Öğrenci çamaşırhane değiştirince eskisindeki başlamamış randevuları iptal edilir (bekleyenlere haber gider)
    ve oradaki bekleme listelerinden çıkar. İptal edilen randevu sayısını döner."""
    with db.islem() as conn:
        randevular = db.gelecek_randevular(student_id, conn, eski_laundry_room_id)
        for appointment_id in randevular:
            db.randevu_iptal(appointment_id, conn)
            db.sirayi_bilgilendir(appointment_id, conn)
        db.siralardan_cik(student_id, eski_laundry_room_id, conn)
    return len(randevular)


def ariza_onayla(report_id, laundry_room_id):
    """Görevli arıza bildirimini onaylar: makine arızalı olur (bkz. db.makineyi_arizali_yap).
    Bildirim yoksa, açık değilse ya da görevlinin çamaşırhanesinde değilse None; yoksa iptal edilen randevu sayısı."""
    with db.islem() as conn:
        rapor = db.ariza_getir(report_id, conn)
        if rapor is None or rapor["laundry_room_id"] != laundry_room_id or rapor["status"] != "open":
            return None
        return db.makineyi_arizali_yap(rapor["machine_id"], conn)


def sira_hatasi(student_id, machine_id, baslangic):
    """Bekleme listesine girilebilir mi? Hata mesajı ya da None."""
    makine = db.makine_getir(machine_id)
    if makine is None or makine["laundry_room_id"] != ogrenci_camasirhanesi(student_id) or baslangic <= zaman.simdi():
        return "Bu saat için sıraya girilemez."
    return None


def hesap_sil(student_id, sifre):
    """Şifre doğruysa hesabı kapatır: gelecekteki randevular iptal edilir (sırada bekleyenlere haber gider),
    kişisel veriler anonimleştirilir. (hata, silinecek_fotolar) döner; hata None ise hesap kapandı."""
    ogrenci = db.ogrenci_getir(student_id)
    if ogrenci is None or db.ogrenci_dogrula(ogrenci["student_mail"], sifre) is None:
        return "Şifre yanlış.", []
    kullanilamaz_hash = generate_password_hash(secrets.token_urlsafe(32))  # bu hesaba bir daha girilemez
    with db.islem() as conn:
        for appointment_id in db.gelecek_randevular(student_id, conn):
            db.randevu_iptal(appointment_id, conn)
            db.sirayi_bilgilendir(appointment_id, conn)
        fotolar = db.ogrenci_anonimlestir(student_id, kullanilamaz_hash, conn)
    return None, fotolar


GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


# ---- Periyodik işler ----

# Sayfa açılışlarında periyodik işler en fazla bu kadar saniyede bir çalışır (her istekte yazma kilidi alınmasın).
# Dış zamanlayıcı (görev adresi) bunları ayrıca her çalışmada yapar.
PERIYODIK_ARALIK = 60
_son_periyodik = None


def periyodik_isler():
    """Gelmeyenler no_show, bitenler completed olur; hatırlatma ve 'bitti' bildirimleri üretilir; eski sıra kayıtları silinir."""
    global _son_periyodik
    _son_periyodik = time.monotonic()
    simdi = zaman.simdi()
    db.gelmeyenleri_isaretle(simdi, kurallar.CHECKIN_SURESI)  # tamamlamadan önce: check-in yapılmamış randevu completed olmasın
    db.gecmis_randevulari_tamamla()
    db.bildirimleri_uret()
    db.eski_siralari_sil(simdi)


def periyodik_isler_gerekirse():
    # shortcut: son çalışma zamanı süreç belleğinde; birden çok süreçte her biri ayrı çalışır (zararsız, yalnızca fazladan iş)
    if _son_periyodik is None or time.monotonic() - _son_periyodik >= PERIYODIK_ARALIK:
        periyodik_isler()


# Bildirim WhatsApp'tan bundan daha eskiyse gönderilmez (görev bir süre çalışmadıysa bayat haber gitmesin)
WHATSAPP_BILDIRIM_SURESI = timedelta(minutes=30)


def whatsapp_bildirimleri_gonder():
    """'Çamaşırın bitti', 'sıradaki yer boşaldı' ve iptal bildirimlerini izinli öğrencilere WhatsApp'tan gönderir."""
    sonuc = {"gonderilen": 0, "hata": 0}
    simdi = zaman.simdi()
    for b in db.whatsapp_bildirimlerini_al(simdi, simdi - WHATSAPP_BILDIRIM_SURESI):
        tamam = whatsapp.sablon_gonder(b["student_phone_no"], "camasirhane_bildirim", [b["message"]])
        sonuc["gonderilen" if tamam else "hata"] += 1
    return sonuc


def whatsapp_hatirlatmalari_gonder():
    """Zamanı gelen randevu hatırlatmalarını WhatsApp'tan gönderir. Görev adresi (dış zamanlayıcı) çağırır.
    Gönderilemeyen tekrar denenmez: geç gelen hatırlatmanın anlamı yok."""
    sonuc = {"gonderilen": 0, "hata": 0}
    for r in db.hatirlatilacaklari_al(zaman.simdi(), kurallar.WHATSAPP_HATIRLATMA_ONCESI):
        bas = zaman.oku(r["start_time"])
        makine = f"{'Kurutma' if r['machine_type'] == 'dryer' else 'Çamaşır'} makinesi {r['machine_no']}"
        # Şablonda iki değişken: zaman ("26.11 Perşembe 14:00") ve makine. Meta, kısa metinde çok değişkeni reddediyor.
        degiskenler = [f"{bas:%d.%m} {GUN_ADLARI[bas.weekday()]} {bas:%H:%M}", makine]
        tamam = whatsapp.sablon_gonder(r["student_phone_no"], "randevu_hatirlatma", degiskenler)
        sonuc["gonderilen" if tamam else "hata"] += 1
    return sonuc
