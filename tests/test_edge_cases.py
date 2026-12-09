"""QA edge-case tests: the 15-minute late-cancellation boundary, dryer bookings, the weekly boundary and the
profile label for fault cancellations. "Now" is the fixed moment from conftest (Wednesday 25 November 2026, 12:00);
some tests move the clock further.

UI strings in the assertions stay in Turkish because the application's interface is Turkish."""
from datetime import datetime, timedelta

import pytest

from conftest import randevu_ekle as add_appointment
import db
import servis
import zaman

PASSWORD = "password123"
THURSDAY = datetime(2026, 11, 26)   # tomorrow
SUNDAY = datetime(2026, 11, 29)     # last day of this week (weekend hours 09-17)
MONDAY = datetime(2026, 11, 30)     # first day of next week


def register_and_login(client, email="a@test.co", phone="05550000001"):
    client.post("/kayit", data={"first_name": "Test", "last_name": "Student", "email": email, "phone": phone,
                                "room": "A-1", "password": PASSWORD, "confirm_password": PASSWORD, "kvkk": "1"})
    client.post("/giris", data={"email": email, "password": PASSWORD})


@pytest.fixture
def env(client, test_db):
    """Logged-in student A plus one washer and one dryer."""
    register_and_login(client)
    washer = test_db.execute("INSERT INTO machines (machine_no, machine_type) VALUES (1, 'washer')").lastrowid
    dryer = test_db.execute("INSERT INTO machines (machine_no, machine_type) VALUES (1, 'dryer')").lastrowid
    test_db.commit()
    student = test_db.execute("SELECT student_id FROM students WHERE student_mail = 'a@test.co'").fetchone()[0]
    return {"client": client, "db": test_db, "washer": washer, "dryer": dryer, "student": student}


def set_clock(monkeypatch, moment):
    monkeypatch.setattr(zaman, "simdi", lambda: moment)


def cancel(env, appointment_id):
    """Cancels through the app's own cancel button and returns the resulting page."""
    return env["client"].post(f"/randevu/{appointment_id}/iptal", follow_redirects=True).get_data(as_text=True)


def status(env, appointment_id):
    return env["db"].execute("SELECT status FROM appointments WHERE appointment_id = ?", (appointment_id,)).fetchone()[0]


def used_quota(env, machine_type, day):
    return db.haftalik_randevu_sayisi(env["student"], zaman.metin(day), machine_type)


# ---- 1. Late cancellation: the 15-minute boundary ----

@pytest.mark.parametrize("time_left, is_late", [
    (timedelta(minutes=16), False),
    (timedelta(minutes=15), False),          # exactly 15 minutes: the rule says "less than 15", so not late
    (timedelta(minutes=14, seconds=59), True),
    (timedelta(seconds=1), True),            # one second before the start it can still be cancelled
])
def test_cancel_15_minute_boundary(env, monkeypatch, time_left, is_late):
    start = THURSDAY.replace(hour=10)
    appointment = add_appointment(env["db"], env["student"], env["washer"], start, "colored")
    set_clock(monkeypatch, start - time_left)

    html = cancel(env, appointment)
    assert status(env, appointment) == "cancelled" and "Randevun iptal edildi." in html
    assert used_quota(env, "washer", start) == (1 if is_late else 0)
    assert ("Son dakika iptali" in html) is is_late


def test_cannot_cancel_at_start_time(env, monkeypatch):
    start = THURSDAY.replace(hour=10)
    appointment = add_appointment(env["db"], env["student"], env["washer"], start, "colored")
    set_clock(monkeypatch, start)
    html = cancel(env, appointment)
    assert status(env, appointment) == "active" and "Yalnızca henüz başlamamış randevular iptal edilebilir." in html


# ---- 2. Dryer ----

def test_late_dryer_cancellation_uses_only_dryer_quota(env, monkeypatch):
    start = THURSDAY.replace(hour=14)
    appointment = add_appointment(env["db"], env["student"], env["dryer"], start)
    set_clock(monkeypatch, start - timedelta(minutes=5))
    cancel(env, appointment)
    assert used_quota(env, "dryer", start) == 1
    assert used_quota(env, "washer", start) == 0


def test_dryer_blocks_two_hours_and_frees_both_when_cancelled(env, client):
    register_and_login(client, "b@test.co", "05550000002")  # student B is now logged in
    other = env["db"].execute("SELECT student_id FROM students WHERE student_mail = 'b@test.co'").fetchone()[0]
    booking = add_appointment(env["db"], env["student"], env["dryer"], THURSDAY.replace(hour=14))

    for hour in ("14:00:00", "15:00:00"):
        _, error = servis.randevu_olustur(other, env["dryer"], f"2026-11-26 {hour}", None)
        assert error == "Bu makine o saatte dolu."
    _, error = servis.randevu_olustur(other, env["dryer"], "2026-11-26 13:00:00", None)  # 13-15 overlaps 14:00
    assert error == "Bu makine o saatte dolu."

    with db.islem() as conn:
        db.randevu_iptal(booking, conn)
    _, error = servis.randevu_olustur(other, env["dryer"], "2026-11-26 15:00:00", None)
    assert error is None


