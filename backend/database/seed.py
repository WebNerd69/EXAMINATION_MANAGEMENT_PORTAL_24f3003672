import os
from pathlib import Path
from dotenv import load_dotenv

from werkzeug.security import generate_password_hash
from database.db import get_db_connection


# Get project root directory
ROOT_DIR = Path(__file__).resolve().parents[2]

# Load .env
ENV_PATH = ROOT_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)


def create_admin():

    name = os.getenv("ADMIN_NAME")
    email = os.getenv("ADMIN_EMAIL")
    password = os.getenv("ADMIN_PASSWORD")

    print("Environment file:", ENV_PATH)
    print("Environment file exists:", ENV_PATH.exists())
    print("Admin email loaded:", bool(email))

    if not all([name, email, password]):
        raise ValueError("Admin credentials are missing from .env")

    if not all([name, email, password]):
        raise ValueError("Admin credentials are missing from .env")
    connection = get_db_connection()

    try:
        existing_admin = connection.execute(
            "SELECT id FROM users WHERE role = 'admin'"
        ).fetchone()
        if existing_admin:
            print("Admin account already exists.")
            return
        password_hash = generate_password_hash(password)
        connection.execute(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES (?, ?, ?, 'admin')
            """,
            (name, email.lower(), password_hash)
        )
        connection.commit()
        print("Admin account created successfully!")

    finally:
        connection.close()












if __name__ == "__main__":
    create_admin()
