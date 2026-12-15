"""Safe dataset loading using isolated subprocess inspection and bounded in-memory loading."""

import json
import subprocess  # nosec B404 -- used strictly for isolated untrusted-file parser subprocess
import sys
from pathlib import Path

import openpyxl
import pandas as pd
from fastapi import HTTPException, status

from app.core.config import Settings
from app.workers.subprocess_parse import _dedupe_columns


def parse_in_isolated_subprocess(
    file_path: Path,
    file_format: str,
    settings: Settings,
) -> dict:
    """Parse and inspect untrusted dataset in an isolated child process with a strict timeout."""
    cmd = [
        sys.executable,
        "-m",
        "app.workers.subprocess_parse",
        str(file_path),
        file_format,
        str(settings.MAX_ROWS),
        str(settings.MAX_COLUMNS),
    ]
    backend_root = Path(__file__).resolve().parents[2]
    try:
        proc = subprocess.run(  # noqa: S603  # nosec B603 -- fixed argv list, shell=False
            cmd,
            cwd=str(backend_root),
            capture_output=True,
            text=True,
            timeout=settings.PARSE_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            detail="Dataset parsing exceeded the maximum allowed processing time.",
        ) from exc

    stdout = proc.stdout.strip().splitlines()
    if not stdout:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset could not be parsed cleanly.",
        )

    try:
        payload = json.loads(stdout[-1])
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset parser returned malformed metadata.",
        ) from exc

    if not payload.get("ok"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=payload.get("error", "Dataset parsing failed."),
        )
    return payload["result"]


def load_dataframe(
    file_path: Path,
    file_format: str,
    settings: Settings,
) -> pd.DataFrame:
    """Load a previously validated dataset file safely into a Pandas DataFrame."""
    if file_format == "csv":
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                df = pd.read_csv(
                    file_path,
                    encoding=enc,
                    nrows=settings.MAX_ROWS,
                    keep_default_na=True,
                    on_bad_lines="error",
                    low_memory=False,
                )
                df.columns = _dedupe_columns(list(df.columns))
                return df
            except UnicodeDecodeError:
                continue
        raise HTTPException(status_code=400, detail="Failed to decode CSV file.")

    if file_format == "xlsx":
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb.active
            if ws is None:
                raise HTTPException(status_code=400, detail="Workbook has no active sheet.")
            rows_iter = ws.iter_rows(values_only=True)
            header = next(rows_iter, None)
            if header is None:
                raise HTTPException(status_code=400, detail="Workbook is empty.")
            rows = []
            for idx, r in enumerate(rows_iter):
                if idx >= settings.MAX_ROWS:
                    break
                rows.append(list(r[: len(header)]))
            df = pd.DataFrame(rows, columns=_dedupe_columns(list(header)))
            return df
        finally:
            wb.close()

    raise HTTPException(status_code=400, detail="Unsupported file format.")


def dataframe_preview(
    df: pd.DataFrame,
    page: int = 1,
    page_size: int = 25,
) -> tuple[list[str], list[dict]]:
    """Return paginated JSON-safe rows from a DataFrame."""
    start = (page - 1) * page_size
    end = start + page_size
    slice_df = df.iloc[start:end].copy()
    # Replace NaN/NaT/Inf with None for clean JSON serialization
    records = []
    for _, row in slice_df.iterrows():
        item = {}
        for col in slice_df.columns:
            val = row[col]
            if pd.isna(val):
                item[col] = None
            elif hasattr(val, "isoformat"):
                item[col] = val.isoformat()
            elif hasattr(val, "item"):
                item[col] = val.item()
            else:
                item[col] = val
        records.append(item)
    return list(slice_df.columns), records
