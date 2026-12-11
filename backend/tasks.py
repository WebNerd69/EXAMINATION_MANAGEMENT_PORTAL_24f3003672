import logging
import os
import re
import smtplib
import sqlite3
import ssl
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import parseaddr
from zoneinfo import ZoneInfo

from app import app
from celery_app import celery_app
from database.db import get_db_connection


logger = logging.getLogger(__name__)
REMINDER_TIMEZONE = ZoneInfo("Asia/Kolkata")


def get_reminder_bookings(connection, reminder_date, booking_id=None):
    query = """
        SELECT b.id AS booking_id, b.student_id, b.examination_id,
               u.name AS student_name, u.email AS student_email,
               e.examination_name, e.instructions,
               c.course_name, s.examination_date, s.start_time, s.end_time,
               examiner.name AS examiner_name
        FROM bookings b
        JOIN users u ON b.student_id = u.id
        JOIN examinations e ON b.examination_id = e.id
        JOIN courses c ON e.course_id = c.id
        JOIN slots s ON b.slot_id = s.id
        LEFT JOIN examination_examiners ee
            ON ee.examination_id = e.id AND ee.examiner_id = s.examiner_id
        LEFT JOIN users examiner
            ON examiner.id = ee.examiner_id AND examiner.role = 'examiner'
        WHERE b.status = 'booked'
          AND u.role = 'student'
          AND u.is_active = 1
          AND s.status IN ('available', 'full')
          AND e.status != 'completed'
          AND s.examination_date = ?
    """
    params = [reminder_date]

    if booking_id is not None:
        query += " AND b.id = ?"
        params.append(booking_id)

    query += " ORDER BY b.id"
    return connection.execute(query, params).fetchall()


def valid_email(address):
    parsed = parseaddr(address)[1]
    if parsed != address or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", address):
        return False
    return True


def send_email(student_email, subject, body, html=False):
    server = os.getenv("MAIL_SERVER")
    username = os.getenv("MAIL_USERNAME")
    password = os.getenv("MAIL_PASSWORD")
    sender = os.getenv("MAIL_DEFAULT_SENDER")

    try:
        port = int(os.getenv("MAIL_PORT", ""))
    except ValueError as error:
        raise ValueError("MAIL_PORT must be an integer") from error

    use_tls = os.getenv("MAIL_USE_TLS", "").strip().lower() in ("true", "1", "yes")
    if not all((server, username, password, sender)) or not 1 <= port <= 65535 or not use_tls:
        raise ValueError("SMTP settings are incomplete or TLS is disabled")
    if not valid_email(student_email) or not valid_email(parseaddr(sender)[1]):
        raise ValueError("Invalid email address")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = student_email
    message.set_content(body, subtype="html" if html else "plain")

    with smtplib.SMTP(server, port, timeout=20) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ssl.create_default_context())
        smtp.ehlo()
        smtp.login(username, password)
        smtp.send_message(message)


def claim_reminder(connection, student_id, examination_id, reminder_date):
    connection.execute("BEGIN IMMEDIATE")
    cursor = connection.execute(
        """
        INSERT OR IGNORE INTO email_reminder_deliveries
            (student_id, examination_id, reminder_date, status, attempt_count, last_attempt_at)
        VALUES (?, ?, ?, 'pending', 1, CURRENT_TIMESTAMP)
        """,
        (student_id, examination_id, reminder_date)
    )

    if cursor.rowcount:
        delivery_id = cursor.lastrowid
        connection.commit()
        return delivery_id

    delivery = connection.execute(
        """
        SELECT id, status FROM email_reminder_deliveries
        WHERE student_id = ? AND examination_id = ? AND reminder_date = ?
        """,
        (student_id, examination_id, reminder_date)
    ).fetchone()

    if delivery and delivery["status"] == "retryable":
        cursor = connection.execute(
            """
            UPDATE email_reminder_deliveries
            SET status = 'pending', attempt_count = attempt_count + 1,
                updated_at = CURRENT_TIMESTAMP, last_attempt_at = CURRENT_TIMESTAMP,
                error_detail = NULL
            WHERE id = ? AND status = 'retryable'
            """,
            (delivery["id"],)
        )
        connection.commit()
        return delivery["id"] if cursor.rowcount else None

    connection.commit()
    return None


def update_delivery(connection, delivery_id, status, error_detail=None):
    sent_at = "CURRENT_TIMESTAMP" if status == "sent" else "NULL"
    connection.execute(
        f"""
        UPDATE email_reminder_deliveries
        SET status = ?, updated_at = CURRENT_TIMESTAMP,
            sent_at = {sent_at}, error_detail = ?
        WHERE id = ? AND status = 'pending'
        """,
        (status, error_detail, delivery_id)
    )
    connection.commit()


