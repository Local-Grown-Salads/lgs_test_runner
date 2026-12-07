"""Tests for fixture lifetime in RepoManager.get_function."""

from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from sheet_runner.repo_manager import RepoManager, UnresolvedFunction
from sheet_runner.sheets import ServiceConfig

SDK = ServiceConfig("SDK", "git@github.com:org/sdk.git", "sdk", "sdk.testing:create")


class FakeClient:
    """Stands in for an SDK client whose close() stops a subprocess."""

    def __init__(self) -> None:
        self.closed = 0
        self.assembly = SimpleNamespace(get_product_by=lambda product_id: product_id)

    def close(self) -> None:
        self.closed += 1


def manager_with(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fixture: Any
) -> RepoManager:
    """A RepoManager that skips clone/install and returns `fixture` from the factory."""
    manager = RepoManager(cache_dir=str(tmp_path))

    def fake_setup_repo(_service: ServiceConfig) -> tuple[ModuleType, Path, Path]:
        return ModuleType("sdk"), tmp_path, tmp_path

    def fake_create_fixture(*_: Any) -> Any:
        return fixture

    monkeypatch.setattr(manager, "setup_repo", fake_setup_repo)
    monkeypatch.setattr(manager, "_create_fixture", fake_create_fixture)
    return manager


def test_fixture_closed_when_function_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A typo in the sheet's function column, e.g. "assembly.get_prodcut_by".
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    with pytest.raises(UnresolvedFunction, match="get_prodcut_by"):
        manager.get_function(SDK, "assembly.get_prodcut_by")

    assert client.closed == 1


def test_fixture_closed_when_attribute_not_callable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    with pytest.raises(UnresolvedFunction, match="not callable"):
        manager.get_function(SDK, "assembly")

    assert client.closed == 1


def test_fixture_left_open_for_caller_on_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    ctx = manager.get_function(SDK, "assembly.get_product_by")
    assert ctx.func("TEST-001") == "TEST-001"
    assert client.closed == 0

    ctx.teardown()
    assert client.closed == 1
