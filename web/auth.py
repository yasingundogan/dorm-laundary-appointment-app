"""Giriş, çıkış, kayıt, e-posta doğrulama, şifre sıfırlama."""
import sqlite3
from datetime import timedelta

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer

import db
import eposta
import kurallar
import servis
import zaman

bp = Blueprint("auth", __name__)

GIRIS_DENEME_SINIRI = 5    # aynı e-posta + aynı IP
IP_DENEME_SINIRI = 20      # aynı IP, bütün e-postalar (tek şifreyi çok hesapta deneme)
GIRIS_KILIT_SURESI = timedelta(minutes=15)
# shortcut: sayaçlar bellekte ve tek süreçte tutulur; birden çok sunucu sürecine geçilirse veritabanına/Redis'e taşınmalı.
# Uygulama bir vekil sunucunun (proxy) arkasındaysa remote_addr vekilin adresidir: o zaman werkzeug ProxyFix eklenmeli.
_hatali_girisler = {}  # ("eposta", e-posta, ip) | ("ip", ip) -> son hatalı deneme zamanları
_son_eposta = {}       # e-posta -> son doğrulama/sıfırlama e-postasının zamanı
EPOSTA_ARALIGI = timedelta(minutes=1)  # aynı adrese bundan sık e-posta gönderilmez (adres e-posta ile boğulmasın)

DOGRULAMA_SURESI = timedelta(days=3)
SIFIRLAMA_SURESI = timedelta(hours=1)


def _imzaci(amac):
    return URLSafeTimedSerializer(current_app.secret_key, salt=amac)


def _eposta_gonderilebilir(email):
    simdi = zaman.simdi()
    if email in _son_eposta and simdi - _son_eposta[email] < EPOSTA_ARALIGI:
        return False
    _son_eposta[email] = simdi
    return True


def _dogrulama_gonder(ogrenci):
    token = _imzaci("eposta-dogrula").dumps(ogrenci["student_id"])
    eposta.gonder(ogrenci["student_mail"], "DormLaundary: e-posta adresini doğrula",
                  f"Merhaba {ogrenci['student_name']},\n\nHesabını açmak için bu bağlantıya tıkla:\n"
                  f"{url_for('auth.dogrula', token=token, _external=True)}\n\n"
                  "Bağlantı 3 gün geçerli. Kayıt olan sen değilsen bu e-postayı dikkate alma.")


def _sifirlama_gonder(ogrenci):
    # Şifre özetinin sonu bağlantıya katılır: şifre değişince bağlantı geçersiz olur (tek kullanımlık)
    token = _imzaci("sifre-sifirla").dumps([ogrenci["student_id"], ogrenci["student_password_hash"][-16:]])
    eposta.gonder(ogrenci["student_mail"], "DormLaundary: şifre sıfırlama",
                  f"Merhaba {ogrenci['student_name']},\n\nYeni şifre belirlemek için bu bağlantıya tıkla:\n"
                  f"{url_for('auth.sifre_sifirla', token=token, _external=True)}\n\n"
                  "Bağlantı 1 saat geçerli ve bir kez kullanılabilir. İsteyen sen değilsen bu e-postayı dikkate alma; "
                  "şifren değişmez.")


def _sifirlama_ogrencisi(token):
    """Geçerli bir sıfırlama bağlantısının öğrencisi (id); geçersiz, süresi dolmuş ya da kullanılmışsa None."""
    try:
        student_id, parca = _imzaci("sifre-sifirla").loads(token, max_age=SIFIRLAMA_SURESI.total_seconds())
    except (BadSignature, ValueError, TypeError):
        return None
    sifre_hash = db.sifre_hash(student_id)
    return student_id if sifre_hash and sifre_hash[-16:] == parca else None


def _baslangic_sayfasi():
    """Girişten sonra açılan sayfa: görevli randevu almaz, doğrudan paneline gider."""
    return url_for("gorevli.panel" if session.get("gorevli") else "randevu.makine")


@bp.route("/")
def ana_sayfa():
    return redirect(_baslangic_sayfasi() if session.get("student_id") else url_for("auth.giris"))


