"""Tests for per-row service dispatch in process_worksheet."""

from typing import Any

import pytest

from sheet_runner import executor
from sheet_runner.repo_manager import UnresolvedFunction
from sheet_runner.sheets import RED, ServiceConfig

SDK = ServiceConfig("SDK", "git@github.com:org/sdk.git", "sdk", None)


class FakeWorksheet:
    title = "Tests"

    def __init__(self, records: list[dict[str, Any]]):
        self.records = records
        self.cells: dict[tuple[int, int], str] = {}
        self.formats: dict[str, dict[str, Any]] = {}

    def get_all_records(self) -> list[dict[str, Any]]:
        return self.records

    def update_cell(self, row: int, col: int, value: str) -> None:
        self.cells[(row, col)] = value

    def format(self, cells: str, fmt: dict[str, Any]) -> None:
        self.formats[cells] = fmt


def row(service: str) -> dict[str, Any]:
    return {
        "test_name": "t",
        "service": service,
        "function": "f",
        "input": "1",
        "expected": "1",
        "status": "",
    }


def test_rows_dispatch_to_their_service(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[ServiceConfig] = []

    def fake_run_test(service: ServiceConfig, *_: str) -> tuple[bool, str, Any]:
        seen.append(service)
        return True, "PASS", 1

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    ws = FakeWorksheet([row("SDK"), row("SDK")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert seen == [SDK, SDK]
    assert result["passed"] == 2
    assert ws.cells == {(2, 6): "PASS", (3, 6): "PASS"}


def test_unknown_service_fails_row() -> None:
    ws = FakeWorksheet([row("Missing")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert result["failed"] == 1
    assert result["details"][0]["message"] == "ERROR: unknown service 'Missing'"
    assert ws.cells == {(2, 6): "FAIL"}


def test_failing_test_colours_only_status_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_test(*_: Any) -> tuple[bool, str, Any]:
        return False, "expected 1, got 2", 2

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    ws = FakeWorksheet([row("SDK")])

    executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert ws.cells == {(2, 6): "FAIL"}
    assert ws.formats == {"F2": {"backgroundColor": RED}}


def test_unresolved_function_colours_whole_row(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run_test(*_: Any) -> tuple[bool, str, Any]:
        raise UnresolvedFunction("'Client' has no attribute 'get_prodcut_by'")

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    ws = FakeWorksheet([row("SDK")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert ws.cells == {(2, 6): "FAIL"}
    assert ws.formats == {"A2:F2": {"backgroundColor": RED}}
    assert result["details"][0]["message"].startswith("ERROR: function not found:")
