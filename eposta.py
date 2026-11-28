"""E-posta gönderme (SMTP). Ek paket gerektirmez.

Ayarlar ortam değişkenlerinden: SMTP_HOST, SMTP_PORT (varsayılan 587, STARTTLS), SMTP_USER, SMTP_PASSWORD,
SMTP_FROM (yoksa SMTP_USER). SMTP_HOST verilmezse (geliştirme) e-posta gönderilmez, sunucu konsoluna yazılır:
doğrulama / şifre sıfırlama bağlantısı oradan açılır.
"""
import logging
import os
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


def gonder(alici, konu, metin):
    """Başarılıysa True; hata loglanır, yükseltilmez (kullanıcıya genel bir mesaj gösterilir)."""
    host = os.environ.get("SMTP_HOST")
    if not host:
        print(f"\n--- E-posta (SMTP_HOST yok, gönderilmedi) ---\nKime: {alici}\nKonu: {konu}\n\n{metin}\n---\n", flush=True)
        return True
    mesaj = EmailMessage()
    mesaj["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER")
    mesaj["To"] = alici
    mesaj["Subject"] = konu
    mesaj.set_content(metin)
    try:
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=15) as smtp:
            smtp.starttls()
            if os.environ.get("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
            smtp.send_message(mesaj)
        return True
    except Exception as hata:  # bağlantı, kimlik doğrulama, zaman aşımı
        log.warning("E-posta gönderilemedi (%s): %s", konu, hata)
        return False
