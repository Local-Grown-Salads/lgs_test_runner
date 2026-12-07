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
    ROW = {
        "service": "Agronomist SDK",
        "repo": "git@github.com:org/agronomist-sdk.git",
        "parent_module": "lgs_agronomist_sdk",
        "fixtures": "lgs_agronomist_sdk.testing:create",
    }

    def test_single_row(self):
        assert parse_service_config([self.ROW]) == {
            "Agronomist SDK": ServiceConfig(
                name="Agronomist SDK",
                repo="git@github.com:org/agronomist-sdk.git",
                parent_module="lgs_agronomist_sdk",
                fixtures="lgs_agronomist_sdk.testing:create",
            )
        }

    def test_empty_fixtures_is_none(self):
        configs = parse_service_config([{**self.ROW, "fixtures": ""}])
        assert configs["Agronomist SDK"].fixtures is None

    def test_blank_rows_skipped(self):
        blank = {"service": "", "repo": "", "parent_module": "", "fixtures": ""}
        assert list(parse_service_config([blank, self.ROW, blank])) == ["Agronomist SDK"]

    def test_missing_column(self):
        row = {k: v for k, v in self.ROW.items() if k != "parent_module"}
        with pytest.raises(ValueError, match="missing columns"):
            parse_service_config([row])

    def test_missing_required_value(self):
        with pytest.raises(ValueError, match="row 2"):
            parse_service_config([{**self.ROW, "repo": ""}])

    def test_fixtures_must_be_import_path(self):
        with pytest.raises(ValueError, match="package.module:function"):
            parse_service_config([{**self.ROW, "fixtures": "Agronomist SDK/fixtures.py"}])

    def test_duplicate_service(self):
        with pytest.raises(ValueError, match="duplicate service"):
            parse_service_config([self.ROW, self.ROW])
