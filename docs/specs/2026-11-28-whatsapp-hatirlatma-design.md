# WhatsApp randevu hatırlatması — tasarım

Tarih: 2026-11-28 · Durum: onaylandı

## Amaç
Öğrenci randevusunu unutmasın: randevudan 1 saat önce WhatsApp'tan tek bir hatırlatma gelsin.
Mesaj: "Merhaba Ayşe, 26.11 Perşembe saat 14:00'te Çamaşır makinesi 2 randevun var. Gelemeyeceksen uygulamadan
iptal edebilirsin."

## Hedefler
- Profil düzenlemede "Randevu hatırlatmalarını WhatsApp'tan al" kutusu (varsayılan kapalı = açık izin, WhatsApp kuralı).
- Randevu başına en fazla bir mesaj, başlangıçtan 1 saat önce (görev hangi dakikada çalışırsa, başlangıca ≤ 60 dk kala).
- Başlangıca 1 saatten az kala alınmış randevuya, iptal edilmiş randevuya, izni kapalı öğrenciye mesaj gitmez.

## Hedef dışı
Diğer bildirimler (bitti, sıra, ilerleme), gelen mesajlar/webhook ("DUR"), iletildi/okundu bilgisi, yeniden deneme.

## Kısıtlar
- Meta WhatsApp Cloud API, onaylı şablon `randevu_hatirlatma` (tr, utility), iki gövde değişkeni:
  {{1}} zaman ("26.11 Perşembe 14:00"), {{2}} makine ("Çamaşır makinesi 2"). Meta kısa metinde çok değişkeni
  reddettiği için (ilk sürüm 4 değişkenle geri çevrildi) ad çıkarıldı, sabit metin uzatıldı.
- Ortam değişkenleri: `WA_TOKEN`, `WA_PHONE_ID`, `CRON_KEY`. Repoya girmez. Ek Python paketi yok (urllib).
- Test numarası yalnızca doğrulanmış ≤5 numaraya gönderir; diğerleri hata döner, hata loglanır.
- "Şimdi" yalnızca `zaman.simdi()`; kurallar saf.

## Yaklaşım
Dış zamanlayıcı (ör. cron-job.org, 5 dakikada bir) `POST /gorev/hatirlatmalar` adresini `X-Cron-Key` başlığıyla
çağırır. Görev, işlem içinde uygun randevuları "gönderildi" işaretleyip (iki kez gitmesin) sonra gönderir; hata
olursa loglanır, tekrar denenmez (geç hatırlatma anlamsız). Web push planı ileride aynı görev iskeletine eklenir.

## Tasarım
- Geçiş 004: `students.whatsapp_onay_at text`, `appointments.whatsapp_hatirlatma_at text`.
- `kurallar.WHATSAPP_HATIRLATMA_ONCESI = timedelta(hours=1)`. Kural (`simdi < baslangic <= simdi + 1 saat` ve
  `olusturma <= baslangic - 1 saat`) tüm randevuları taramamak için SQL'de uygulanır; süre parametre olarak gelir.
- `db`: `whatsapp_onayi_yaz(student_id, acik)`, `hatirlatilacaklari_al(simdi, onceden) -> Row listesi`
  (aktif, izinli, işaretsiz, pencere içinde, 1 saat kuralı; aldıklarını işaretler).
- `whatsapp.py`: `numara(telefon)`, `sablon_gonder(telefon, sablon, degiskenler) -> bool`.
- `servis.whatsapp_hatirlatmalari_gonder() -> {"gonderilen", "hata"}`.
- `web/bildirim.py`: görev adresi; `CRON_KEY` yoksa ya da yanlışsa 404. `app.csrf_kontrol` bu adresi atlar.
- Profil düzenleme: kutu + kısa açıklama; hesap silmede izin kalkar.
- KVKK: WhatsApp hatırlatması isteğe bağlı; telefon numarası, ad ve randevu bilgisi Meta'ya (yurt dışı) aktarılır.
- README: ortam değişkenleri, zamanlayıcı ayarı, şablonun onaya gönderilmesi.
