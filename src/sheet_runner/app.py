"""
FastAPI application for running tests from Google Sheets.

Run with: uv run uvicorn sheet_runner:app --reload --port 8000
"""

import asyncio
import datetime
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import gspread
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from sheet_runner import database
from sheet_runner.executor import process_worksheet
from sheet_runner.sheets import extract_spreadsheet_id, get_sheets_client

load_dotenv()

app = FastAPI(title="Sheet Test Runner")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Jinja2 templates
templates = Jinja2Templates(directory="src/sheet_runner/templates")

# Initialize the database on startup
database.init_db()


class RunRequest(BaseModel):
    spreadsheet_id: str | None = None
    worksheet_name: str | None = None


class BatchRequest(BaseModel):
    spreadsheet_id: str | None = None


class RunResult(BaseModel):
    passed: int
    failed: int
    total: int
    worksheet_name: str | None = None
    details: list[dict[str, Any]]


class BatchResult(BaseModel):
    worksheets: list[RunResult]
    total_passed: int
    total_failed: int
    total_tests: int


@app.post("/run", response_model=RunResult)
async def run_tests(request: RunRequest):
    """Run all tests from a single worksheet."""
    spreadsheet_id = request.spreadsheet_id or os.getenv("SPREADSHEET_ID")
    worksheet_name = request.worksheet_name or os.getenv("WORKSHEET_NAME")

    if not spreadsheet_id:
        raise HTTPException(400, "No spreadsheet_id provided")

    spreadsheet_id = extract_spreadsheet_id(spreadsheet_id)
    client = get_sheets_client()

    try:
        spreadsheet = client.open_by_key(spreadsheet_id)
    except gspread.SpreadsheetNotFound:
        raise HTTPException(404, f"Spreadsheet not found: {spreadsheet_id}")

    worksheet = spreadsheet.worksheet(worksheet_name) if worksheet_name else spreadsheet.sheet1
    result = process_worksheet(worksheet)

    # Save the entire result object to the database
    database.save_run(result)

    return RunResult(**result)


@app.post("/batch", response_model=BatchResult)
async def batch_run_tests(request: BatchRequest):
    """Run tests from all worksheets in parallel."""
    spreadsheet_id = request.spreadsheet_id or os.getenv("SPREADSHEET_ID")

    if not spreadsheet_id:
        raise HTTPException(400, "No spreadsheet_id provided")

    spreadsheet_id = extract_spreadsheet_id(spreadsheet_id)
    client = get_sheets_client()

    try:
        spreadsheet = client.open_by_key(spreadsheet_id)
    except gspread.SpreadsheetNotFound:
        raise HTTPException(404, f"Spreadsheet not found: {spreadsheet_id}")

    worksheets = spreadsheet.worksheets()

    loop = asyncio.get_event_loop()
    with ThreadPoolExecutor() as executor:
        results = await asyncio.gather(
            *[loop.run_in_executor(executor, process_worksheet, ws) for ws in worksheets]
        )

    for r in results:
        database.save_run(r)

    total_passed = sum(r["passed"] for r in results)
    total_failed = sum(r["failed"] for r in results)
    total_tests = sum(r["total"] for r in results)

    return BatchResult(
        worksheets=[RunResult(**r) for r in results],
        total_passed=total_passed,
        total_failed=total_failed,
        total_tests=total_tests,
    )


@app.get("/reports", response_class=HTMLResponse)
async def view_reports(request: Request):
    """Serve the HTML dashboard directly to the browser, reading from the database."""
    runs = database.get_all_runs()
    return templates.TemplateResponse(
        request=request, name="dashboard.html", context={"runs": runs}
    )


@app.get("/reports/{run_id}", response_class=HTMLResponse)
async def view_specific_report(request: Request, run_id: int):
    """Serve a specific report by rendering the details from the database."""
    run_details = database.get_run_details(run_id)
    if not run_details:
        raise HTTPException(404, "Report not found")

    # Fetch the summary for this specific run to pass to the template
    # (In a production app, we'd query just the one run, but this is fine for now)
    all_runs = database.get_all_runs()
    run_summary = next((r for r in all_runs if r["id"] == run_id), None)

    return templates.TemplateResponse(
        request=request,
        name="report.html",
        context={
            "run": run_summary,
            "details": run_details,
            "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
    )


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
