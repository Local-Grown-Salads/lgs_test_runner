"""SQLite database handling for test run history."""

import os
import sqlite3
from pathlib import Path

# Load from env, default to local file
DB_PATH = Path(os.getenv("TEST_DB_PATH", "test_history.db"))


def get_connection():
    """Get a database connection."""
    return sqlite3.connect(DB_PATH)


def init_db():
    """Initialize the database and create the tables if they don't exist."""
    with get_connection() as conn:
        cursor = conn.cursor()
        # Table 1: High-level run summary
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                worksheet_name TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                passed INTEGER NOT NULL,
                failed INTEGER NOT NULL,
                total INTEGER NOT NULL
            )
        """)
        # Table 2: Individual test details (for debugging)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test_details (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                test_name TEXT NOT NULL,
                function TEXT NOT NULL,
                expected TEXT,
                actual TEXT,
                passed BOOLEAN NOT NULL,
                message TEXT,
                FOREIGN KEY (run_id) REFERENCES test_runs(id)
            )
        """)
        conn.commit()


def save_run(results: dict):
    """Save a test run and its individual test details to the database."""
    with get_connection() as conn:
        cursor = conn.cursor()

        # 1. Insert the high-level summary
        cursor.execute(
            """
            INSERT INTO test_runs (worksheet_name, timestamp, passed, failed, total)
            VALUES (?, datetime('now'), ?, ?, ?)
        """,
            (results["worksheet_name"], results["passed"], results["failed"], results["total"]),
        )

        run_id = cursor.lastrowid

        # 2. Insert each individual test result
        for detail in results["details"]:
            cursor.execute(
                """
                INSERT INTO test_details
                (run_id, test_name, function, expected, actual, passed, message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    run_id,
                    detail["test_name"],
                    detail["function"],
                    str(detail.get("expected", "")),
                    str(detail["actual"]),
                    detail["passed"],
                    detail.get("message", ""),
                ),
            )

        conn.commit()


def get_all_runs():
    """Fetch all test runs from the database, newest first."""
    with get_connection() as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, worksheet_name, timestamp, passed, failed, total
            FROM test_runs
            ORDER BY id DESC
        """)
        return cursor.fetchall()


def get_run_details(run_id: int):
    """Fetch the individual test results for a specific run."""
    with get_connection() as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT test_name, function, expected, actual, passed, message
            FROM test_details
            WHERE run_id = ?
        """,
            (run_id,),
        )
        return cursor.fetchall()
