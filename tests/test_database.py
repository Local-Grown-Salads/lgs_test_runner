"""Tests for the database and report generation functionality."""

import pytest

from sheet_runner import database
from sheet_runner.executor import generate_html_report


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path):
    """Automatically use a temporary database for every test."""
    # Override the DB_PATH to use a temporary file
    database.DB_PATH = tmp_path / "test_history.db"
    database.init_db()
    yield
    # tmp_path is automatically cleaned up by pytest after the test


def test_save_and_retrieve_run():
    """Test that a run can be saved and retrieved from the database."""
    # 1. Save a fake run
    database.save_run(
        worksheet_name="Test_Sheet",
        timestamp="2026-11-25 12:00:00",
        passed=5,
        failed=1,
        total=6,
        report_html="<html><body>Fake Report</body></html>",
    )

    # 2. Retrieve it
    runs = database.get_all_runs()

    # 3. Assertions
    assert len(runs) == 1
    assert runs[0]["worksheet_name"] == "Test_Sheet"
    assert runs[0]["passed"] == 5
    assert runs[0]["failed"] == 1


def test_get_specific_report():
    """Test retrieving the HTML report by ID."""
    database.save_run(
        worksheet_name="Test_Sheet_2",
        timestamp="2026-11-25 12:05:00",
        passed=2,
        failed=0,
        total=2,
        report_html="<html><body>Specific Report</body></html>",
    )

    # Get the run ID (it will be 1 because the DB is fresh for each test)
    html = database.get_run_by_id(1)

    assert html == "<html><body>Specific Report</body></html>"
    assert database.get_run_by_id(99) is None


def test_generate_html_report():
    """Test that the Jinja2 template renders correctly without saving files."""
    fake_results = {
        "worksheet_name": "Jinja_Test",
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
                "message": "Expected 2, got 3",
            },
        ],
    }

    html = generate_html_report(fake_results)

    # Check that the HTML contains the expected values
    assert "Jinja_Test" in html
    assert "test_1" in html
    assert "PASS" in html
    assert "Expected 2, got 3" in html
