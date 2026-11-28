-- 004: WhatsApp randevu hatırlatması.
-- whatsapp_onay_at: öğrencinin hatırlatmaları açtığı an (NULL = kapalı). WhatsApp, işletmenin kendiliğinden
-- mesaj atması için açık izin ister; varsayılan kapalıdır.
-- whatsapp_hatirlatma_at: bu randevu için hatırlatmanın gönderildiği an; her randevuya en fazla bir mesaj gider.
alter table students add column whatsapp_onay_at text;
alter table appointments add column whatsapp_hatirlatma_at text;