@bp.route("/giris", methods=["GET", "POST"])
def giris():
    if request.method == "GET":
        if session.get("student_id"):
            return redirect(_baslangic_sayfasi())
        return render_template("giris.html")

    form = request.form
    email = form.get("email", "").strip().lower()

    # Kaba kuvvet denemelerine karşı. Sayaç e-posta + IP'ye bağlı: başka biri yanlış şifre deneyerek
    # bir öğrencinin hesabını kilitleyemez. IP sayacı tek şifrenin çok hesapta denenmesini sınırlar.
    simdi = zaman.simdi()
    ip = request.remote_addr or "?"
    sinirlar = {("eposta", email, ip): GIRIS_DENEME_SINIRI, ("ip", ip): IP_DENEME_SINIRI}
    denemeler = {k: [t for t in _hatali_girisler.get(k, []) if simdi - t < GIRIS_KILIT_SURESI] for k in sinirlar}
    for anahtar, sinir in sinirlar.items():
        if len(denemeler[anahtar]) >= sinir:
            dakika = int((denemeler[anahtar][0] + GIRIS_KILIT_SURESI - simdi).total_seconds() // 60) + 1
            hata = f"Çok fazla hatalı deneme. {dakika} dakika sonra tekrar deneyin."
            return render_template("giris.html", hata=hata, form=form), 429

    ogrenci = db.ogrenci_dogrula(email, form.get("password", ""))
    if ogrenci is None:
        for anahtar in sinirlar:
            _hatali_girisler[anahtar] = denemeler[anahtar] + [simdi]
        return render_template("giris.html", hata="Giriş bilgileri hatalı.", form=form)

    _hatali_girisler.pop(("eposta", email, ip), None)
    if not ogrenci["email_dogrulandi_at"]:
        # Yalnızca şifre doğruysa söylenir: başkası bir adresin kayıtlı olup olmadığını buradan öğrenemez
        return render_template("giris.html", form=form, dogrulanmamis=email,
                               hata="E-posta adresini henüz doğrulamadın. Kayıtta gönderdiğimiz bağlantıya tıkla.")
    session.clear()
    session["student_id"] = ogrenci["student_id"]
    session["student_name"] = ogrenci["student_name"]
    session["surum"] = ogrenci["oturum_surumu"]
    session["gorevli"] = bool(ogrenci["is_staff"])
    return redirect(_baslangic_sayfasi())


@bp.route("/cikis", methods=["POST"])  # GET değil: başka bir site bağlantıyla oturumu kapatamasın
def cikis():
    session.clear()
    return redirect(url_for("auth.giris"))


@bp.route("/kvkk")
def kvkk():
    return render_template("kvkk.html")


@bp.route("/kayit", methods=["GET", "POST"])
def kayit():
    def sayfa(hata=None):
        return render_template("kayit.html", hata=hata, form=request.form, camasirhaneler=db.camasirhaneler())

    if request.method == "GET":
        return sayfa()

    form = request.form
    sifre = form.get("password", "")
    # Boşluklar atılır; e-posta küçük harfe çevrilir: Ali@ ile ali@ aynı hesap
    alanlar, hata = kurallar.ogrenci_alanlarini_dogrula(form, ["first_name", "last_name", "phone", "email", "room"])
    camasirhane = servis.camasirhane_sec(form)
    if hata is None and camasirhane is None:
        hata = "Yurdunu ve bloğunu seç."
    if hata is None:
        hata = kurallar.sifre_hatasi(sifre, form.get("confirm_password"))
    if hata is None and not form.get("kvkk"):
        hata = "Kayıt için KVKK Aydınlatma Metni'ni okuduğunu onaylamalısın."
    if hata:
        return sayfa(hata)

    # E-posta zaten kayıtlıysa sayfa bunu söylemez (bir adresin kayıtlı olduğu buradan öğrenilmesin);
    # adresin sahibine "zaten hesabın var" e-postası gider.
    mevcut = db.ogrenci_bul(alanlar["email"])
    if mevcut is not None:
        if _eposta_gonderilebilir(alanlar["email"]):
            eposta.gonder(alanlar["email"], "DormLaundary: zaten bir hesabın var",
                          "Bu e-posta adresiyle yeni bir kayıt denendi, ama zaten bir hesabın var.\n"
                          f"Şifreni unuttuysan buradan sıfırlayabilirsin:\n{url_for('auth.sifremi_unuttum', _external=True)}\n\n"
                          "Kayıt olmaya çalışan sen değilsen bu e-postayı dikkate alma.")
    else:
        try:
            db.ogrenci_ekle(alanlar["first_name"], alanlar["last_name"], alanlar["phone"], alanlar["email"],
                            alanlar["room"], sifre, camasirhane)
        except sqlite3.IntegrityError:
            return sayfa("Bu telefon numarası başka bir hesapta kayıtlı.")
        _son_eposta[alanlar["email"]] = zaman.simdi()
        _dogrulama_gonder(db.ogrenci_bul(alanlar["email"]))
    flash(f"Doğrulama bağlantısını {alanlar['email']} adresine gönderdik. E-postadaki bağlantıya tıklayıp "
          "hesabını aç, sonra giriş yap. (Gelen kutunda yoksa gereksiz klasörüne bak.)", "basarili")
    return redirect(url_for("auth.giris"))


@bp.route("/dogrula/<token>")
def dogrula(token):
    try:
        student_id = _imzaci("eposta-dogrula").loads(token, max_age=DOGRULAMA_SURESI.total_seconds())
    except BadSignature:
        flash("Doğrulama bağlantısı geçersiz ya da süresi dolmuş. Giriş yapmayı dene; yeni bağlantı isteyebilirsin.", "hata")
        return redirect(url_for("auth.giris"))
    db.eposta_dogrula(student_id)
    flash("E-posta adresin doğrulandı. Şimdi giriş yapabilirsin.", "basarili")
    return redirect(url_for("auth.giris"))


@bp.route("/dogrulama-gonder", methods=["POST"])
def dogrulama_gonder():
    email = request.form.get("email", "").strip().lower()
    ogrenci = db.ogrenci_bul(email)
    if ogrenci is not None and not ogrenci["email_dogrulandi_at"] and _eposta_gonderilebilir(email):
        _dogrulama_gonder(ogrenci)
    flash("Hesabın doğrulanmamışsa yeni bir doğrulama bağlantısı gönderdik.", "basarili")
    return redirect(url_for("auth.giris"))


@bp.route("/sifremi-unuttum", methods=["GET", "POST"])
def sifremi_unuttum():
    if request.method == "GET":
        return render_template("sifremi_unuttum.html")
    email = request.form.get("email", "").strip().lower()
    ogrenci = db.ogrenci_bul(email)
    if ogrenci is not None and _eposta_gonderilebilir(email):
        _sifirlama_gonder(ogrenci)
    # Hesap olsun olmasın aynı mesaj: bir adresin kayıtlı olduğu buradan öğrenilmesin
    flash("Bu e-postayla bir hesap varsa şifre sıfırlama bağlantısı gönderdik. Bağlantı 1 saat geçerli.", "basarili")
    return redirect(url_for("auth.giris"))


@bp.route("/sifre-sifirla/<token>", methods=["GET", "POST"])
def sifre_sifirla(token):
    student_id = _sifirlama_ogrencisi(token)
    if student_id is None:
        flash("Şifre sıfırlama bağlantısı geçersiz, süresi dolmuş ya da daha önce kullanılmış. Yeni bağlantı iste.", "hata")
        return redirect(url_for("auth.sifremi_unuttum"))
    if request.method == "GET":
        return render_template("sifre_sifirla.html")

    sifre = request.form.get("password", "")
    hata = kurallar.sifre_hatasi(sifre, request.form.get("confirm_password"))
    if hata:
        return render_template("sifre_sifirla.html", hata=hata), 400
    db.sifre_degistir(student_id, sifre)  # diğer cihazlardaki oturumlar da kapanır
    flash("Şifren değişti. Yeni şifrenle giriş yapabilirsin.", "basarili")
    return redirect(url_for("auth.giris"))
