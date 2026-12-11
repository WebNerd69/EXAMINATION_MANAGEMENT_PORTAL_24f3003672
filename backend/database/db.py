import sqlite3
from pathlib import Path

# Base parent directory
BASE_DIR = Path(__file__).resolve().parent

# Database file path
DATABASE_PATH = BASE_DIR / "emp.db"

# SQL schema path
SCHEMA_PATH = BASE_DIR / "schema.sql"

# returns database connections
def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection

# initialise db if it doesnot exists
def init_db():
    connection = get_db_connection()
    try:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as file:
            schema = file.read()
        connection.executescript(schema)
        connection.commit()
        print("Database initialized successfully!")

    except Exception as error:
        connection.rollback()
        print(f"Database initialization failed: {error}")
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    init_db()
