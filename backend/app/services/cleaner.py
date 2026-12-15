"""Defensible recommendation generation and explicit-approval dataset cleaning service."""

from typing import Any

import pandas as pd

from app.services.profiler import EMAIL_RE


def generate_cleaning_suggestions(
    df: pd.DataFrame,
    columns_schema: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Analyze DataFrame and propose reviewable, defensible cleaning actions."""
    suggestions: list[dict[str, Any]] = []
    row_count = int(len(df))
    if row_count == 0:
        return suggestions

    schema_map = {c["name"]: c.get("dtype", "string") for c in columns_schema}

    # 1. Exact duplicate rows -> suggest review / optional removal
    dup_mask = df.duplicated(keep="first")
    dup_count = int(dup_mask.sum())
    if dup_count > 0:
        dup_indices = [int(i) for i in df.index[dup_mask].tolist()[:5]]
        preview = [
            {
                "row_index": idx,
                "before": {str(c): (None if pd.isna(df.iloc[idx][c]) else str(df.iloc[idx][c])) for c in df.columns[:5]},
                "after": "(remove exact duplicate row)",
            }
            for idx in dup_indices
        ]
        suggestions.append(
            {
                "action_type": "drop_exact_duplicates",
                "column_name": None,
                "affected_rows": dup_count,
                "rationale": (
                    f"Found {dup_count} exact duplicate row(s) matching across all columns. "
                    "Approve only if duplicate entries are unintended."
                ),
                "parameters": {"keep": "first"},
                "preview_diff": preview,
            }
        )

    for col in df.columns:
        series = df[col]
        dtype = schema_map.get(col, "string")
        non_null = series.dropna()
        missing_count = int(series.isna().sum())
        missing_rate = missing_count / row_count

        # 2. Leading/trailing whitespace in string columns
        if dtype == "string" and not non_null.empty:
            as_str = non_null.astype(str)
            ws_mask = as_str != as_str.str.strip()
            ws_count = int(ws_mask.sum())
            if ws_count > 0:
                ws_indices = [int(i) for i in as_str.index[ws_mask].tolist()[:5]]
                suggestions.append(
                    {
                        "action_type": "trim_whitespace",
                        "column_name": col,
                        "affected_rows": ws_count,
                        "rationale": f"Trim leading/trailing whitespace from {ws_count} value(s) in '{col}'.",
                        "parameters": {},
                        "preview_diff": [
                            {
                                "row_index": idx,
                                "before": repr(str(df.iloc[idx][col])),
                                "after": repr(str(df.iloc[idx][col]).strip()),
                            }
                            for idx in ws_indices
                        ],
                    }
                )

            # Email casing normalization
            trimmed = as_str.str.strip()
            if trimmed.head(200).str.match(EMAIL_RE).mean() >= 0.7:
                upper_mask = trimmed.str.match(EMAIL_RE) & (trimmed != trimmed.str.lower())
                upper_count = int(upper_mask.sum())
                if upper_count > 0:
                    upper_indices = [int(i) for i in trimmed.index[upper_mask].tolist()[:5]]
                    suggestions.append(
                        {
                            "action_type": "normalize_case",
                            "column_name": col,
                            "affected_rows": upper_count,
                            "rationale": f"Normalize {upper_count} email value(s) in '{col}' to lowercase.",
                            "parameters": {"case": "lower"},
                            "preview_diff": [
                                {
                                    "row_index": idx,
                                    "before": str(df.iloc[idx][col]),
                                    "after": str(df.iloc[idx][col]).strip().lower(),
                                }
                                for idx in upper_indices
                            ],
                        }
                    )

                invalid_email_mask = ~trimmed.str.match(EMAIL_RE)
                invalid_email_count = int(invalid_email_mask.sum())
                if invalid_email_count > 0:
                    bad_idx = [int(i) for i in trimmed.index[invalid_email_mask].tolist()[:5]]
                    suggestions.append(
                        {
                            "action_type": "flag_for_review",
                            "column_name": col,
                            "affected_rows": invalid_email_count,
                            "rationale": (
                                f"{invalid_email_count} value(s) in '{col}' do not match valid email syntax; "
                                "manual correction is recommended rather than automatic guessing."
                            ),
                            "parameters": {"issue": "invalid_email_format"},
                            "preview_diff": [
                                {"row_index": idx, "before": str(df.iloc[idx][col]), "after": "(requires manual review)"}
                                for idx in bad_idx
                            ],
                        }
                    )

        # 3. Missing value recommendations (only suggest imputation when defensible)
        if missing_count > 0:
            miss_indices = [int(i) for i in series.index[series.isna()].tolist()[:5]]
            if dtype in {"integer", "float"}:
                num = pd.to_numeric(non_null, errors="coerce").dropna()
                if len(num) >= 5 and missing_rate <= 0.30:
                    median_val = float(num.median())
                    fill_val: int | float = int(round(median_val)) if dtype == "integer" else round(median_val, 4)
                    suggestions.append(
                        {
                            "action_type": "impute_median",
                            "column_name": col,
                            "affected_rows": missing_count,
                            "rationale": (
                                f"Column '{col}' has {missing_count} missing value(s) ({missing_rate:.1%} <= 30%). "
                                f"Median imputation ({fill_val}) is robust against skewness."
                            ),
                            "parameters": {"fill_value": fill_val},
                            "preview_diff": [
                                {"row_index": idx, "before": None, "after": fill_val}
                                for idx in miss_indices
                            ],
                        }
                    )
                else:
                    suggestions.append(
                        {
                            "action_type": "flag_for_review",
                            "column_name": col,
                            "affected_rows": missing_count,
                            "rationale": (
                                f"Column '{col}' has {missing_count} missing value(s) ({missing_rate:.1%}). "
                                "Automatic imputation is withheld because missingness is high or sample size is too small."
                            ),
                            "parameters": {"issue": "high_missingness_numeric"},
                            "preview_diff": [
                                {"row_index": idx, "before": None, "after": "(requires manual review)"}
                                for idx in miss_indices
                            ],
                        }
                    )
            else:
                if len(non_null) >= 5 and missing_rate <= 0.20:
                    vc = non_null.astype(str).value_counts(normalize=True)
                    top_val = str(vc.index[0])
                    top_share = float(vc.iloc[0])
                    if top_share >= 0.40:
                        suggestions.append(
                            {
                                "action_type": "impute_mode",
                                "column_name": col,
                                "affected_rows": missing_count,
                                "rationale": (
                                    f"Column '{col}' has {missing_count} missing value(s) ({missing_rate:.1%}). "
                                    f"Dominant mode '{top_val}' accounts for {top_share:.1%} of observed values."
                                ),
                                "parameters": {"fill_value": top_val},
                                "preview_diff": [
                                    {"row_index": idx, "before": None, "after": top_val}
                                    for idx in miss_indices
                                ],
                            }
                        )
                    else:
                        suggestions.append(
                            {
                                "action_type": "flag_for_review",
                                "column_name": col,
                                "affected_rows": missing_count,
                                "rationale": (
                                    f"Column '{col}' has {missing_count} missing value(s), with no dominant category "
                                    f"(top share {top_share:.1%} < 40%); avoid blind mode imputation."
                                ),
                                "parameters": {"issue": "no_defensible_mode"},
                                "preview_diff": [
                                    {"row_index": idx, "before": None, "after": "(requires manual review)"}
                                    for idx in miss_indices
                                ],
                            }
                        )

        # 4. Datetime standardization
        if dtype == "datetime" and not non_null.empty:
            parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
            valid_mask = parsed.notna()
            formatted = parsed[valid_mask].dt.strftime("%Y-%m-%d")
            orig_str = non_null[valid_mask].astype(str).str.strip()
            diff_mask = orig_str != formatted
            diff_count = int(diff_mask.sum())
            if diff_count > 0:
                diff_indices = [int(i) for i in orig_str.index[diff_mask].tolist()[:5]]
                suggestions.append(
                    {
                        "action_type": "standardize_date",
                        "column_name": col,
                        "affected_rows": diff_count,
                        "rationale": f"Standardize {diff_count} date value(s) in '{col}' to ISO-8601 (YYYY-MM-DD).",
                        "parameters": {"format": "%Y-%m-%d"},
                        "preview_diff": [
                            {
                                "row_index": idx,
                                "before": str(df.iloc[idx][col]),
                                "after": str(formatted.loc[idx]),
                            }
                            for idx in diff_indices
                        ],
                    }
                )

    return suggestions


def apply_approved_cleaning(
    df: pd.DataFrame,
    approved_suggestions: list[Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Apply only explicitly approved cleaning actions to a copy of the DataFrame."""
    cleaned = df.copy()
    applied_actions: list[dict[str, Any]] = []

    for sug in approved_suggestions:
        action = sug.action_type
        col = sug.column_name
        params = sug.parameters or {}

        if action == "flag_for_review":
            continue

        if action == "drop_exact_duplicates":
            before_rows = len(cleaned)
            cleaned = cleaned.drop_duplicates(keep=params.get("keep", "first")).reset_index(drop=True)
            removed = before_rows - len(cleaned)
            applied_actions.append({"action": action, "column": None, "rows_modified": removed})
            continue

        if not col or col not in cleaned.columns:
            continue

        if action == "trim_whitespace":
            mask = cleaned[col].notna()
            before = cleaned.loc[mask, col].astype(str)
            after = before.str.strip()
            changed = int((before != after).sum())
            cleaned.loc[mask, col] = after
            applied_actions.append({"action": action, "column": col, "rows_modified": changed})

        elif action == "normalize_case":
            mask = cleaned[col].notna()
            before = cleaned.loc[mask, col].astype(str)
            case_mode = params.get("case", "lower")
            after = before.str.strip().str.lower() if case_mode == "lower" else before.str.strip().str.upper()
            changed = int((before != after).sum())
            cleaned.loc[mask, col] = after
            applied_actions.append({"action": action, "column": col, "rows_modified": changed})

        elif action in {"impute_median", "impute_mode"}:
            fill_val = params.get("fill_value")
            missing_mask = cleaned[col].isna()
            changed = int(missing_mask.sum())
            cleaned.loc[missing_mask, col] = fill_val
            applied_actions.append(
                {"action": action, "column": col, "rows_modified": changed, "fill_value": fill_val}
            )

        elif action == "standardize_date":
            mask = cleaned[col].notna()
            parsed = pd.to_datetime(cleaned.loc[mask, col], errors="coerce", format="mixed")
            valid_idx = parsed.dropna().index
            fmt = params.get("format", "%Y-%m-%d")
            formatted = parsed.loc[valid_idx].dt.strftime(fmt)
            changed = int((cleaned.loc[valid_idx, col].astype(str) != formatted).sum())
            cleaned.loc[valid_idx, col] = formatted
            applied_actions.append({"action": action, "column": col, "rows_modified": changed})

    summary = {
        "original_rows": int(len(df)),
        "cleaned_rows": int(len(cleaned)),
        "actions_applied": applied_actions,
    }
    return cleaned, summary
