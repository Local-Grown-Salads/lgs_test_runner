# Sheet Test Runner

Run tests defined in a Google Sheet and update results directly in the
spreadsheet. Green cells for pass, red for fail.

[Spreadsheet Link](https://docs.google.com/spreadsheets/d/1kZuKg0KHtIkCM1o7iJk0AMCoPPv2sKD-N5NHA21_LNE/edit?usp=sharing)

## How to use

Enter tests on the first worksheet and then hit the button that says "Test Runner".

## Workflow

```
┌─────────────────────┐
│   Google Sheet      │
│  (test definitions) │
└──────────┬──────────┘
           │
           │ pull test cases
           ▼
┌─────────────────────┐
│     runner.py       │
│  - parses input     │
│  - calls services   │
│  - compares output  │
└──────────┬──────────┘
           │
           │ update status column
           ▼
┌─────────────────────┐
│   Google Sheet      │
│  (PASS/FAIL + color)│
└─────────────────────┘
```

## Spreadsheet Format

The spreadsheet has two worksheets, identified by position (names don't matter):

1. **Tests** (first worksheet): one row per test.
2. **Config** (second worksheet): the one service every test runs against, and where its code lives.

### Tests worksheet

| test_name   | fixture | function                | input                     | expected                | status |
| ----------- | ------- | ----------------------- | ------------------------- | ----------------------- | ------ |
| get_product | client  | assembly.get_product_by | "TEST-001"                |                         |        |
| with_port   |         | client._with_port       | "http://127.0.0.1", 3000  | http://127.0.0.1:3000   |        |

- **test_name**: descriptive name for the test case
- **fixture**: name of a fixture from the config worksheet to call the function
  on, or empty to call it on the service's module (no fixture is created)
- **function**: function to call on the module or fixture (dotted paths like
  `assembly.get_product_by` work)
- **input**: comma-separated arguments (see format below)
- **expected**: expected return value, or the expected error message if the
  function should raise
- **status**: leave blank — updated automatically with PASS/FAIL

### Config worksheet

Labels in column A, values in column B, no header row:

|                |                                                      |
| -------------- | ---------------------------------------------------- |
| service        | Agronomist SDK                                       |
| repo           | git@github.com:Local-Grown-Salads/agronomist-sdk.git |
| parent_module  | lgs_agronomist_sdk                                   |
| fixture.client | lgs_agronomist_sdk.testing:create                    |

- **service**: name of the service, shown in the report
- **repo**: git URL to clone
- **parent_module**: Python module to import from the repo
- **`fixture.<name>`**: optional, any number of rows. A `package.module:function`
  in the service's repo that returns a fresh object for each test that names
  it in its `fixture` column. The test calls a method on it, and its `close()`
  is called after the test if it has one

The config is re-read on every run, so edits take effect immediately.

To test a local checkout without editing the shared sheet, set `LOCAL_REPOS` in
your `.env` (see `.env.example`). The sheet's `repo` is then cloned from that
local path instead.

**Examples:**

```
1, 2                    → [1, 2]           (integers)
"hello", " world"       → ["hello", " world"] (strings)
3.14, 2                 → [3.14, 2]        (float + int)
"prefix", 100, "suffix" → ["prefix", 100, "suffix"]
```

## Quick Start

```bash
# Install dependencies
uv sync

# Create .env with your spreadsheet ID
cp .env.example .env

# Run tests
uv run python runner.py
```

First run opens browser for Google auth. Token is saved for future runs.

## Running the Server

For Sheets integration via webhook:

```bash
uv run python server.py
```

Then add `apps_script.js` to your sheet (Extensions → Apps Script) to get a "Run
Tests" button.

### Endpoints

- `POST /run` — Run all tests on the tests worksheet
- `GET /health` — Health check

## Contributing

Contributions are welcome via pull requests. See
[CONTRIBUTING.md](CONTRIBUTING.md) for local development setup.

Deployment is handled automatically by GitHub Actions when PRs are merged.
