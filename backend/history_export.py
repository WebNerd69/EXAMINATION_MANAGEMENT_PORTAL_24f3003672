import csv
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from celery_app import celery_app
from database.db import get_db_connection


logger = logging.getLogger(__name__)
EXPORT_DIR = Path(__file__).resolve().parent / "private_exports"
EXPORT_RETENTION_DAYS = 7
CSV_HEADERS = (
    "Student ID",
    "Examination Name",
    "Course",
    "Examination Date",
    "Examiner",
    "Marks Obtained",
    "Booking Status",
)


def export_file_path(job_id, file_name=None):
    if len(job_id) != 32 or any(char not in "0123456789abcdef" for char in job_id):
        raise ValueError("Invalid export job ID")
    expected_name = f"{job_id}.csv"
    if file_name is not None and file_name != expected_name:
        raise ValueError("Invalid export file name")
    directory = EXPORT_DIR.resolve()
    path = (directory / expected_name).resolve()
    if path.parent != directory:
        raise ValueError("Invalid export path")
    return path


def _send_ready_email(student_id, job_id):
    from app import app
    from tasks import send_email

    connection = get_db_connection()
    try:
        student = connection.execute(
            "SELECT email FROM users WHERE id = ? AND role = 'student'",
            (student_id,)
        ).fetchone()
    finally:
        connection.close()

    if not student:
        raise ValueError("Export student account was not found")

    with app.app_context():
        send_email(
            student["email"],
            "Your examination history export is ready",
            f"Your CSV export is ready. Sign in and download it from "
            f"/api/student/history/export/{job_id}/download."
        )


@celery_app.task(name="history_export.generate_student_history_export")
def generate_student_history_export(job_id):
    connection = get_db_connection()
    try:
        job = connection.execute(
            "SELECT student_id, status FROM student_history_exports WHERE job_id = ?",
            (job_id,)
        ).fetchone()
        if not job or job["status"] in ("completed", "failed"):
            return {"status": job["status"] if job else "missing"}

        connection.execute(
            "UPDATE student_history_exports SET status = 'processing', updated_at = CURRENT_TIMESTAMP "
            "WHERE job_id = ? AND status IN ('pending', 'processing')",
            (job_id,)
        )
        connection.commit()
        rows = connection.execute(
            """
            SELECT b.student_id, e.examination_name, c.course_name,
                   s.examination_date, u.name AS examiner_name,
                   CASE WHEN ev.status = 'published' THEN ev.total_marks ELSE NULL END AS marks_obtained,
                   b.status AS booking_status
            FROM bookings b
            JOIN examinations e ON e.id = b.examination_id
            JOIN courses c ON c.id = e.course_id
            JOIN slots s ON s.id = b.slot_id
            JOIN users u ON u.id = s.examiner_id
            LEFT JOIN evaluations ev ON ev.booking_id = b.id AND ev.status = 'published'
            WHERE b.student_id = ?
            ORDER BY s.examination_date DESC, e.examination_name
            """,
            (job["student_id"],)
        ).fetchall()
        student_id = job["student_id"]
    finally:
        connection.close()

    final_path = export_file_path(job_id)
    temporary_path = final_path.with_name(f"{job_id}.{os.getpid()}.tmp")
    try:
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        with temporary_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(CSV_HEADERS)
            writer.writerows(tuple(row) for row in rows)
        temporary_path.replace(final_path)

        connection = get_db_connection()
        try:
            connection.execute(
                """UPDATE student_history_exports
                   SET status = 'completed', file_name = ?, completed_at = CURRENT_TIMESTAMP,
                       updated_at = CURRENT_TIMESTAMP, error_detail = NULL
                   WHERE job_id = ? AND status = 'processing'""",
                (final_path.name, job_id)
            )
            connection.commit()
        finally:
            connection.close()
    except Exception as error:
        temporary_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)
        connection = get_db_connection()
        try:
            connection.execute(
                """UPDATE student_history_exports
                   SET status = 'failed', updated_at = CURRENT_TIMESTAMP, error_detail = ?
                   WHERE job_id = ? AND status != 'completed'""",
                (type(error).__name__, job_id)
            )
            connection.commit()
        finally:
            connection.close()
        logger.exception("Student history export generation failed: %s", type(error).__name__)
        return {"status": "failed"}

    connection = get_db_connection()
    try:
        connection.execute(
            "UPDATE student_history_exports SET notification_status = 'sending' WHERE job_id = ? AND notification_status = 'pending'",
            (job_id,)
        )
        claimed = connection.total_changes > 0
        connection.commit()
    finally:
        connection.close()

    if claimed:
        try:
            _send_ready_email(student_id, job_id)
            notification_status = "sent"
            notification_error = None
        except Exception as error:
            notification_status = "failed"
            notification_error = type(error).__name__
            logger.error("Student history export email failed: %s", type(error).__name__)
        connection = get_db_connection()
        try:
            connection.execute(
                "UPDATE student_history_exports SET notification_status = ?, error_detail = ?, updated_at = CURRENT_TIMESTAMP WHERE job_id = ?",
                (notification_status, notification_error, job_id)
            )
            connection.commit()
        finally:
            connection.close()

    return {"status": "completed"}


@celery_app.task(name="history_export.cleanup_expired_student_history_exports")
def cleanup_expired_student_history_exports():
    connection = get_db_connection()
    try:
        expired = connection.execute(
            "SELECT job_id, file_name FROM student_history_exports WHERE expires_at <= CURRENT_TIMESTAMP"
        ).fetchall()
        deleted_files = 0
        for record in expired:
            try:
                export_file_path(record["job_id"], record["file_name"]).unlink(missing_ok=True)
                deleted_files += 1
            except ValueError:
                logger.warning("Skipping invalid expired export path")
        connection.executemany(
            "DELETE FROM student_history_exports WHERE job_id = ? AND expires_at <= CURRENT_TIMESTAMP",
            ((record["job_id"],) for record in expired)
        )
        connection.commit()
        return {"expired_jobs": len(expired), "deleted_files": deleted_files}
    finally:
        connection.close()
