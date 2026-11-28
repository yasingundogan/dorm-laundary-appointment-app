"""Uygulama kurulumu: ayarlar, güvenlik (CSRF), her sayfada ortak işler ve Blueprint'lerin kaydı.

Katmanlar:
  zaman.py     tek zaman kaynağı (Europe/Istanbul)
  kurallar.py  saf iş kuralları (süre, çalışma saatleri, hak, doğrulama)
  servis.py    iş akışları (kurallar + veritabanı + kilitli işlem)
  db.py        SQL sorguları
  web/         sayfalar (Blueprint'ler): auth, randevu, profil, bildirim, yurt
"""
import hmac
import os
import secrets

import click
from flask import Flask, abort, request, session

import db
import servis
from web import auth, bildirim, gorevli, profil, randevu, yurt

app = Flask(__name__)
# Ortam değişkeni yoksa her açılışta rastgele anahtar üretilir (sunucu yeniden başlayınca oturumlar kapanır).
# Yayında SECRET_KEY mutlaka sabit ve gizli bir değerle verilmeli.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
# Arıza fotoğrafları: static dışında, rastgele adlarla saklanır (adı tahmin edilip açılamasın)
app.config["UPLOAD_DIR"] = os.environ.get("UPLOAD_DIR", "uploads")
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024  # istek sınırı; fotoğraf en fazla 5 MB
# Deneme modu (ör. /makineler?demo=washer): yalnızca geliştirmede. Yayında FLASK_DEBUG/DEMO verilmez, kapalı kalır.
app.config["DEMO_ACIK"] = os.environ.get("FLASK_DEBUG") == "1" or os.environ.get("DEMO") == "1"
# Oturum çerezi başka sitelerden gelen isteklerle gönderilmez. Yayında (SECRET_KEY verilmişken) yalnızca HTTPS'te gider.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.environ.get("SECRET_KEY"))

for blueprint in (auth.bp, randevu.bp, profil.bp, bildirim.bp, yurt.bp, gorevli.bp):
    app.register_blueprint(blueprint)


# ---- Oturum geçerliliği: şifre değişince ya da hesap silinince diğer cihazlardaki oturumlar kapanır ----
@app.before_request
def oturum_kontrol():
    if session.get("student_id") and request.endpoint != "static":
        if db.oturum_surumu(session["student_id"]) != session.get("surum"):
            session.clear()


# ---- CSRF koruması: her POST formu oturumdaki gizli anahtarı geri göndermek zorunda ----
@app.before_request
def csrf_kontrol():
    # Bildirim görevi tarayıcıdan değil dış zamanlayıcıdan gelir; onu CRON_KEY korur
    if request.method == "POST" and app.config.get("CSRF_ACIK", True) and request.endpoint != "bildirim.gorev":
        beklenen = session.get("csrf")
        if not beklenen or not hmac.compare_digest(beklenen, request.form.get("csrf", "")):
            abort(400, "Form süresi doldu, sayfayı yenileyip tekrar deneyin.")


@app.context_processor
def csrf_alani():
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]
    return {"csrf_token": csrf_token}


# ---- Periyodik işler (gelmeyenler, tamamlananlar, bildirimler): dış zamanlayıcı da çalıştırır; o yoksa ya da
# gecikirse sayfa açılışları dakikada en fazla bir kez çalıştırır ----
@app.before_request
def periyodik():
    if request.method == "GET" and request.endpoint != "static":
        servis.periyodik_isler_gerekirse()


@app.context_processor
def bildirim_sayisi():
    if not session.get("student_id"):
        return {}
    return {"okunmamis_bildirim": db.okunmamis_bildirim_sayisi(session["student_id"])}


@app.cli.command("gorevli-yap")
@click.argument("email")
def gorevli_yap(email):
    """Kayıtlı bir hesabı yurt görevlisi yapar:  flask --app app gorevli-yap ornek@universite.edu.tr"""
    if not db.gorevli_yap(email):
        raise click.ClickException(f"{email} ile kayıtlı hesap yok.")
    click.echo(f"{email} artık görevli. Bir sonraki girişte Görevli paneli görünür.")


if __name__ == "__main__":
    # Debug ekranı tarayıcıdan kod çalıştırmaya izin verir; yalnızca geliştirmede FLASK_DEBUG=1 ile açılır
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5001)
