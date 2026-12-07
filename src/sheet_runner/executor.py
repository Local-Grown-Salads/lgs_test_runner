"""Test execution logic."""

import datetime
from pathlib import Path
from typing import Any

import gspread
from jinja2 import Environment, FileSystemLoader

from sheet_runner.repo_manager import RepoManager, UnresolvedFunction
from sheet_runner.sheets import GREEN, RED, ServiceConfig, normalize_value, parse_input

# Global repo manager instance
repo_manager = RepoManager()


def run_test(
    service: ServiceConfig, func_name: str, input_str: str, expected_str: str
) -> tuple[bool, str, Any]:
    """Run a single test. Returns (passed, message, actual_result).

    Raises UnresolvedFunction when func_name doesn't resolve, so the caller can mark
    that row differently from a failing test.
    """
    ctx = None
    try:
        ctx = repo_manager.get_function(service, func_name)
        args = parse_input(input_str)
        result = ctx.func(*args)
        expected = normalize_value(expected_str)
        result_normalized = normalize_value(str(result))

        if result_normalized == expected:
            return True, "PASS", result
        else:
            return False, f"expected {expected}, got {result}", result
    except UnresolvedFunction:
        raise
    except Exception as e:
        return False, f"ERROR: {e}", None
    finally:
        if ctx:
            ctx.teardown()


def process_worksheet(
    worksheet: gspread.Worksheet, services: dict[str, ServiceConfig]
) -> dict[str, Any]:
    """Process all tests in a worksheet. Each row names its service in the `service` column.

    Returns result dict.
    """
    records = worksheet.get_all_records()

    if not records:
        return {
            "passed": 0,
            "failed": 0,
            "total": 0,
            "worksheet_name": worksheet.title,
            "details": [],
        }

    headers = list(records[0].keys())
    status_col = headers.index("status") + 1

    passed = 0
    failed = 0
    details = []

    for i, record in enumerate(records):
        row = i + 2
        test_name = record["test_name"]
        service_name = str(record["service"]).strip()
        function = str(record["function"])
        input_val = str(record["input"])
        expected = str(record["expected"])

        unresolved = False
        service = services.get(service_name)
        if service is None:
            success, message, actual = False, f"ERROR: unknown service '{service_name}'", None
        else:
            try:
                success, message, actual = run_test(service, function, input_val, expected)
            except UnresolvedFunction as e:
                success, message, actual = False, f"ERROR: function not found: {e}", None
                unresolved = True

        # Update sheet: a failing test colours its status cell; a function that
        # doesn't resolve colours the whole row.
        worksheet.update_cell(row, status_col, "PASS" if success else "FAIL")
        if unresolved:
            cells = (
                f"{gspread.utils.rowcol_to_a1(row, 1)}:"
                f"{gspread.utils.rowcol_to_a1(row, len(headers))}"
            )
        else:
            cells = gspread.utils.rowcol_to_a1(row, status_col)
        worksheet.format(cells, {"backgroundColor": GREEN if success else RED})

        if success:
            passed += 1
        else:
            failed += 1

        details.append(
            {
                "test_name": test_name,
                "service": service_name,
                "function": function,
                "input": input_val,
                "expected": expected,
                "actual": actual,
                "passed": success,
                "message": message,
            }
        )

    return {
        "passed": passed,
        "failed": failed,
        "total": len(records),
        "worksheet_name": worksheet.title,
        "details": details,
    }


def generate_html_report(results: dict) -> str:
    """Generates an HTML report string from the results dictionary."""
    template_dir = Path(__file__).parent / "templates"
    env = Environment(loader=FileSystemLoader(template_dir))
    template = env.get_template("report.html")

    # Return the rendered HTML string
    return template.render(
        results=results, date=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )


def generate_dashboard_html() -> str:
    """Generates the dashboard HTML string."""
    template_dir = Path(__file__).parent / "templates"
    env = Environment(loader=FileSystemLoader(template_dir))
    template = env.get_template("index.html")

    # For now, pass an empty list until we set up a database
    reports = []
    return template.render(reports=reports)
