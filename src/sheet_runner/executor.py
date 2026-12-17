"""Test execution logic."""

import datetime
import inspect
import logging
import sys
from pathlib import Path
from typing import Any
import time


import gspread
from gspread.worksheet import CellFormat
from jinja2 import Environment, FileSystemLoader

from sheet_runner.repo_manager import PreparedRepo, RepoManager, UnresolvedFunction
from sheet_runner.sheets import GREEN, RED, WHITE, ServiceConfig, normalize_value, parse_input

logger = logging.getLogger(__name__)

# Global repo manager instance
repo_manager = RepoManager()


class BadCell(Exception):
    """A test row's cell is invalid; `column` names the tests-worksheet column to colour."""

    def __init__(self, column: str, message: str) -> None:
        super().__init__(message)
        self.column = column


def _check_arguments(func: Any, args: list[Any]) -> None:
    """Raise BadCell("input") if args don't fit func's parameters."""
    try:
        signature = inspect.signature(func)
    except ValueError:
        return  # no introspectable signature (some builtins); let the call decide
    try:
        signature.bind(*args)
    except TypeError as e:
        raise BadCell("input", f"invalid input: {e}") from e


def run_test(
    service: ServiceConfig,
    repo: PreparedRepo,
    fixture_name: str | None,
    func_name: str,
    input_str: str,
    expected_str: str,
) -> tuple[bool, str, Any]:
    """Run a single test. Returns (passed, message, actual_result).

    fixture_name picks one of the service's fixtures to call func_name on; None calls
    func_name on the module. Raises BadCell when the fixture name is unknown, the function
    name doesn't resolve or the input doesn't fit the function's parameters, so the caller
    can colour that cell.
    """
    if fixture_name is not None and fixture_name not in service.fixtures:
        raise BadCell(
            "fixture",
            f"unknown fixture '{fixture_name}', expected one of {list(service.fixtures)}",
        )
    ctx = None
    try:
        try:
            ctx = repo_manager.get_function(service, repo, func_name, fixture_name)
        except UnresolvedFunction as e:
            raise BadCell("function", f"function not found: {e}") from e
        args = parse_input(input_str)
        _check_arguments(ctx.func, args)
        result = ctx.func(*args)
        expected = normalize_value(expected_str)
        result_normalized = normalize_value(str(result))

        if result_normalized == expected:
            return True, "PASS", result
        else:
            return False, f"expected {expected}, got {result}", result
    except BadCell:
        raise
    except Exception as e:
        # A row can expect an error: compare the message the exception was raised with
        # (args[0]), not str(e), which some SDK errors prefix with a badge like "[ERROR 404]".
        error_message = str(e.args[0]) if len(e.args) == 1 else str(e)
        # An empty expected never matches an error, so an unfilled row can't pass on a crash.
        if expected_str.strip() and normalize_value(error_message) == normalize_value(expected_str):
            return True, "PASS", error_message
        return False, f"ERROR: {e}", None
    finally:
        if ctx:
            ctx.teardown()


def _background(cells: str, colour: dict[str, float]) -> CellFormat:
    """A batch_format entry setting the background colour of `cells` (A1 notation)."""
    return {"range": cells, "format": {"backgroundColor": colour}}


HIGHLIGHT_COLUMNS = ("fixture", "function", "input")


def _is_colour(actual: dict[str, float], expected: dict[str, float]) -> bool:
    """True if `actual` is `expected`, allowing for Sheets storing each channel in 8 bits.

    Sheets omits channels that are 0, so a missing channel counts as 0.
    """
    return all(abs(actual.get(channel, 0.0) - value) < 0.01 for channel, value in expected.items())


