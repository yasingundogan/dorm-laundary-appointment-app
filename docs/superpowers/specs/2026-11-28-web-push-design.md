# Telefon bildirimleri (web push) — tasarım

Tarih: 2026-11-28 · Durum: onaylandı

## Amaç
Bugün bildirimler yalnızca uygulama içinde ve yalnızca öğrenci bir sayfa açınca üretiliyor; telefon cebindeyken
hiçbir şey gelmiyor. Amaç: randevu hatırlatması, çamaşırın ilerleyişi/bitişi ve "sıradaki saat boşaldı" haberlerinin
uygulama kapalıyken telefona, kilit ekranına düşmesi.

## Hedefler
- PWA: uygulama ana ekrana eklenebilir (manifest + service worker).
- Öğrenci bildirimleri tek dokunuşla açar (izin bir düğmeyle istenir); birden çok cihaz desteklenir.
- Kilit ekranında randevu başına **tek bir bildirim** durur ve adım adım güncellenir (aynı `tag`):
  1. Randevuya 30 dk kala: "… randevun 30 dakika içinde başlıyor (14:00)"
  2. Başlangıçta: "Çamaşır makinesi 2 · Bitiş 14:35"
  3. Bitişe 15 dk kala: "15 dk kaldı" (süre 15 dk'dan kısa değilse)
  4. Bitişe 5 dk kala: "5 dk kaldı"
  5. Bitişte: "Bitti, makineden al"
  Ara adımlar (2-4) sessiz güncellenir (`renotify: false`); 1, 5 ve sıra bildirimi ses/titreşimle gelir.
- Sıra bildirimi ("beklediğin saat boşaldı") ayrı bildirim olarak, en geç 1 dakika gecikmeyle gider.
- Bildirime dokununca ilgili sayfa açılır.

## Hedef dışı
Bildirim türü tercihleri, sessiz saatler, e-posta, WhatsApp, saniye saniye canlı sayaç (iOS Live Activity /
Android chronometer: yerel uygulama gerektirir, ayrı proje).

## Kısıtlar
- iPhone'da web push yalnızca ana ekrana eklenmiş uygulamada çalışır (iOS 16.4+). Eklenmemişse yönerge gösterilir.
- Barındırma PythonAnywhere ücretsiz: zamanlanmış görev olmayabilir → tetikleme dış zamanlayıcıyla (ör. cron-job.org)
  gizli bir adrese dakikada bir istek. Dışarıya bağlantı izin listesine bağlı; push sunucuları engelliyse ücretli plan
  gerekir. Yayından önce küçük bir betikle denenecek.
- Anahtarlar ortam değişkeninden: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (mailto:), `CRON_KEY`.
  Repoya girmez.
- "Şimdi" her zaman `zaman.simdi()`; iş kuralları (`kurallar.py`) saf kalır.

## Yaklaşımlar
- **Web push (seçildi):** telefonun kendi bildirimi, öğrenciye ek hesap gerekmez, PWA ile birlikte gelir.
  Bedeli bir bağımlılık (`pywebpush` → `cryptography`) ve iPhone'da ana ekrana ekleme şartı.
- Telegram botu: en az kod, ama öğrenci Telegram kullanmalı; kullanıcı WhatsApp istedi → ayrı proje.
- E-posta: dakikası önemli haber için yavaş; kimlik doğrulama/şifre sıfırlama projesinde kullanılacak.

## Tasarım
**Veri (geçiş 005):**
- `push_subscriptions(subscription_id, student_id → students, endpoint unique, p256dh, auth, created_at)`.
- `notifications.sent_at` (telefona gönderildi mi). Uygulama içi liste (hatırlatma, bitti, sıra) aynen kalır.
- `appointments.push_asamasi` (son gönderilen ilerleme adımı: başladı / 15 / 5). Ara adımlar uygulama içi listeye
  yazılmaz; liste yıkama başına 4 kayıtla dolmasın.

**Kural (kurallar.py, saf):** `ilerleme_asamasi(baslangic, bitis, simdi)` → `None | "basladi" | "kalan15" | "kalan5"`
(bitiş "bitti" bildirimine kalır). Kaçırılan adımlar atlanır: yalnızca o anki adım gönderilir.

**Görev adresi:** `POST /gorev/bildirimler` (başlıkta/formda `CRON_KEY`, yanlışsa 404). Her çağrıda:
1. `gecmis_randevulari_tamamla()`; tüm öğrenciler için `bildirimleri_uret` (öğrenci parametresi isteğe bağlı olur).
2. `sent_at` boş bildirimler aboneliği olan öğrencilere gönderilir, `sent_at` yazılır.
3. Aboneliği olan öğrencilerin çalışan randevularında adım değiştiyse ilerleme bildirimi gider, `push_asamasi` yazılır.
4. Push sunucusu 404/410 dönerse abonelik silinir; diğer hatalar kaydı bozmaz, sonraki çağrıda yeniden denenir.
Randevu bildirimleri `tag = "randevu-<id>"`, sıra bildirimleri `tag = "sira-<id>"`.

**Web:** `GET /sw.js` (kök kapsam), `static/manifest.webmanifest`, 192/512 px ikonlar (mevcut logodan).
`POST /bildirim/abone` ve `POST /bildirim/abonelik-sil` (CSRF korumalı, giriş gerekli). Bildirimler sayfasında
"Telefon bildirimlerini aç/kapat" düğmesi; ilk randevudan sonra öneri mesajı; iPhone + ana ekranda değil → yönerge.
Sayfa açılınca bildirim üretme (mevcut kısayol) geliştirme için yerinde kalır.

**KVKK:** aydınlatma metnine cihaz aboneliği verisi ve yurt dışındaki push sunucuları (Google, Apple, Mozilla).
Hesap silmede abonelikler de silinir.

**Testler:** abonelik kaydı/silme, yanlış `CRON_KEY` reddi, her bildirimin bir kez gönderilmesi, adımların doğru
sırayla ve bir kez gitmesi, 410'da aboneliğin silinmesi, hesap silmede aboneliklerin gitmesi. `webpush` taklit edilir.

## Uygulayıcıya kalanlar
İkon üretim yöntemi, öneri mesajının tam metni, service worker'ın önbellek kullanıp kullanmayacağı (gerek yok;
çevrimdışı mod hedef dışı).
