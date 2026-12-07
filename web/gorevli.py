"""Yurt görevlisi paneli: arıza bildirimlerini onaylama/reddetme, makineyi arızalı ya da onarıldı işaretleme.
Görevli yalnızca kendi çamaşırhanesini yönetir."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, send_from_directory, session, url_for

import db
import servis
from web import gorevli_gerekli

bp = Blueprint("gorevli", __name__, url_prefix="/gorevli")


def _camasirhane():
    return servis.ogrenci_camasirhanesi(session["student_id"])


@bp.route("")
@gorevli_gerekli
def panel():
    camasirhane = _camasirhane()
    return render_template("gorevli.html", arizalar=db.acik_arizalar(camasirhane),
                           makineler=db.makineler(camasirhane), camasirhane_adi=servis.camasirhane_adi(camasirhane),
                           saatler=db.yogun_saatler(camasirhane),
                           kullanim=db.makine_kullanimi(camasirhane),
                           iptaller=db.iptal_ozeti(camasirhane))


@bp.route("/ariza/<int:report_id>/onayla", methods=["POST"])
@gorevli_gerekli
def ariza_onayla(report_id):
    iptal = servis.ariza_onayla(report_id, _camasirhane())
    if iptal is None:
        abort(404)
    flash(f"Makine arızalı işaretlendi. {iptal} randevu iptal edildi, sahiplerine bildirim gitti." if iptal
          else "Makine arızalı işaretlendi.", "basarili")
    return redirect(url_for("gorevli.panel"))


@bp.route("/ariza/<int:report_id>/reddet", methods=["POST"])
@gorevli_gerekli
def ariza_reddet(report_id):
    rapor = db.ariza_getir(report_id)
    if rapor is None or rapor["laundry_room_id"] != _camasirhane():
        abort(404)
    db.ariza_reddet(report_id)
    flash("Bildirim reddedildi; makine çalışır durumda kalıyor.", "basarili")
    return redirect(url_for("gorevli.panel"))


@bp.route("/ariza/<int:report_id>/foto")
@gorevli_gerekli
def ariza_foto(report_id):
    rapor = db.ariza_getir(report_id)
    if rapor is None or rapor["laundry_room_id"] != _camasirhane() or not rapor["photo_path"]:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_DIR"], rapor["photo_path"])


@bp.route("/makine/<int:machine_id>/onarildi", methods=["POST"])
@gorevli_gerekli
def makine_onarildi(machine_id):
    makine = db.makine_getir(machine_id)
    if makine is None or makine["laundry_room_id"] != _camasirhane():
        abort(404)
    db.makine_onarildi(machine_id)
    flash("Makine yeniden randevuya açıldı.", "basarili")
    return redirect(url_for("gorevli.panel"))
