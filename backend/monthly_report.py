import html
import logging
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app import app
from celery_app import celery_app
from database.db import get_db_connection
from tasks import send_email, temporary_smtp_error


logger = logging.getLogger(__name__)
REPORT_TIMEZONE = ZoneInfo("Asia/Kolkata")


def previous_month_period(today=None):
    if today is None:
        today = datetime.now(REPORT_TIMEZONE).date()
    elif isinstance(today, datetime):
        today = today.date()

    end = today.replace(day=1)
    start = (end - timedelta(days=1)).replace(day=1)
    return start.isoformat(), end.isoformat()


def get_monthly_report_data(connection, start_date, end_date):
    examinations_conducted = connection.execute(
        """
        SELECT COUNT(DISTINCT examinations.id)
        FROM examinations
        JOIN slots ON slots.examination_id = examinations.id
        WHERE slots.status = 'completed'
          AND slots.examination_date >= ? AND slots.examination_date < ?
        """,
        (start_date, end_date)
    ).fetchone()[0]

    students_evaluated = connection.execute(
        """
        SELECT COUNT(DISTINCT bookings.student_id)
        FROM evaluations
        JOIN bookings ON bookings.id = evaluations.booking_id
        JOIN slots ON slots.id = bookings.slot_id
        WHERE evaluations.status IN ('submitted', 'published')
          AND slots.examination_date >= ? AND slots.examination_date < ?
        """,
        (start_date, end_date)
    ).fetchone()[0]

    completed_bookings = connection.execute(
        """
        SELECT COUNT(*)
        FROM bookings
        JOIN slots ON slots.id = bookings.slot_id
        WHERE bookings.status = 'completed'
          AND slots.examination_date >= ? AND slots.examination_date < ?
        """,
        (start_date, end_date)
    ).fetchone()[0]

    pending_evaluations = connection.execute(
        """
        SELECT COUNT(*)
        FROM evaluations
        JOIN bookings ON bookings.id = evaluations.booking_id
        JOIN slots ON slots.id = bookings.slot_id
        WHERE evaluations.status = 'pending'
          AND slots.examination_date >= ? AND slots.examination_date < ?
        """,
        (start_date, end_date)
    ).fetchone()[0]

    examiners = connection.execute(
        """
        SELECT users.name, COUNT(evaluations.id) AS activity_count
        FROM evaluations
        JOIN users ON users.id = evaluations.examiner_id
        JOIN bookings ON bookings.id = evaluations.booking_id
        JOIN slots ON slots.id = bookings.slot_id
        WHERE users.role = 'examiner'
          AND slots.examination_date >= ? AND slots.examination_date < ?
        GROUP BY users.id, users.name
        ORDER BY activity_count DESC, users.name ASC
        LIMIT 5
        """,
        (start_date, end_date)
    ).fetchall()

    return {
        "examinations_conducted": examinations_conducted,
        "students_evaluated": students_evaluated,
        "completed_bookings": completed_bookings,
        "pending_evaluations": pending_evaluations,
        "examiners": [dict(row) for row in examiners]
    }


