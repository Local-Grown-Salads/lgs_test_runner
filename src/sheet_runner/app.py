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
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from sheet_runner import database
from sheet_runner.executor import generate_html_report, process_worksheet
from sheet_runner.sheets import extract_spreadsheet_id, get_sheets_client

load_dotenv()

app = FastAPI(title="Sheet Test Runner")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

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
    html_report: str | None = None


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

    # Generate the report HTML string
    html_report = generate_html_report(result)

    # Save to database
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    database.save_run(
        worksheet_name=result["worksheet_name"],
        timestamp=timestamp,
        passed=result["passed"],
        failed=result["failed"],
        total=result["total"],
        report_html=html_report,
    )

    # Return the result along with the HTML report
    result_dict = dict(result)
    result_dict["html_report"] = html_report
    return RunResult(**result_dict)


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
async def view_reports():
    """Serve the HTML dashboard directly to the browser, reading from the database."""
    runs = database.get_all_runs()

    # Render the dashboard using a simple inline template
    html = "<html><head><title>LGS Test History</title>"
    html += "<style>body { font-family: Arial; padding: 20px; } table { border-collapse: collapse; width: 100%; } th, td { border: 1px solid #ddd; padding: 8px; text-align: left; } th { background-color: #007bff; color: white; }</style>"
    html += "</head><body><h1>LGS Test History</h1><table>"
    html += "<tr><th>ID</th><th>Worksheet</th><th>Date</th><th>Passed</th><th>Failed</th><th>Link</th></tr>"

    for run in runs:
        html += "<tr>"
        html += f"<td>{run['id']}</td>"
        html += f"<td>{run['worksheet_name']}</td>"
        html += f"<td>{run['timestamp']}</td>"
        html += f"<td style='color:green;'>{run['passed']}</td>"
        html += f"<td style='color:red;'>{run['failed']}</td>"
        html += f"<td><a href='/reports/{run['id']}'>View Report</a></td>"
        html += "</tr>"

    html += "</table></body></html>"
    return html


@app.get("/reports/{run_id}", response_class=HTMLResponse)
async def view_specific_report(run_id: int):
    """Serve a specific HTML report from the database."""
    report_html = database.get_run_by_id(run_id)
    if not report_html:
        raise HTTPException(404, "Report not found")
    return report_html


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
