"""Tests for fixture lifetime in RepoManager.get_function."""

import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from sheet_runner.repo_manager import PreparedRepo, RepoManager, UnresolvedFunction
from sheet_runner.sheets import ServiceConfig

SDK = ServiceConfig("SDK", "git@github.com:org/sdk.git", "sdk", "sdk.testing:create")


class FakeClient:
    """Stands in for an SDK client whose close() stops a subprocess."""

    def __init__(self) -> None:
        self.closed = 0
        self.assembly = SimpleNamespace(get_product_by=lambda product_id: product_id)

    def close(self) -> None:
        self.closed += 1


def manager_with(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fixture: Any) -> RepoManager:
    """A RepoManager whose fixture factory returns `fixture`."""
    manager = RepoManager(cache_dir=str(tmp_path))

    def fake_create_fixture(*_: Any) -> Any:
        return fixture

    monkeypatch.setattr(manager, "_create_fixture", fake_create_fixture)
    return manager


def prepared(tmp_path: Path) -> PreparedRepo:
    return PreparedRepo(ModuleType("sdk"), tmp_path, tmp_path)


def test_fixture_closed_when_function_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A typo in the sheet's function column, e.g. "assembly.get_prodcut_by".
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    with pytest.raises(UnresolvedFunction, match="get_prodcut_by"):
        manager.get_function(SDK, prepared(tmp_path), "assembly.get_prodcut_by")

    assert client.closed == 1


def test_fixture_closed_when_attribute_not_callable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    with pytest.raises(UnresolvedFunction, match="not callable"):
        manager.get_function(SDK, prepared(tmp_path), "assembly")

    assert client.closed == 1


def test_fixture_left_open_for_caller_on_success(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = FakeClient()
    manager = manager_with(monkeypatch, tmp_path, client)

    ctx = manager.get_function(SDK, prepared(tmp_path), "assembly.get_product_by")
    assert ctx.func("TEST-001") == "TEST-001"
    assert client.closed == 0

    ctx.teardown()
    assert client.closed == 1


def test_fixture_can_import_venv_dependency_lazily(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Mirrors httpx importing httpcore inside a function rather than at module import:
    # the venv must still be on sys.path when the fixture factory runs.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    repo_path = tmp_path / "repo"
    venv_path = tmp_path / "venv"
    site_packages = venv_path / "lib" / "python3" / "site-packages"
    (repo_path / "lazyfix_pkg").mkdir(parents=True)
    site_packages.mkdir(parents=True)
    (repo_path / "lazyfix_pkg" / "__init__.py").write_text(
        "def create():\n    import lazyfix_dep\n    return lazyfix_dep.Client()\n"
    )
    (site_packages / "lazyfix_dep.py").write_text("class Client:\n    pass\n")
    service = ServiceConfig(
        "Lazy", "git@github.com:org/lazy.git", "lazyfix_pkg", "lazyfix_pkg:create"
    )

    fixture = RepoManager(cache_dir=str(tmp_path))._create_fixture(service, venv_path, repo_path)

    assert type(fixture).__name__ == "Client"