def monthly_report_html(data, reporting_month, generated_at):
    examiner_rows = "".join(
        "<tr>"
        f"<td style='padding:8px;border-bottom:1px solid #ddd'>{html.escape(examiner['name'])}</td>"
        f"<td style='padding:8px;border-bottom:1px solid #ddd;text-align:right'>{examiner['activity_count']}</td>"
        "</tr>"
        for examiner in data["examiners"]
    ) or "<tr><td colspan='2' style='padding:8px'>No examiner activity recorded.</td></tr>"

    return f"""<!doctype html>
<html>
<body style="margin:0;padding:24px;background:#f3f5f7;font-family:Arial,sans-serif;color:#263238">
  <div style="max-width:680px;margin:0 auto;background:#fff;padding:28px;border-radius:8px">
    <h1 style="margin-top:0;color:#17324d">Monthly Examination Report</h1>
    <p><strong>Reporting month:</strong> {html.escape(reporting_month)}</p>
    <p><strong>Generated:</strong> {html.escape(generated_at)}</p>
    <h2 style="font-size:18px;color:#17324d">Summary</h2>
    <table style="width:100%;border-collapse:collapse">
      <tr><td style="padding:8px;border-bottom:1px solid #ddd">Examinations conducted</td><td style="padding:8px;text-align:right">{data['examinations_conducted']}</td></tr>
      <tr><td style="padding:8px;border-bottom:1px solid #ddd">Students evaluated</td><td style="padding:8px;text-align:right">{data['students_evaluated']}</td></tr>
      <tr><td style="padding:8px;border-bottom:1px solid #ddd">Completed bookings</td><td style="padding:8px;text-align:right">{data['completed_bookings']}</td></tr>
      <tr><td style="padding:8px;border-bottom:1px solid #ddd">Pending evaluations</td><td style="padding:8px;text-align:right">{data['pending_evaluations']}</td></tr>
    </table>
    <h2 style="font-size:18px;color:#17324d">Most active examiners</h2>
    <table style="width:100%;border-collapse:collapse">
      <thead><tr><th style="padding:8px;text-align:left;border-bottom:2px solid #17324d">Examiner</th><th style="padding:8px;text-align:right;border-bottom:2px solid #17324d">Activities</th></tr></thead>
      <tbody>{examiner_rows}</tbody>
    </table>
  </div>
</body>
</html>"""


def release_report_key(redis_client, key):
    try:
        redis_client.delete(key)
    except Exception as error:
        logger.error("Monthly report lock release failed: %s", type(error).__name__)


def set_report_state(redis_client, key, state):
    try:
        redis_client.set(key, state)
    except Exception as error:
        logger.error("Monthly report state update failed: %s", type(error).__name__)


@celery_app.task(bind=True, name="monthly_report.send_monthly_examination_report", max_retries=3)
def send_monthly_examination_report(self):
    today = datetime.now(REPORT_TIMEZONE).date()
    start_date, end_date = previous_month_period(today)
    reporting_month = date.fromisoformat(start_date).strftime("%B %Y")
    redis_client = app.extensions["redis"]
    report_key = f"monthly-examination-report:{start_date[:7]}"

    try:
        claimed = redis_client.set(report_key, "pending", nx=True)
    except Exception as error:
        logger.error("Monthly report Redis failure: %s", type(error).__name__)
        raise self.retry(countdown=60)

    if not claimed:
        logger.info("Monthly report already claimed: month=%s", reporting_month)
        return {"status": "skipped", "month": reporting_month}

    try:
        with app.app_context():
            connection = get_db_connection()
            try:
                admin = connection.execute(
                    "SELECT email FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id LIMIT 1"
                ).fetchone()
                data = get_monthly_report_data(connection, start_date, end_date)
            finally:
                connection.close()
    except sqlite3.Error as error:
        release_report_key(redis_client, report_key)
        logger.error("Monthly report database failure: %s", type(error).__name__)
        raise self.retry(countdown=60)

    if not admin:
        set_report_state(redis_client, report_key, "failed")
        logger.error("Monthly report has no active admin recipient: month=%s", reporting_month)
        return {"status": "failed", "reason": "no active admin recipient"}

    generated_at = datetime.now(REPORT_TIMEZONE).strftime("%d %B %Y %H:%M IST")
    body = monthly_report_html(data, reporting_month, generated_at)
    subject = f"Monthly Examination Report - {reporting_month}"

    try:
        send_email(admin["email"], subject, body, html=True)
    except Exception as error:
        retryable = temporary_smtp_error(error) and self.request.retries < self.max_retries
        if retryable:
            release_report_key(redis_client, report_key)
            logger.error("Monthly report delivery failed: %s; retrying", type(error).__name__)
            raise self.retry(countdown=min(60 * (2 ** self.request.retries), 900))

        set_report_state(redis_client, report_key, "failed")
        logger.error("Monthly report delivery failed: %s", type(error).__name__)
        return {"status": "failed", "reason": type(error).__name__}

    set_report_state(redis_client, report_key, "sent")
    logger.info("Monthly examination report sent: month=%s", reporting_month)
    return {"status": "sent", "month": reporting_month}
