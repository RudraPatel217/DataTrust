"""Formula-injection-safe CSV, XLSX, and JSON export utilities."""

import csv
import io
import json
from typing import Any

import openpyxl
import pandas as pd

FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")


def neutralize_formula_cell(value: Any) -> Any:
    """Prevent spreadsheet formula injection (CSV/Excel CWE-1236) on untrusted cell content."""
    if value is None:
        return ""
    if isinstance(value, int | float) and not isinstance(value, bool):
        if pd.isna(value):
            return ""
        return value
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" ")
    if text[0] in FORMULA_TRIGGER_CHARS or (stripped and stripped[0] in FORMULA_TRIGGER_CHARS):
        return "'" + text
    return text


def export_dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """Export a DataFrame to UTF-8 CSV with strict formula-injection escaping."""
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
    writer.writerow([neutralize_formula_cell(str(col)) for col in df.columns])
    for _, row in df.iterrows():
        out_row = []
        for col in df.columns:
            val = row[col]
            if pd.isna(val):
                out_row.append("")
            elif hasattr(val, "isoformat"):
                out_row.append(neutralize_formula_cell(val.isoformat()))
            elif isinstance(val, int | float) and not isinstance(val, bool):
                # In CSV, even negative numbers start with '-'; keep non-formula plain numbers or escape strings
                out_row.append(val)
            else:
                out_row.append(neutralize_formula_cell(str(val)))
        writer.writerow(out_row)
    return buf.getvalue().encode("utf-8")


def export_dataframe_to_xlsx_bytes(df: pd.DataFrame, sheet_name: str = "Data") -> bytes:
    """Export a DataFrame to XLSX with formula-injection protection and explicit cell types."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    headers = [str(neutralize_formula_cell(str(col))) for col in df.columns]
    ws.append(headers)

    for _, row in df.iterrows():
        safe_row = []
        for col in df.columns:
            val = row[col]
            if pd.isna(val):
                safe_row.append(None)
            elif hasattr(val, "isoformat"):
                safe_row.append(neutralize_formula_cell(val.isoformat()))
            elif isinstance(val, int | float) and not isinstance(val, bool):
                safe_row.append(val.item() if hasattr(val, "item") else val)
            else:
                safe_row.append(str(neutralize_formula_cell(str(val))))
        ws.append(safe_row)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_report_to_xlsx_bytes(report_payload: dict[str, Any]) -> bytes:
    """Export structured analysis/quality report bundle into a multi-sheet safe XLSX workbook."""
    wb = openpyxl.Workbook()
    ws_summary = wb.active
    ws_summary.title = "Summary"
    ws_summary.append(["Section", "Metric", "Value"])

    def _flatten(prefix: str, obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, dict | list):
                    ws_summary.append(
                        [
                            str(neutralize_formula_cell(prefix)),
                            str(neutralize_formula_cell(str(k))),
                            str(neutralize_formula_cell(json.dumps(v, default=str)[:500])),
                        ]
                    )
                else:
                    ws_summary.append(
                        [
                            str(neutralize_formula_cell(prefix)),
                            str(neutralize_formula_cell(str(k))),
                            neutralize_formula_cell(v),
                        ]
                    )

    for key, section in report_payload.items():
        if isinstance(section, dict):
            _flatten(key, section)
        else:
            ws_summary.append(
                ["metadata", str(neutralize_formula_cell(key)), str(neutralize_formula_cell(str(section)))]
            )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
