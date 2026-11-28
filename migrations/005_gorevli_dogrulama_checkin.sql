-- 005: Görevli rolü, e-posta doğrulaması, oturum sürümü, check-in ve bildirimlerin WhatsApp'tan gönderilmesi.

-- is_staff: yurt görevlisi (arıza bildirimlerini onaylar, makineyi arızalı/onarıldı işaretler). Kendi çamaşırhanesini yönetir.
alter table students add column is_staff integer not null default 0 check (is_staff in (0, 1));
-- E-posta doğrulanana kadar giriş yapılamaz. Bu geçişten önceki hesaplar doğrulanmış sayılır: kimse dışarıda kalmasın.
alter table students add column email_dogrulandi_at text;
update students set email_dogrulandi_at = '2026-11-28 00:00:00';
-- Şifre değişince ya da hesap silinince artar: başka cihazlarda açık kalan eski oturumlar geçersiz olur.
alter table students add column oturum_surumu integer not null default 0;

-- Check-in: öğrenci başlangıçtan sonraki 15 dakika içinde "Başladım"a basar; basmazsa randevu no_show olur.
-- Bu geçişten önce alınmış randevular check-in gerektirmez (başlangıç saatiyle check-in yapılmış sayılır).
alter table appointments add column check_in_at text;
update appointments set check_in_at = start_time;

-- Bildirimler: 'iptal' türü eklenir (makine arızalandı / gelinmedi) ve WhatsApp gönderimi işaretlenir.
-- SQLite check kısıtını değiştiremediği için tablo yeniden kurulur.
create table notifications_yeni (
    notification_id integer primary key,
    student_id      integer not null references students(student_id),
    appointment_id  integer references appointments(appointment_id),
    kind            text    not null check (kind in ('hatirlatma', 'bitti', 'sira', 'iptal')),
    message         text    not null,
    link            text,
    created_at      text    not null default (datetime('now', 'localtime')),
    read_at         text,
    whatsapp_at     text,   -- WhatsApp'a gönderilmek üzere ele alındığı an (gönderilmese de bir daha bakılmaz)
    unique (kind, appointment_id)
);
-- Eski bildirimler WhatsApp'tan gönderilmez
insert into notifications_yeni (notification_id, student_id, appointment_id, kind, message, link, created_at, read_at, whatsapp_at)
    select notification_id, student_id, appointment_id, kind, message, link, created_at, read_at, created_at from notifications;
drop table notifications;
alter table notifications_yeni rename to notifications;
create index notifications_by_student on notifications (student_id, read_at);
