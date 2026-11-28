"""Profil: bilgiler, randevularım, bilgileri düzenleme."""
import os
import sqlite3

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

import db
import kurallar
import servis
import zaman
from web import durum_penceresi, giris_gerekli

bp = Blueprint("profil", __name__)


@bp.route("/profil")
@giris_gerekli
def profil():
    simdi = zaman.simdi_metin()
    randevular = db.ogrenci_randevulari(session["student_id"])
    # Aktif ve henüz bitmemiş olanlar yaklaşan, geri kalan her şey geçmiş
    yaklasan = [r for r in randevular if r["status"] == "active" and r["end_time"] > simdi][::-1]
    gecmis = [r for r in randevular if r not in yaklasan]
    return render_template("profil.html", ogrenci=db.ogrenci_getir(session["student_id"]), yaklasan=yaklasan,
                           gecmis=gecmis, hak=servis.haftalik_hak(session["student_id"], simdi), simdi=simdi,
                           yikama=durum_penceresi(),
                           checkin_acik={r["appointment_id"] for r in yaklasan if kurallar.checkin_acik_mi(r, zaman.simdi())})


@bp.route("/profil/duzenle", methods=["GET", "POST"])
@giris_gerekli
def profil_duzenle():
    ogrenci = db.ogrenci_getir(session["student_id"])

    def sayfa(hata=None, form=None):
        return render_template("profil_duzenle.html", ogrenci=ogrenci, form=form, hata=hata,
                               camasirhaneler=db.camasirhaneler())

    if request.method == "GET":
        return sayfa()

    alanlar, hata = kurallar.ogrenci_alanlarini_dogrula(request.form, ["first_name", "last_name", "phone", "room"])
    camasirhane = servis.camasirhane_sec(request.form) if "laundry_room_id" in request.form else ogrenci["laundry_room_id"]
    if hata is None and camasirhane is None:
        hata = "Geçerli bir yurt ve blok seç."
    if hata is None:
        try:
            db.ogrenci_guncelle(session["student_id"], alanlar["first_name"], alanlar["last_name"],
                                alanlar["phone"], alanlar["room"], camasirhane)
        except sqlite3.IntegrityError:
            hata = "Bu telefon numarası başka bir hesapta kayıtlı."
    if hata:
        return sayfa(hata, request.form)

    if camasirhane != ogrenci["laundry_room_id"]:
        iptal = servis.camasirhane_degisti(session["student_id"], ogrenci["laundry_room_id"])
        if iptal:
            flash(f"Eski çamaşırhanendeki {iptal} randevun iptal edildi.", "basarili")
    whatsapp_acik = bool(request.form.get("whatsapp"))
    if whatsapp_acik != bool(ogrenci["whatsapp_onay_at"]):  # yalnızca değişince yazılır: izin anı korunur
        db.whatsapp_onayi_yaz(session["student_id"], whatsapp_acik)
    session["student_name"] = alanlar["first_name"]  # üst çubuktaki ad güncellensin
    flash("Bilgilerin güncellendi.", "basarili")
    return redirect(url_for("profil.profil"))


@bp.route("/profil/sifre", methods=["POST"])
@giris_gerekli
def sifre_degistir():
    ogrenci = db.ogrenci_getir(session["student_id"])
    hata = None
    if db.ogrenci_dogrula(ogrenci["student_mail"], request.form.get("current_password", "")) is None:
        hata = "Mevcut şifren yanlış."
    if hata is None:
        hata = kurallar.sifre_hatasi(request.form.get("password", ""), request.form.get("confirm_password"))
    if hata:
        flash(hata, "hata")
        return redirect(url_for("profil.profil_duzenle", _anchor="sifre"))
    # Diğer cihazlardaki oturumlar kapanır; bu oturum yeni sürümle açık kalır
    session["surum"] = db.sifre_degistir(session["student_id"], request.form["password"])
    flash("Şifren değişti. Diğer cihazlardaki oturumların kapatıldı.", "basarili")
    return redirect(url_for("profil.profil"))


@bp.route("/profil/sil", methods=["POST"])
@giris_gerekli
def hesap_sil():
    hata, fotolar = servis.hesap_sil(session["student_id"], request.form.get("password", ""))
    if hata:
        flash(hata, "hata")
        return redirect(url_for("profil.profil_duzenle", _anchor="hesap-sil"))
    for foto in fotolar:  # dosya zaten yoksa sorun değil; kayıttaki bağlantı silindi
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], foto))
        except FileNotFoundError:
            pass
    session.clear()
    flash("Hesabın silindi. Kişisel bilgilerin kaldırıldı ve gelecekteki randevuların iptal edildi.", "basarili")
    return redirect(url_for("auth.giris"))
