from datetime import date


def today_iso():
    return date.today().isoformat()


def is_within_date_window(start, end, today=None):
    today = today or today_iso()
    return bool(start and end and start <= today <= end)


def get_examination_stage(exam, today=None):
    status = exam["status"]
    if status in ("closed", "completed"):
        return "closed"
    if status == "draft":
        return "upcoming"

    today = today or today_iso()
    creation_start = exam["slot_creation_start"]
    creation_end = exam["slot_creation_end"]
    booking_start = exam["slot_booking_start"]
    booking_end = exam["slot_booking_end"]

    if not all((creation_start, creation_end, booking_start, booking_end)):
        return "upcoming"
    if today < creation_start:
        return "upcoming"
    if today <= creation_end:
        return "slot_creation"
    if today < booking_start:
        return "before_booking"
    if today <= booking_end:
        return "booking_open"
    return "booking_closed"


def get_examination_message(exam, stage):
    booking_start = exam["slot_booking_start"]
    messages = {
        "upcoming": "Slot creation has not started yet.",
        "slot_creation": f"Examiners are preparing examination slots. Booking will open on {booking_start}.",
        "before_booking": f"Booking opens on {booking_start}.",
        "booking_open": "Booking is open. Select an available slot.",
        "booking_closed": "The booking period has ended.",
        "closed": "This examination is closed.",
    }
    return messages[stage]
