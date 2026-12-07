"""Tests for the database functionality."""

import pytest

from sheet_runner import database


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    """Automatically use a temporary database for every test."""
    # Override the DB_PATH to use a temporary file
    database.DB_PATH = tmp_path / "test_history.db"
    database.init_db()
    yield
    # tmp_path is automatically cleaned up by pytest after the test


def test_save_and_retrieve_run():
    """Test that a run and its details can be saved and retrieved."""
    fake_results = {
        "worksheet_name": "Test_Sheet",
        "passed": 1,
        "failed": 1,
        "total": 2,
        "details": [
            {
                "test_name": "test_1",
                "function": "func",
                "expected": "1",
                "actual": "1",
                "passed": True,
                "message": "PASS",
            },
            {
                "test_name": "test_2",
                "function": "func",
                "expected": "2",
                "actual": "3",
                "passed": False,
                "message": "expected 2, got 3",
            },
        ],
    }

    # 1. Save the run
    database.save_run(fake_results)

    # 2. Retrieve the high-level summary
    runs = database.get_all_runs()
    assert len(runs) == 1
    assert runs[0]["worksheet_name"] == "Test_Sheet"
    assert runs[0]["passed"] == 1
    assert runs[0]["failed"] == 1

    # 3. Retrieve the detailed test results
    run_id = runs[0]["id"]
    details = database.get_run_details(run_id)

    assert len(details) == 2
    assert details[0]["test_name"] == "test_1"
    assert details[0]["passed"] == 1
    assert details[1]["test_name"] == "test_2"
    assert details[1]["passed"] == 0
    assert details[1]["message"] == "expected 2, got 3"
