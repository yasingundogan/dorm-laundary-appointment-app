-- 007: WhatsApp bildirimleri kaldırıldı; izin ve gönderim kayıtları silinir (KVKK: gereksiz veri tutulmaz).
alter table students drop column whatsapp_onay_at;
alter table appointments drop column whatsapp_hatirlatma_at;
alter table notifications drop column whatsapp_at;
