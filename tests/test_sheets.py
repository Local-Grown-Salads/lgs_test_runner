"""Tests for sheets utility functions."""

import pytest

from sheet_runner.sheets import (
    ServiceConfig,
    extract_spreadsheet_id,
    normalize_value,
    parse_input,
    parse_service_config,
)


class TestParseInput:
    def test_numbers(self):
        assert parse_input("1, 2") == [1, 2]
        assert parse_input("3.14, 2") == [3.14, 2]

    def test_strings(self):
        assert parse_input('"hello", "world"') == ["hello", "world"]
        assert parse_input("'a', 'b'") == ["a", "b"]

    def test_empty(self):
        assert parse_input("") == []
        assert parse_input("   ") == []

    def test_mixed(self):
        assert parse_input('1, "two", 3.0') == [1, "two", 3.0]


class TestNormalizeValue:
    def test_int_string(self):
        assert normalize_value("42") == 42

    def test_float_string(self):
        assert normalize_value("3.14") == 3.14

    def test_plain_string(self):
        assert normalize_value("hello") == "hello"

    def test_passthrough(self):
        assert normalize_value(42) == 42


class TestExtractSpreadsheetId:
    def test_url(self):
        url = "https://docs.google.com/spreadsheets/d/1kZuKg0KHtIkCM1o7iJk0AMCoPPv2sKD-N5NHA21_LNE/edit"
        assert extract_spreadsheet_id(url) == "1kZuKg0KHtIkCM1o7iJk0AMCoPPv2sKD-N5NHA21_LNE"

    def test_raw_id(self):
        assert extract_spreadsheet_id("abc123") == "abc123"


class TestParseServiceConfig:
    ROWS = [
        ["service", "Agronomist SDK"],
        ["repo", "git@github.com:org/agronomist-sdk.git"],
        ["parent_module", "lgs_agronomist_sdk"],
        ["fixture.client", "lgs_agronomist_sdk.testing:create"],
    ]

    def with_value(self, label: str, value: str) -> list[list[str]]:
        return [[k, value if k == label else v] for k, v in self.ROWS]

    def test_valid(self):
        assert parse_service_config(self.ROWS) == ServiceConfig(
            name="Agronomist SDK",
            repo="git@github.com:org/agronomist-sdk.git",
            parent_module="lgs_agronomist_sdk",
            fixtures={"client": "lgs_agronomist_sdk.testing:create"},
        )

    def test_no_fixture_rows_is_empty(self):
        rows = [r for r in self.ROWS if not r[0].startswith("fixture.")]
        assert parse_service_config(rows).fixtures == {}

    def test_several_fixtures(self):
        rows = [*self.ROWS, ["fixture.async_client", "lgs_agronomist_sdk.testing:create_async"]]
        assert parse_service_config(rows).fixtures == {
            "client": "lgs_agronomist_sdk.testing:create",
            "async_client": "lgs_agronomist_sdk.testing:create_async",
        }

    def test_blank_rows_and_padding_skipped(self):
        rows = [["", ""], *[[k, v, ""] for k, v in self.ROWS], [""]]
        assert parse_service_config(rows).name == "Agronomist SDK"

    def test_missing_label(self):
        rows = [r for r in self.ROWS if r[0] != "parent_module"]
        with pytest.raises(ValueError, match="missing labels"):
            parse_service_config(rows)

    def test_unknown_label(self):
        with pytest.raises(ValueError, match="unknown label 'repository'"):
            parse_service_config([*self.ROWS, ["repository", "x"]])

    def test_duplicate_label(self):
        with pytest.raises(ValueError, match="duplicate label 'repo'"):
            parse_service_config([*self.ROWS, ["repo", "x"]])

    def test_value_without_label(self):
        with pytest.raises(ValueError, match="row 5: value 'x' has no label"):
            parse_service_config([*self.ROWS, ["", "x"]])

    def test_second_service_column_rejected(self):
        rows = [[*self.ROWS[0], "Other SDK"], *self.ROWS[1:]]
        with pytest.raises(ValueError, match="row 1: only columns A and B"):
            parse_service_config(rows)

    def test_missing_required_value(self):
        with pytest.raises(ValueError, match="'repo'"):
            parse_service_config(self.with_value("repo", ""))

    def test_fixtures_must_be_import_path(self):
        with pytest.raises(ValueError, match="package.module:function"):
            parse_service_config(self.with_value("fixture.client", "Agronomist SDK/fixtures.py"))

    def test_old_fixtures_label_rejected(self):
        with pytest.raises(ValueError, match="unknown label 'fixtures'"):
            parse_service_config([*self.ROWS, ["fixtures", "lgs_agronomist_sdk.testing:create"]])
