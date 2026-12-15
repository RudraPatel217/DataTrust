"""Automated dataset profiling service."""

import re
from typing import Any

import numpy as np
import pandas as pd

ANALYSIS_VERSION = "1.0.0"

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9\-\(\)\.\s]{7,20}$")


def _safe_float(val: Any) -> float | None:
    if val is None or pd.isna(val) or np.isinf(val):
        return None
    return round(float(val), 6)


def _infer_semantic_type(series: pd.Series, declared_dtype: str) -> str:
    non_null = series.dropna()
    if non_null.empty:
        return declared_dtype
    if declared_dtype in {"integer", "float", "boolean", "datetime"}:
        return declared_dtype
    str_vals = non_null.astype(str).str.strip()
    sample = str_vals.head(500)
    email_rate = sample.str.match(EMAIL_RE).mean()
    if email_rate >= 0.7:
        return "email"
    phone_rate = sample.apply(lambda s: bool(PHONE_RE.match(s)) and sum(c.isdigit() for c in s) >= 7).mean()
    if phone_rate >= 0.7:
        return "phone"
    if non_null.nunique() <= max(20, int(len(non_null) * 0.2)):
        return "categorical"
    return "text"


def profile_dataframe(df: pd.DataFrame, columns_schema: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a comprehensive structured profiling report for a DataFrame."""
    row_count = int(len(df))
    col_count = int(len(df.columns))
    schema_map = {c["name"]: c.get("dtype", "string") for c in columns_schema}

    total_cells = row_count * col_count
    total_missing = int(df.isna().sum().sum()) if total_cells > 0 else 0
    exact_duplicate_rows = int(df.duplicated().sum()) if row_count > 0 else 0

    columns_profile: list[dict[str, Any]] = []
    outlier_summary: list[dict[str, Any]] = []

    for col in df.columns:
        series = df[col]
        declared_dtype = schema_map.get(col, "string")
        semantic_type = _infer_semantic_type(series, declared_dtype)
        missing_count = int(series.isna().sum())
        missing_pct = round((missing_count / row_count) * 100, 2) if row_count > 0 else 0.0
        non_null = series.dropna()
        unique_count = int(non_null.nunique())
        unique_pct = round((unique_count / len(non_null)) * 100, 2) if len(non_null) > 0 else 0.0

        col_info: dict[str, Any] = {
            "name": col,
            "inferred_type": declared_dtype,
            "semantic_type": semantic_type,
            "missing_count": missing_count,
            "missing_percentage": missing_pct,
            "unique_count": unique_count,
            "unique_percentage": unique_pct,
            "sample_values": [
                v.isoformat() if hasattr(v, "isoformat") else (v.item() if hasattr(v, "item") else str(v))
                for v in non_null.head(5).tolist()
            ],
        }

        numeric_series = None
        if declared_dtype in {"integer", "float"} or pd.api.types.is_numeric_dtype(series):
            numeric_series = pd.to_numeric(series, errors="coerce").dropna()

        if numeric_series is not None and not numeric_series.empty and not pd.api.types.is_bool_dtype(series):
            q25 = float(numeric_series.quantile(0.25))
            q50 = float(numeric_series.quantile(0.50))
            q75 = float(numeric_series.quantile(0.75))
            iqr = q75 - q25
            lower_fence = q25 - 1.5 * iqr
            upper_fence = q75 + 1.5 * iqr
            outlier_mask = (numeric_series < lower_fence) | (numeric_series > upper_fence)
            outlier_indices = [int(i) for i in numeric_series.index[outlier_mask].tolist()[:100]]
            outlier_count = int(outlier_mask.sum())

            col_info["statistics"] = {
                "min": _safe_float(numeric_series.min()),
                "max": _safe_float(numeric_series.max()),
                "mean": _safe_float(numeric_series.mean()),
                "median": _safe_float(q50),
                "std": _safe_float(numeric_series.std(ddof=1)) if len(numeric_series) > 1 else 0.0,
                "p25": _safe_float(q25),
                "p75": _safe_float(q75),
                "iqr": _safe_float(iqr),
                "iqr_outlier_count": outlier_count,
            }
            if outlier_count > 0:
                outlier_summary.append(
                    {
                        "column": col,
                        "outlier_count": outlier_count,
                        "lower_fence": _safe_float(lower_fence),
                        "upper_fence": _safe_float(upper_fence),
                        "sample_row_indices": outlier_indices[:25],
                        "note": "Values outside 1.5*IQR statistical fences; inspect before treating as errors.",
                    }
                )
        elif semantic_type == "datetime":
            dt = pd.to_datetime(non_null, errors="coerce", format="mixed")
            valid_dt = dt.dropna()
            invalid_dt_count = int(dt.isna().sum())
            col_info["statistics"] = {
                "min_date": valid_dt.min().isoformat() if not valid_dt.empty else None,
                "max_date": valid_dt.max().isoformat() if not valid_dt.empty else None,
                "invalid_date_count": invalid_dt_count,
            }
        else:
            str_vals = non_null.astype(str)
            top_counts = str_vals.value_counts().head(10)
            col_info["statistics"] = {
                "min_length": int(str_vals.str.len().min()) if not str_vals.empty else 0,
                "max_length": int(str_vals.str.len().max()) if not str_vals.empty else 0,
                "leading_trailing_whitespace_count": int((str_vals != str_vals.str.strip()).sum()),
                "top_values": [
                    {"value": str(k), "count": int(v)} for k, v in top_counts.items()
                ],
            }
            if semantic_type == "email":
                invalid_emails = int((~str_vals.str.strip().str.match(EMAIL_RE)).sum())
                col_info["statistics"]["invalid_format_count"] = invalid_emails
            elif semantic_type == "phone":
                invalid_phones = int(
                    (~str_vals.str.strip().apply(lambda s: bool(PHONE_RE.match(s)) and sum(c.isdigit() for c in s) >= 7)).sum()
                )
                col_info["statistics"]["invalid_format_count"] = invalid_phones

        columns_profile.append(col_info)

    summary = {
        "row_count": row_count,
        "column_count": col_count,
        "total_cells": total_cells,
        "missing_cells": total_missing,
        "missing_percentage": round((total_missing / total_cells) * 100, 2) if total_cells > 0 else 0.0,
        "exact_duplicate_rows": exact_duplicate_rows,
        "columns_with_outliers": len(outlier_summary),
    }
    details = {
        "columns": columns_profile,
        "statistical_outliers": outlier_summary,
    }
    return {"summary": summary, "details": details}
