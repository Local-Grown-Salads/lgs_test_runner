"""SQLite database handling for test execution history."""

import sqlite3
from pathlib import Path

DB_PATH = Path("test_history_v2.db")


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS test_runs (
            run_id INTEGER PRIMARY KEY,
            total_tests INTEGER NOT NULL,
            passed INTEGER NOT NULL,
            failed INTEGER NOT NULL,
            datetime TEXT NOT NULL,
            commit_id TEXT NOT NULL
        );
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS test_results (
            result_id INTEGER PRIMARY KEY,
            test_name TEXT NOT NULL,
            inputs TEXT NOT NULL,
            result TEXT NOT NULL,
            expected TEXT NOT NULL,
            actual TEXT,
            run_id INTEGER NOT NULL,
            duration_ms REAL NOT NULL,
            FOREIGN KEY(run_id) REFERENCES test_runs(run_id)
        );
    """)

    conn.commit()
    conn.close()


def save_run(test_run, timestamp, commit_id):
    conn = get_connection()

    try:
        total_tests = test_run["total"]
        passed = test_run["passed"]
        failed = test_run["failed"]

        cursor = conn.execute(
            """
            INSERT INTO test_runs
            (total_tests, passed, failed, datetime, commit_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (total_tests, passed, failed, timestamp, commit_id)
        )

        run_id = cursor.lastrowid

        for detail in test_run["details"]:
            test_name = detail["test_name"]
            inputs = detail["input"]
            expected = detail["expected"]
            actual = detail["actual"]

            if actual is not None:
                actual = str(actual)

            if detail["passed"]:
                result = "PASS"
            else:
                result = "FAIL"

            duration_ms = detail["duration_ms"]

            conn.execute(
                """
                INSERT INTO test_results
                (test_name, inputs, result, expected, actual,
                 run_id, duration_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (test_name, inputs, result, expected,
                 actual, run_id, duration_ms)
            )

        conn.commit()
        return run_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()