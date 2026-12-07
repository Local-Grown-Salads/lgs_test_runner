"""Tests for running test rows and colouring the tests worksheet."""

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sheet_runner import executor, repo_manager
from sheet_runner.repo_manager import PreparedRepo, UnresolvedFunction
from sheet_runner.sheets import GREEN, RED, WHITE, ServiceConfig

SDK = ServiceConfig("SDK", "git@github.com:org/sdk.git", "sdk", None)

REPO = PreparedRepo(ModuleType("sdk"), Path("venv"), Path("repo"))

# Columns: A test_name, B service, C function, D input, E expected, F status
ROW_2 = "A2:F2"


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
def setup_calls(monkeypatch: pytest.MonkeyPatch) -> list[ServiceConfig]:
    """Stub out clone/install/import; record which services were set up."""
    calls: list[ServiceConfig] = []

    def fake_setup_repo(service: ServiceConfig) -> PreparedRepo:
        calls.append(service)
        return REPO

    monkeypatch.setattr(executor.repo_manager, "setup_repo", fake_setup_repo)
    return calls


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


def test_repo_set_up_once_per_run_not_per_row(
    monkeypatch: pytest.MonkeyPatch, setup_calls: list[ServiceConfig]
) -> None:
    passed_repos: list[PreparedRepo] = []

    def fake_run_test(
        _service: ServiceConfig, repo: PreparedRepo, *_: str
    ) -> tuple[bool, str, Any]:
        passed_repos.append(repo)
        return True, "PASS", 1

    monkeypatch.setattr(executor, "run_test", fake_run_test)
    ws = FakeWorksheet([row("SDK"), row("SDK"), row("SDK"), row("Missing")])

    executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert setup_calls == [SDK]
    assert passed_repos == [REPO, REPO, REPO]


def test_setup_failure_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_setup(_service: ServiceConfig) -> PreparedRepo:
        raise RuntimeError("git clone failed")

    monkeypatch.setattr(executor.repo_manager, "setup_repo", failing_setup)
    ws = FakeWorksheet([row("SDK")])

    with pytest.raises(RuntimeError, match="git clone failed"):
        executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]
    assert ws.cells == {}


def test_passing_row_clears_old_colours(monkeypatch: pytest.MonkeyPatch) -> None:
    # A rerun after fixing a bad cell: the row is reset, then the status goes green.
    monkeypatch.setattr(executor, "run_test", lambda *_: (True, "PASS", 1))
    ws = FakeWorksheet([row("SDK")])

    executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert ws.formats == [(ROW_2, WHITE), ("F2", GREEN)]


def test_wrong_answer_colours_only_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(executor, "run_test", lambda *_: (False, "expected 1, got 2", 2))
    ws = FakeWorksheet([row("SDK")])

    executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert ws.cells == {(2, 6): "FAIL"}
    assert ws.formats == [(ROW_2, WHITE), ("F2", RED)]


def test_unknown_service_colours_service_cell() -> None:
    ws = FakeWorksheet([row("Missing")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert result["failed"] == 1
    assert result["details"][0]["message"] == "ERROR: unknown service 'Missing'"
    assert ws.formats == [(ROW_2, WHITE), ("F2", RED), ("B2", RED)]


def test_unresolved_function_colours_function_cell(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get_function(*_: Any) -> Any:
        raise UnresolvedFunction("'Client' has no attribute 'get_prodcut_by'")

    monkeypatch.setattr(executor.repo_manager, "get_function", fake_get_function)
    ws = FakeWorksheet([row("SDK")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert result["details"][0]["message"].startswith("ERROR: function not found:")
    assert ws.formats == [(ROW_2, WHITE), ("F2", RED), ("C2", RED)]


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
    ws = FakeWorksheet([{**row("SDK"), "input": '"TEST-001", 2'}])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert called == []
    assert result["details"][0]["message"].startswith("ERROR: invalid input:")
    assert ws.formats == [(ROW_2, WHITE), ("F2", RED), ("D2", RED)]


def test_error_inside_function_is_an_ordinary_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    # A TypeError raised by the function itself is not an input problem.
    def broken(_x: int) -> int:
        raise TypeError("bug inside the SDK")

    monkeypatch.setattr(
        executor.repo_manager, "get_function", lambda *_: repo_manager.TestContext(func=broken)
    )
    ws = FakeWorksheet([row("SDK")])

    result = executor.process_worksheet(ws, {"SDK": SDK})  # type: ignore[arg-type]

    assert result["details"][0]["message"] == "ERROR: bug inside the SDK"
    assert ws.formats == [(ROW_2, WHITE), ("F2", RED)]