def temporary_smtp_error(error):
    if isinstance(error, smtplib.SMTPResponseException):
        return 400 <= error.smtp_code < 500
    return isinstance(error, (smtplib.SMTPServerDisconnected, TimeoutError, OSError))


def safe_error_detail(error):
    if isinstance(error, smtplib.SMTPResponseException):
        return f"{type(error).__name__}: SMTP {error.smtp_code}"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "SMTP recipient refused"
    if isinstance(error, ValueError):
        return str(error)[:200]
    return type(error).__name__


def reminder_body(booking):
    examiner_name = booking["examiner_name"] or "Not assigned"
    instructions = booking["instructions"] or "No additional instructions provided."
    if not booking["examiner_name"]:
        logger.warning(
            "Reminder has no assigned examiner: booking_id=%s examination_id=%s",
            booking["booking_id"], booking["examination_id"]
        )

    return (
        "Dear Student,\n\n"
        "This is a reminder about your upcoming examination.\n\n"
        f"Examination Name: {booking['examination_name']}\n"
        f"Course: {booking['course_name']}\n"
        f"Date: {booking['examination_date']}\n"
        f"Time: {booking['start_time']} - {booking['end_time']}\n"
        f"Examiner: {examiner_name}\n"
        f"Instructions: {instructions}\n\n"
        "Please make sure you are prepared and available for your scheduled examination.\n\n"
        "Regards,\n"
        "Examination Management Portal"
    )


@celery_app.task(bind=True, name="tasks.send_daily_exam_reminders", max_retries=3)
def send_daily_exam_reminders(self):
    reminder_date = (datetime.now(REMINDER_TIMEZONE).date() + timedelta(days=1)).isoformat()

    try:
        with app.app_context():
            connection = get_db_connection()
            try:
                bookings = get_reminder_bookings(connection, reminder_date)
                booking_ids = [row["booking_id"] for row in bookings]
            finally:
                connection.close()
    except sqlite3.Error as error:
        logger.error("Reminder selection database failure: %s", type(error).__name__)
        raise self.retry(countdown=60)

    enqueue_error = None
    for booking_id in booking_ids:
        try:
            send_exam_reminder.apply_async(args=(booking_id, reminder_date))
        except Exception as error:
            logger.error("Reminder enqueue failed: booking_id=%s error=%s", booking_id, type(error).__name__)
            enqueue_error = error

    if enqueue_error:
        raise self.retry(countdown=60)

    logger.info("Queued examination reminders: reminder_date=%s count=%s", reminder_date, len(booking_ids))
    return {"reminder_date": reminder_date, "queued": len(booking_ids)}


@celery_app.task(bind=True, name="tasks.send_exam_reminder", max_retries=3)
def send_exam_reminder(self, booking_id, reminder_date):
    try:
        reminder_date = date.fromisoformat(reminder_date).isoformat()
        with app.app_context():
            connection = get_db_connection()
            try:
                booking = get_reminder_bookings(connection, reminder_date, booking_id)
                if not booking:
                    return {"status": "skipped", "reason": "booking is no longer eligible"}

                booking = booking[0]
                delivery_id = claim_reminder(
                    connection, booking["student_id"], booking["examination_id"], reminder_date
                )
                if delivery_id is None:
                    return {"status": "skipped", "reason": "reminder already claimed or sent"}

                if not valid_email(booking["student_email"]):
                    update_delivery(connection, delivery_id, "failed", "Invalid recipient email")
                    logger.error("Reminder has invalid recipient: booking_id=%s", booking_id)
                    return {"status": "failed", "reason": "invalid recipient"}

                body = reminder_body(booking)
                try:
                    send_email(
                        booking["student_email"],
                        "Upcoming Examination Reminder",
                        body
                    )
                except Exception as error:
                    retryable = temporary_smtp_error(error) and self.request.retries < self.max_retries
                    status = "retryable" if retryable else "failed"
                    update_delivery(connection, delivery_id, status, safe_error_detail(error))
                    logger.error(
                        "Reminder delivery failed: booking_id=%s error=%s retryable=%s",
                        booking_id, type(error).__name__, retryable
                    )
                    if retryable:
                        raise self.retry(countdown=min(60 * (2 ** self.request.retries), 900))
                    return {"status": "failed", "reason": safe_error_detail(error)}

                update_delivery(connection, delivery_id, "sent")
            finally:
                connection.close()
    except sqlite3.Error as error:
        logger.error("Reminder database failure: booking_id=%s error=%s", booking_id, type(error).__name__)
        raise self.retry(countdown=60)

    logger.info("Reminder sent: booking_id=%s examination_id=%s", booking_id, booking["examination_id"])
    return {"status": "sent", "booking_id": booking_id}
