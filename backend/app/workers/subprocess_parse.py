"""Isolated subprocess worker for safely parsing untrusted CSV and XLSX files."""

import json
import sys
from pathlib import Path

import openpyxl
import pandas as pd


def _apply_posix_limits(max_memory_mb: int) -> None:
    try:
        import resource  # POSIX only (Linux containers / macOS)

        limit_bytes = max_memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
    except (ImportError, ValueError, OSError):
        pass


def _dedupe_columns(raw_cols: list) -> list[str]:
    seen: dict[str, int] = {}
    cleaned: list[str] = []
    for idx, col in enumerate(raw_cols):
        name = str(col).strip() if col is not None else ""
        if not name or name.lower() == "nan":
            name = f"column_{idx + 1}"
        name = name[:150]
        if name in seen:
            seen[name] += 1
            unique_name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
            unique_name = name
        cleaned.append(unique_name)
    return cleaned


def _infer_logical_type(series: pd.Series) -> str:
    non_null = series.dropna()
    if non_null.empty:
        return "string"
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"

    # Attempt safe inference on string columns
    as_str = non_null.astype(str).str.strip()
    lowered = set(as_str.str.lower().unique())
    if lowered.issubset({"true", "false", "0", "1", "yes", "no"}) and len(lowered) <= 2:
        return "boolean"

    num = pd.to_numeric(as_str, errors="coerce")
    if num.notna().mean() >= 0.9:
        if (num.dropna() % 1 == 0).all():
            return "integer"
        return "float"

    try:
        dt = pd.to_datetime(as_str, errors="coerce", format="mixed")
        if dt.notna().mean() >= 0.9:
            return "datetime"
    except (ValueError, TypeError):
        return "string"

    return "string"


def parse_file(file_path: Path, file_format: str, max_rows: int, max_cols: int) -> dict:
    if file_format == "csv":
        df = None
        last_err: Exception | None = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                df = pd.read_csv(
                    file_path,
                    encoding=enc,
                    nrows=max_rows + 1,
                    keep_default_na=True,
                    on_bad_lines="error",
                    low_memory=False,
                )
                break
            except UnicodeDecodeError as exc:
                last_err = exc
                continue
        if df is None:
            raise ValueError(f"Unable to decode CSV file: {last_err}")
    elif file_format == "xlsx":
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb.active
            if ws is None:
                raise ValueError("Workbook contains no active worksheet.")
            rows_iter = ws.iter_rows(values_only=True)
            header = next(rows_iter, None)
            if header is None:
                raise ValueError("Worksheet is empty.")
            if len(header) > max_cols:
                raise ValueError(f"Column count exceeds limit of {max_cols}.")
            data_rows = []
            for idx, row in enumerate(rows_iter):
                if idx >= max_rows:
                    raise ValueError(f"Row count exceeds limit of {max_rows}.")
                data_rows.append(list(row[: len(header)]))
            df = pd.DataFrame(data_rows, columns=list(header))
        finally:
            wb.close()
    else:
        raise ValueError(f"Unsupported file format: {file_format}")

    if len(df) > max_rows:
        raise ValueError(f"Row count exceeds limit of {max_rows}.")
    if len(df.columns) == 0:
        raise ValueError("Dataset contains no columns.")
    if len(df.columns) > max_cols:
        raise ValueError(f"Column count exceeds limit of {max_cols}.")

    df.columns = _dedupe_columns(list(df.columns))
    schema = [
        {
            "name": col,
            "dtype": _infer_logical_type(df[col]),
            "nullable": bool(df[col].isna().any()),
        }
        for col in df.columns
    ]
    return {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns_schema": schema,
    }


def main() -> int:
    _apply_posix_limits(max_memory_mb=1024)
    if len(sys.argv) != 5:
        print(json.dumps({"ok": False, "error": "Invalid parser arguments."}))
        return 1
    file_path = Path(sys.argv[1])
    file_format = sys.argv[2]
    max_rows = int(sys.argv[3])
    max_cols = int(sys.argv[4])

    try:
        result = parse_file(file_path, file_format, max_rows, max_cols)
        print(json.dumps({"ok": True, "result": result}))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
