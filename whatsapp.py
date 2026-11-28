"""WhatsApp Cloud API (Meta): onaylı şablonla mesaj gönderme. Ek paket gerektirmez.

Ayarlar ortam değişkenlerinden: WA_TOKEN (erişim anahtarı), WA_PHONE_ID (gönderen numaranın Phone number ID'si).
"""
import json
import logging
import os
import urllib.request

API = "https://graph.facebook.com/v24.0"
log = logging.getLogger(__name__)


def numara(telefon):
    """Kayıttaki numara → WhatsApp biçimi: '0555 123 45 67' / '+90 555…' → '905551234567'."""
    rakamlar = "".join(c for c in telefon if c.isdigit())
    return "90" + rakamlar[1:] if rakamlar.startswith("0") else rakamlar


def _istek(govde):
    istek = urllib.request.Request(
        f"{API}/{os.environ['WA_PHONE_ID']}/messages",
        data=json.dumps(govde).encode(),
        headers={"Authorization": f"Bearer {os.environ['WA_TOKEN']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(istek, timeout=15):  # 4xx/5xx HTTPError fırlatır
        pass


def sablon_gonder(telefon, sablon, degiskenler, dil="tr"):
    """Şablonu gövde değişkenleriyle gönderir. Başarılıysa True; hata loglanır, yükseltilmez (diğer mesajlar sürsün)."""
    govde = {
        "messaging_product": "whatsapp", "to": numara(telefon), "type": "template",
        "template": {"name": sablon, "language": {"code": dil},
                     "components": [{"type": "body", "parameters": [{"type": "text", "text": d} for d in degiskenler]}]},
    }
    try:
        _istek(govde)
        return True
    except Exception as hata:  # ağ hatası, zaman aşımı, Meta'nın hata yanıtı
        ayrinti = hata.read().decode(errors="replace")[:300] if hasattr(hata, "read") else ""
        log.warning("WhatsApp gönderilemedi (%s): %s %s", sablon, hata, ayrinti)
        return False
