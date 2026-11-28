# WhatsApp Randevu Hatırlatması Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** İzin veren öğrenciye randevudan 1 saat önce tek bir WhatsApp hatırlatması gitsin.
**Architecture:** Dış zamanlayıcı → `POST /gorev/hatirlatmalar` → `servis.whatsapp_hatirlatmalari_gonder()` → `whatsapp.sablon_gonder()` (urllib, Meta Cloud API).
**Tech Stack:** Flask 3.1, SQLite, urllib, pytest.
**Spec:** `docs/superpowers/specs/2026-11-28-whatsapp-hatirlatma-design.md`

## Global Constraints
- Şablon `randevu_hatirlatma`, dil `tr`, değişkenler: ad, "GG.AA Gün", "SS:DD", "<Çamaşır|Kurutma> makinesi <no>".
- `WA_TOKEN`, `WA_PHONE_ID`, `CRON_KEY` yalnızca ortamdan; ek paket yok; "şimdi" `zaman.simdi()`.
- Görev adresi `CRON_KEY` yok/yanlışsa 404; CSRF yalnızca bu adreste atlanır.

## Review Focus
1. Görev iki kez çalışırsa ikinci mesaj gitmemeli → `test_iki_kez_calisinca_tek_mesaj`.
2. Meta hata/zaman aşımı diğer öğrencileri durdurmamalı → `test_bir_hata_digerlerini_durdurmaz`.
3. `CRON_KEY` tanımsızken boş başlık kabul edilmemeli → `test_cron_key_yoksa_404`.
4. Randevu iptal edilince mesaj gitmemeli → `test_iptal_edilene_gitmez`.
5. Telefon "0555 123 45 67" biçimindeyse 90'lı biçime çevrilmeli → `test_numara_bicimi`.

### Task 1: Geçiş + kural + veritabanı
- [ ] Testler (`tests/test_whatsapp.py`, `tests/test_kurallar.py`): `whatsapp_hatirlatmasi_gerekir_mi` sınırları;
  `hatirlatilacaklari_al` izin/iptal/pencere/1-saat kuralı ve ikinci çağrıda boş dönmesi. FAIL gör.
- [ ] `migrations/004_whatsapp.sql`, `kurallar.whatsapp_hatirlatmasi_gerekir_mi(baslangic, olusturma, simdi) -> bool`,
  `db.whatsapp_onayi_yaz(student_id, acik: bool)`, `db.hatirlatilacaklari_al(simdi: str, bir_saat_sonra: str) -> list[Row]`
  (`appointment_id, start_time, student_name, student_phone_no, machine_type, machine_no`), `ogrenci_getir` `whatsapp_onay_at` döndürür,
  `ogrenci_anonimlestir` izni siler. Tümü PASS.

### Task 2: Gönderim + görev adresi
- [ ] Testler: `test_numara_bicimi`, `test_cron_key_*`, `test_izinli_ogrenciye_sablon_gider` (şablon adı, dil, 4 değişken),
  `test_iki_kez_calisinca_tek_mesaj`, `test_iptal_edilene_gitmez`, `test_bir_hata_digerlerini_durdurmaz`. `whatsapp._istek` taklit edilir.
- [ ] `whatsapp.py`: `numara(telefon) -> str`, `sablon_gonder(telefon, sablon, degiskenler) -> bool` (hata → log + False).
  `servis.whatsapp_hatirlatmalari_gonder() -> dict`; `web/bildirim.py` `POST /gorev/hatirlatmalar` (endpoint `bildirim.gorev`); `app.py` CSRF istisnası. PASS.

### Task 3: Profil kutusu, KVKK, README
- [ ] Testler: profil düzenlemede kutu açılır/kapanır (`whatsapp_onay_at` dolu/boş); `/kvkk` "WhatsApp" ve "Meta" içerir. FAIL gör.
- [ ] `profil_duzenle.html` kutu + açıklama; `web/profil.py` kaydeder; KVKK metni; README "WhatsApp hatırlatması" bölümü. Tüm testler PASS.
