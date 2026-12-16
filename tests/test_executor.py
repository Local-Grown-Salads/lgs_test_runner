"""Tests for running test rows and colouring the tests worksheet."""

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sheet_runner import executor, repo_manager
from sheet_runner.repo_manager import PreparedRepo, UnresolvedFunction
from sheet_runner.sheets import GREEN, RED, WHITE, ServiceConfig

SDK = ServiceConfig("SDK", "git@github.com:org/sdk.git", "sdk", {"client": "sdk.testing:create"})

REPO = PreparedRepo(ModuleType("sdk"), Path("venv"), Path("repo"))

# Columns: A test_name, B fixture, C function, D input, E expected, F status


class FakeWorksheet:
    title = "Tests"

    def __init__(self, records: list[dict[str, Any]]):
        self.records = records
        self.cells: dict[tuple[int, int], str] = {}
        self.formats: list[tuple[str, dict[str, Any]]] = []

    def get_all_records(self) -> list[dict[str, Any]]:
        return self.records

    def update_cell(self, row: int, col: int, value: str) -> None:
        self.cells[(row, col)] = value

    def batch_format(self, formats: list[dict[str, Any]]) -> None:
        self.formats += [(f["range"], f["format"]["backgroundColor"]) for f in formats]


@pytest.fixture(autouse=True)
def stub_setup_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub out clone/install/import."""
    monkeypatch.setattr(executor.repo_manager, "setup_repo", lambda _service: REPO)
    monkeypatch.setattr(executor, "read_backgrounds", lambda *_: {})


def row() -> dict[str, Any]:
    return {
        "test_name": "t",
        "fixture": "",
        "function": "f",
        "input": "1",
        "expected": "1",
        "status": "",
    }


def test_rows_run_against_the_config_service(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ServiceConfig] = []

    def fake_run_test(service: ServiceConfig, *_: str) -> tuple[bool, str, Any]:
        seen.append(service)
        return True, "PASS", 1

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    ws = FakeWorksheet([row(), row()])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert seen == [SDK, SDK]
    assert result["passed"] == 2
    assert ws.cells == {(2, 6): "PASS", (3, 6): "PASS"}


def test_passing_row_colours_only_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor, "run_test", lambda *_: (True, "PASS", 1))
    ws = FakeWorksheet([row()])

    executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert ws.formats == [("F2", GREEN)]


def test_wrong_answer_colours_only_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor, "run_test", lambda *_: (False, "expected 1, got 2", 2))
    ws = FakeWorksheet([row()])

    executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert ws.cells == {(2, 6): "FAIL"}
    assert ws.formats == [("F2", RED)]


def test_unresolved_function_colours_function_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get_function(*_: Any) -> Any:
        raise UnresolvedFunction("'Client' has no attribute 'get_prodcut_by'")

    monkeypatch.setattr(executor.repo_manager, "get_function", fake_get_function)
    ws = FakeWorksheet([row()])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert result["details"][0]["message"].startswith("ERROR: function not found:")
    assert ws.formats == [("F2", RED), ("C2", RED)]


def test_input_not_matching_parameters_colours_input_cell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The sheet passes two values to a one-argument function, e.g. "TEST-001", 2.
    called: list[Any] = []

    def get_product_by(product_id: str) -> str:
        called.append(product_id)
        return product_id

    monkeypatch.setattr(
        executor.repo_manager,
        "get_function",
        lambda *_: repo_manager.TestContext(func=get_product_by),
    )
    ws = FakeWorksheet([{**row(), "input": '"TEST-001", 2'}])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert called == []
    assert result["details"][0]["message"].startswith("ERROR: invalid input:")
    assert ws.formats == [("F2", RED), ("D2", RED)]


def test_error_inside_function_is_an_ordinary_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    # A TypeError raised by the function itself is not an input problem.
    def broken(_x: int) -> int:
        raise TypeError("bug inside the SDK")

    monkeypatch.setattr(
        executor.repo_manager, "get_function", lambda *_: repo_manager.TestContext(func=broken)
    )
    ws = FakeWorksheet([row()])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert result["details"][0]["message"] == "ERROR: bug inside the SDK"
    assert ws.formats == [("F2", RED)]


def test_error_matching_expected_message_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    # Like the SDK's APIError: str() adds a badge, the raised message doesn't have one.
    class BadgedError(Exception):
        def __str__(self) -> str:
            return f"[ERROR 404] {self.args[0]}"

    def get_product_by(_product_id: str) -> None:
        raise BadgedError("product not found")

    monkeypatch.setattr(
        executor.repo_manager,
        "get_function",
        lambda *_: repo_manager.TestContext(func=get_product_by),
    )
    ws = FakeWorksheet([{**row(), "expected": "product not found"}])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert result["passed"] == 1
    assert ws.formats == [("F2", GREEN)]


def test_unknown_fixture_colours_fixture_cell() -> None:
    ws = FakeWorksheet([{**row(), "fixture": "clinet"}])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert result["details"][0]["message"].startswith("ERROR: unknown fixture 'clinet'")
    assert ws.formats == [("F2", RED), ("B2", RED)]


SHEETS_RED = {"red": 0.9490196, "green": 0.69803923, "blue": 0.69803923}


def test_cell_left_red_by_earlier_run_turns_white_when_fixed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(executor, "read_backgrounds", lambda *_: {(2, 3): SHEETS_RED})
    monkeypatch.setattr(executor, "run_test", lambda *_: (True, "PASS", 1))
    ws = FakeWorksheet([row()])

    executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert ws.formats == [("F2", GREEN), ("C2", WHITE)]


def test_empty_rows_are_not_run_and_their_old_result_is_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran: list[int] = []

    def fake_run_test(*_: Any) -> tuple[bool, str, Any]:
        ran.append(1)
        return True, "PASS", 1

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    monkeypatch.setattr(
        executor, "read_backgrounds", lambda *_: {(3, 3): SHEETS_RED, (3, 6): SHEETS_RED}
    )
    empty = {column: "" for column in row()}
    ws = FakeWorksheet([row(), {**empty, "status": "FAIL"}, empty, row()])

    result = executor.process_worksheet(ws, SDK)  # type: ignore[arg-type]

    assert len(ran) == 2
    assert result["total"] == 2
    assert ws.cells == {(2, 6): "PASS", (3, 6): "", (5, 6): "PASS"}
    assert ws.formats == [("F2", GREEN), ("F3", WHITE), ("C3", WHITE), ("F5", GREEN)]


def test_is_colour_matches_sheets_rounded_colours() -> None:
    assert executor._is_colour(SHEETS_RED, RED)
    assert not executor._is_colour(SHEETS_RED, GREEN)
    assert not executor._is_colour({}, RED)