@pytest.mark.parametrize("day, hour, accepted", [
    (THURSDAY, 18, True),    # weekday 18-20: ends exactly at closing time
    (THURSDAY, 19, False),   # would end at 21:00
    (SUNDAY, 15, True),      # weekend 15-17
    (SUNDAY, 16, False),     # would end at 18:00
])
def test_dryer_must_finish_before_closing(env, day, hour, accepted):
    _, error = servis.randevu_olustur(env["student"], env["dryer"], zaman.metin(day.replace(hour=hour)), None)
    assert (error is None) is accepted


# ---- 3. Weekly boundary (Monday-Sunday) ----

def test_sunday_counts_for_this_week_monday_starts_new_week(env):
    student, washer = env["student"], env["washer"]
    assert servis.randevu_olustur(student, washer, "2026-11-25 14:00:00", "colored")[1] is None   # Wednesday
    assert servis.randevu_olustur(student, washer, "2026-11-29 16:00:00", "colored")[1] is None   # Sunday 16-17
    _, error = servis.randevu_olustur(student, washer, "2026-11-29 15:00:00", "colored")
    assert error == "Bu hafta 2 çamaşır hakkını kullandın."
    assert servis.randevu_olustur(student, washer, "2026-11-30 08:00:00", "colored")[1] is None   # Monday: new week
    assert used_quota(env, "washer", SUNDAY) == 2 and used_quota(env, "washer", MONDAY) == 1


def test_late_cancellation_on_sunday_does_not_affect_next_week(env, monkeypatch):
    start = SUNDAY.replace(hour=16)
    appointment = add_appointment(env["db"], env["student"], env["washer"], start, "colored")
    set_clock(monkeypatch, start - timedelta(minutes=5))
    cancel(env, appointment)
    assert used_quota(env, "washer", SUNDAY) == 1
    assert used_quota(env, "washer", MONDAY) == 0


def test_weekly_quota_box_resets_on_monday(env):
    add_appointment(env["db"], env["student"], env["washer"], SUNDAY.replace(hour=10), "colored")
    add_appointment(env["db"], env["student"], env["washer"], SUNDAY.replace(hour=12), "colored")
    assert servis.haftalik_hak(env["student"], "2026-11-29 10:00:00")["kalan"] == 0
    assert servis.haftalik_hak(env["student"], "2026-11-30 10:00:00")["kalan"] == 2


def test_booking_window_ends_on_next_weeks_sunday(env):
    assert servis.randevu_olustur(env["student"], env["washer"], "2026-12-06 10:00:00", "colored")[1] is None
    _, error = servis.randevu_olustur(env["student"], env["washer"], "2026-12-07 10:00:00", "colored")
    assert error == "En fazla 06.12.2026 tarihine kadar randevu alınabilir."


# ---- 4. Fault cancellation and the profile label ----

def test_fault_cancellation_not_shown_as_late_and_not_counted(env, monkeypatch):
    start = THURSDAY.replace(hour=10)
    appointment = add_appointment(env["db"], env["student"], env["washer"], start, "colored")
    set_clock(monkeypatch, start - timedelta(minutes=5))   # staff confirm the fault 5 minutes before the start
    with db.islem() as conn:
        assert db.makineyi_arizali_yap(env["washer"], conn) == 1

    row = env["db"].execute("SELECT status, cancel_reason FROM appointments WHERE appointment_id = ?",
                            (appointment,)).fetchone()
    assert tuple(row) == ("cancelled", "out_of_order")
    html = env["client"].get("/profil").get_data(as_text=True)
    assert "Son dakika iptali" not in html and "İptal edildi" in html
    assert used_quota(env, "washer", start) == 0
    notifications = env["client"].get("/bildirimler").get_data(as_text=True)
    assert "arızalandı" in notifications


def test_fault_and_student_late_cancellation_side_by_side(env, monkeypatch):
    """Same day: one booking cancelled by a fault, one cancelled late by the student.
    Only the student's own cancellation gets the label and uses quota."""
    fault_cancelled = add_appointment(env["db"], env["student"], env["washer"], THURSDAY.replace(hour=10), "colored")
    student_cancelled = add_appointment(env["db"], env["student"], env["dryer"], THURSDAY.replace(hour=14))
    set_clock(monkeypatch, THURSDAY.replace(hour=9, minute=55))
    with db.islem() as conn:
        db.makineyi_arizali_yap(env["washer"], conn)
    set_clock(monkeypatch, THURSDAY.replace(hour=13, minute=50))
    html = cancel(env, student_cancelled)
    assert html.count("Son dakika iptali") == 1
    assert used_quota(env, "washer", THURSDAY) == 0 and used_quota(env, "dryer", THURSDAY) == 1
    assert status(env, fault_cancelled) == "cancelled"
