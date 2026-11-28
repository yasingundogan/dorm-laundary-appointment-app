"""Uygulama içi bildirimler ve dış zamanlayıcının çağırdığı bildirim görevi."""
import hmac
import os

from flask import Blueprint, abort, jsonify, render_template, request, session

import db
import servis
from web import giris_gerekli

bp = Blueprint("bildirim", __name__)


@bp.route("/bildirimler")
@giris_gerekli
def bildirimler():
    liste = db.bildirimler(session["student_id"])
    db.bildirimleri_okundu_yap(session["student_id"])  # liste okunmadan önce alındı: yeni olanlar vurgulu görünür
    return render_template("bildirimler.html", bildirimler=liste, okunmamis_bildirim=0)


@bp.route("/gorev/hatirlatmalar", methods=["POST"])
def gorev():
    """Dış zamanlayıcı (ör. cron-job.org) birkaç dakikada bir X-Cron-Key başlığıyla çağırır: periyodik işler,
    WhatsApp randevu hatırlatmaları ve WhatsApp bildirimleri (çamaşır bitti, sıra boşaldı, iptal).
    Anahtar yoksa ya da yanlışsa adres yokmuş gibi davranır."""
    beklenen = os.environ.get("CRON_KEY", "")
    if not beklenen or not hmac.compare_digest(beklenen, request.headers.get("X-Cron-Key", "")):
        abort(404)
    servis.periyodik_isler()
    hatirlatma, bildirim = servis.whatsapp_hatirlatmalari_gonder(), servis.whatsapp_bildirimleri_gonder()
    return jsonify({k: hatirlatma[k] + bildirim[k] for k in hatirlatma})