def read_backgrounds(
    worksheet: gspread.Worksheet, last_row: int, last_col: int
) -> dict[tuple[int, int], dict[str, float]]:
    """Background colour of each cell from A1 to (last_row, last_col), keyed by (row, col).

    Cells with no colour set map to {} or are missing.
    """
    cells = gspread.utils.absolute_range_name(
        worksheet.title, f"A1:{gspread.utils.rowcol_to_a1(last_row, last_col)}"
    )
    sheet = worksheet.spreadsheet.fetch_sheet_metadata(
        params={
            "includeGridData": "true",
            "ranges": cells,
            "fields": "sheets(data(rowData(values(userEnteredFormat(backgroundColor)))))",
        }
    )
    backgrounds: dict[tuple[int, int], dict[str, float]] = {}
    for row, row_data in enumerate(sheet["sheets"][0]["data"][0].get("rowData", []), start=1):
        for col, cell in enumerate(row_data.get("values", []), start=1):
            backgrounds[(row, col)] = cell.get("userEnteredFormat", {}).get("backgroundColor", {})
    return backgrounds


def _highlight_formats(
    headers: list[str],
    backgrounds: dict[tuple[int, int], dict[str, float]],
    row: int,
    bad_column: str | None,
) -> list[CellFormat]:
    """Red for the row's bad cell; white for any other highlight cell an earlier run left red."""
    formats = []
    for column in HIGHLIGHT_COLUMNS:
        col = headers.index(column) + 1
        cell = gspread.utils.rowcol_to_a1(row, col)
        if column == bad_column:
            formats.append(_background(cell, RED))
        elif _is_colour(backgrounds.get((row, col), {}), RED):
            formats.append(_background(cell, WHITE))
    return formats


def process_worksheet(worksheet: gspread.Worksheet, service: ServiceConfig) -> dict[str, Any]:
    """Process all tests in a worksheet against the spreadsheet's service.

    Returns result dict.
    """
    # setup_repo puts the service's repo and venv on sys.path for the run; undo that after.
    original_path = sys.path.copy()
    try:
        return _process_rows(worksheet, service)
    finally:
        sys.path[:] = original_path


def _process_rows(worksheet: gspread.Worksheet, service: ServiceConfig) -> dict[str, Any]:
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

    # Set up the service once per run (clone/pull, install, import).
    # A setup failure is not a test failure, so it propagates and stops the run.
    repo = repo_manager.setup_repo(service)

    passed = 0
    failed = 0
    details = []

    backgrounds = read_backgrounds(worksheet, len(records) + 1, len(headers))

    for i, record in enumerate(records):
        row = i + 2
        status_cell = gspread.utils.rowcol_to_a1(row, status_col)

        if not any(str(value).strip() for column, value in record.items() if column != "status"):
            if str(record["status"]).strip():
                worksheet.update_cell(row, status_col, "")
            formats = _highlight_formats(headers, backgrounds, row, None)
            status_colour = backgrounds.get((row, status_col), {})
            if _is_colour(status_colour, GREEN) or _is_colour(status_colour, RED):
                formats.insert(0, _background(status_cell, WHITE))
            if formats:
                worksheet.batch_format(formats)
            continue

        test_name = record["test_name"]
        fixture = str(record["fixture"]).strip() or None
        function = str(record["function"])
        input_val = str(record["input"])
        expected = str(record["expected"])

        bad_column: str | None = None
        start = time.perf_counter()
        try:
            success, message, actual = run_test(
                service, repo, fixture, function, input_val, expected
            )
        except BadCell as e:
            success, message, actual = False, f"ERROR: {e}", None
            bad_column = e.column
        duration_ms = (time.perf_counter() - start) * 1000

        worksheet.batch_format(
            [
                _background(status_cell, GREEN if success else RED),
                *_highlight_formats(headers, backgrounds, row, bad_column),
            ]
        )

        logger.info("Row %d %s: %s", row, test_name, message)
        if success:
            passed += 1
        else:
            failed += 1

        details.append(
            {
                "test_name": test_name,
                "service": service.name,
                "fixture": fixture,
                "function": function,
                "input": input_val,
                "expected": expected,
                "actual": str(actual),
                "passed": success,
                "message": message,
                "duration_ms": duration_ms,
            }
        )

    return {
        "passed": passed,
        "failed": failed,
        "total": passed + failed,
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
