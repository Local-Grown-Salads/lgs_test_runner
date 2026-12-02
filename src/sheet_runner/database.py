"""SQLite database handling for test run history."""

import sqlite3
from pathlib import Path

# We store the database in the same directory as the app
DB_PATH = Path("test_history.db")


def init_db():
    """Initialize the database and create the table if it doesn't exist."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                worksheet_name TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                passed INTEGER NOT NULL,
                failed INTEGER NOT NULL,
                total INTEGER NOT NULL,
                report_html TEXT NOT NULL
            )
        """)
        conn.commit()


def save_run(
    worksheet_name: str, timestamp: str, passed: int, failed: int, total: int, report_html: str
):
    """Save a test run to the database."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO test_runs (worksheet_name, timestamp, passed, failed, total, report_html)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (worksheet_name, timestamp, passed, failed, total, report_html),
        )
        conn.commit()


def get_all_runs():
    """Fetch all test runs from the database, newest first."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, worksheet_name, timestamp, passed, failed, total
            FROM test_runs
            ORDER BY id DESC
        """)
        return cursor.fetchall()


def get_run_by_id(run_id: int):
    """Fetch a specific run's HTML report by ID."""
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT report_html
            FROM test_runs
            WHERE id = ?
        """,
            (run_id,),
        )
        result = cursor.fetchone()
        return result[0] if result else None
