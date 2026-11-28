"""Makineler sayfası, randevu alma/iptal, bekleme listesi."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for

import db
import kurallar
import servis
import zaman
from web import durum_penceresi, giris_gerekli

bp = Blueprint("randevu", __name__)

GUN_ADLARI, AY_ADLARI = servis.GUN_KISA, servis.AY_KISA


def _secim():
    """?gun=&saat= (gün şeridi / saat seçici) ya da ?zaman= (randevu sonrası yönlendirme); geçersizse None."""
    try:
        if request.args.get("gun"):
            return datetime.strptime(request.args["gun"], "%Y-%m-%d").replace(hour=int(request.args.get("saat") or 0))
        if request.args.get("zaman"):
            return zaman.oku(request.args["zaman"])
    except ValueError:
        pass
    return None


@bp.route("/makineler")
def makine():
    simdi = zaman.simdi()
    gunler = kurallar.secilebilir_gunler(simdi)

    # Öğrenci kendi çamaşırhanesini görür; giriş yapmamış ziyaretçi listeden seçer
    camasirhaneler = db.camasirhaneler()
    student_id = session.get("student_id")
    if student_id:
        camasirhane = servis.ogrenci_camasirhanesi(student_id)
    else:
        istenen = request.args.get("camasirhane", type=int)
        gecerli = {r["laundry_room_id"] for r in camasirhaneler}
        camasirhane = istenen if istenen in gecerli else camasirhaneler[0]["laundry_room_id"]

    # Gün/saat seçilmeden açılınca boş makinesi olan en yakın saat gösterilir.
    # Geçmiş, kapalı ya da gösterilmeyen bir gün seçildiyse ilk açık güne geçilir;
    # saat o gün yoksa (geçmiş / kapalı) o günün ilk açık saati seçilir
    secim = _secim() or servis.ilk_bos_an(camasirhane, gunler, simdi, student_id)
    secili_gun = next((g for g in gunler if g.date() == secim.date()), gunler[0])
    saatler = kurallar.baslangic_saatleri(secili_gun, simdi)
    saat = secim.hour if secim.hour in saatler else saatler[0]
    secili_an = f"{secili_gun:%Y-%m-%d} {saat:02d}:00:00"

    makineler = db.makine_durumlari(secili_an, camasirhane)
    serit = servis.gun_seridi(makineler, camasirhane, secili_gun, simdi, student_id)
    simdiki = {mid: dict(hucreler)[saat] for mid, hucreler in serit.items()}  # seçili saatteki durum (kart ve çizim)
    beyaz_olur = {mid: kurallar.beyaz_sigan_saatler(hucreler) for mid, hucreler in serit.items()}
    # Seçili saatte boş makinesi olmayan tipler için o günün sonraki ilk boş saati (None: o gün yok)
    bosalma = {mid: kurallar.bosalma_saati(hucreler, saat) for mid, hucreler in serit.items()}  # dolu kartlarda
    bos_sayisi = {h: sum(dict(hucreler)[h] == "uygun" for hucreler in serit.values()) for h in saatler}  # saat düğmelerinde
    ilk_bos = {tip: h for tip, h in kurallar.ilk_bos_saatler(makineler, serit, saat).items() if h != saat}

    yikama = durum_penceresi()  # altta çalışan / az önce biten çamaşır
    return render_template(
        "makineler.html", makineler=makineler, zaman=secili_an, sureler=kurallar.SURELER,
        hak=servis.haftalik_hak(student_id, secili_an) if student_id else None,
        sirada=db.siradaki_makineler(student_id, secili_an) if student_id else set(),
        camasirhaneler=camasirhaneler, camasirhane=camasirhane, camasirhane_adi=servis.camasirhane_adi(camasirhane),
        simdiki=simdiki, beyaz_olur=beyaz_olur, ilk_bos=ilk_bos, bos_sayisi=bos_sayisi, bosalma=bosalma,
        siradaki=servis.siradaki_randevu(student_id) if student_id else None, arizalar=db.acik_ariza_sayilari(camasirhane),
        gunler=gunler, secili_gun=secili_gun, saatler=saatler, saat=saat, bugun=simdi.date(),
        gun_adlari=GUN_ADLARI, ay_adlari=AY_ADLARI, yikama=yikama,
    )


@bp.route("/randevu", methods=["POST"])
@giris_gerekli
def randevu_al():
    start_time = request.form.get("start_time", "")
    bitis, hata = servis.randevu_olustur(session["student_id"], request.form.get("machine_id", type=int),
                                         start_time, request.form.get("program"))
    if hata:
        flash(hata, "hata")
        return redirect(url_for("randevu.makine", zaman=start_time))

    flash("Randevun alındı.", "basarili")
    makine = db.makine_getir(request.form.get("machine_id", type=int))
    if makine["machine_type"] == "washer" and kurallar.kurutma_onerisi_olur_mu(bitis, zaman.simdi()):
        flash({
            "saat": f"{bitis:%H:%M}",
            "url": url_for("randevu.makine", gun=f"{bitis:%Y-%m-%d}", saat=bitis.hour, _anchor="kurutma"),
        }, "oneri")
    return redirect(url_for("randevu.makine", zaman=start_time))


@bp.route("/randevu/<int:appointment_id>/iptal", methods=["POST"])
@giris_gerekli
def randevu_iptal(appointment_id):
    sonuc = servis.randevu_iptal_et(appointment_id, session["student_id"])
    if sonuc == "yok":
        abort(404)  # başkasının randevusu "yok" gibi davranır: id tahmin edilerek bilgi sızdırılmasın
    if sonuc == "olmaz":
        flash("Yalnızca henüz başlamamış randevular iptal edilebilir.", "hata")
    else:
        flash("Randevun iptal edildi.", "basarili")
    return redirect(url_for("randevu.makine") if request.form.get("geri") == "makineler" else url_for("profil.profil"))


@bp.route("/randevu/<int:appointment_id>/basladim", methods=["POST"])
@giris_gerekli
def basladim(appointment_id):
    """Check-in: öğrenci makineye geldi. İlk 15 dakikada basılmazsa randevu "gelinmedi" olur ve makine boşalır."""
    sonuc = servis.checkin(appointment_id, session["student_id"])
    if sonuc == "yok":
        abort(404)
    if sonuc == "olmaz":
        flash("'Başladım' yalnızca randevunun ilk 15 dakikasında kullanılabilir.", "hata")
    else:
        flash("Kaydedildi, iyi yıkamalar. Çamaşırın bitince haber vereceğiz.", "basarili")
    return redirect(url_for("profil.profil") if request.form.get("geri") == "profil" else url_for("randevu.makine"))


@bp.route("/sira", methods=["POST"])
@giris_gerekli
def sira():
    """Dolu bir makine + saat için bekleme listesine gir / çık."""
    machine_id = request.form.get("machine_id", type=int)
    start_time = request.form.get("start_time", "")
    try:
        baslangic = zaman.oku(start_time)
    except ValueError:
        abort(400)
    hata = servis.sira_hatasi(session["student_id"], machine_id, baslangic)
    if hata:
        flash(hata, "hata")
    elif request.form.get("islem") == "cik":
        db.siradan_cik(session["student_id"], machine_id, start_time)
        flash("Sıradan çıktın.", "basarili")
    else:
        db.siraya_gir(session["student_id"], machine_id, start_time)
        flash("Sıraya girdin. Bu saat boşalırsa bildirim alacaksın.", "basarili")
    return redirect(url_for("randevu.makine", zaman=start_time))
