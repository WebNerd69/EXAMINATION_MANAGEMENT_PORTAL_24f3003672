import os
import ssl
from pathlib import Path

from celery import Celery
from celery.schedules import crontab
from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

redis_url = os.getenv("UPSTASH_REDIS_URL")

if not redis_url:
    raise ValueError("UPSTASH_REDIS_URL is missing from .env")

celery_app = Celery(
    "emp",
    broker=redis_url,
    backend=redis_url,
    include=["tasks", "monthly_report", "history_export"]
)

celery_config = {
    "timezone": "Asia/Kolkata",
    "enable_utc": True,
    "result_expires": 86400,
    "broker_connection_retry_on_startup": True,
    "broker_transport_options": {"visibility_timeout": 3600},
    "beat_schedule": {
        "daily-examination-email-reminders": {
            "task": "tasks.send_daily_exam_reminders",
            "schedule": crontab(hour=8, minute=0)
        },
        "monthly-examination-report": {
            "task": "monthly_report.send_monthly_examination_report",
            "schedule": crontab(day_of_month=1, hour=8, minute=0)
        },
        "cleanup-expired-student-history-exports": {
            "task": "history_export.cleanup_expired_student_history_exports",
            "schedule": crontab(hour=3, minute=0)
        }
    }
}

if redis_url.startswith("rediss://"):
    tls_settings = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
    celery_config["broker_use_ssl"] = tls_settings
    celery_config["redis_backend_use_ssl"] = tls_settings

celery_app.conf.update(celery_config)
