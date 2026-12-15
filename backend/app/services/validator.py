"""Configurable rule-based and automatic dataset validation service."""

import re
from typing import Any

import pandas as pd

from app.models.analysis import ValidationRule
from app.services.profiler import EMAIL_RE, PHONE_RE


def _sample_row_values(df: pd.DataFrame, col: str | None, indices: list[int]) -> list[Any]:
    if not col or col not in df.columns:
        return []
    samples = []
    for idx in indices[:5]:
        val = df.iloc[idx][col]
        samples.append(None if pd.isna(val) else str(val)[:120])
    return samples


def _eval_single_rule(
    df: pd.DataFrame,
    *,
    rule_id: Any,
    name: str,
    rule_type: str,
    column_name: str | None,
    severity: str,
    config: dict[str, Any],
) -> dict[str, Any] | None:
    if column_name and column_name not in df.columns:
        return {
            "rule_id": rule_id,
            "category": "validation",
            "severity": "error",
            "column_name": column_name,
            "row_indices": [],
            "affected_count": 0,
            "confidence": 1.0,
            "explanation": f"Rule '{name}' references missing column '{column_name}'.",
            "sample_values": [],
        }

    bad_indices: list[int] = []
    explanation = ""

    if rule_type == "not_null" and column_name:
        mask = df[column_name].isna() | (df[column_name].astype(str).str.strip() == "")
        bad_indices = [int(i) for i in df.index[mask].tolist()]
        explanation = f"Rule '{name}' (not_null): {len(bad_indices)} record(s) have missing or blank '{column_name}'."

    elif rule_type == "dtype" and column_name:
        expected = config.get("expected_type", "float")
        non_null = df[column_name].dropna()
        if expected in {"integer", "float"}:
            coerced = pd.to_numeric(non_null, errors="coerce")
            mask = coerced.isna()
            if expected == "integer":
                mask = mask | ((coerced.fillna(0) % 1) != 0)
            bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        elif expected == "datetime":
            coerced = pd.to_datetime(non_null, errors="coerce", format="mixed")
            bad_indices = [int(i) for i in non_null.index[coerced.isna()].tolist()]
        elif expected == "boolean":
            allowed = {"true", "false", "0", "1", "yes", "no"}
            mask = ~non_null.astype(str).str.strip().str.lower().isin(allowed)
            bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = (
            f"Rule '{name}' (dtype={expected}): {len(bad_indices)} non-null value(s) in '{column_name}' "
            f"could not be parsed as {expected}."
        )

    elif rule_type == "email" and column_name:
        non_null = df[column_name].dropna().astype(str).str.strip()
        mask = ~non_null.str.match(EMAIL_RE)
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = f"Rule '{name}' (email): {len(bad_indices)} value(s) in '{column_name}' do not match standard email syntax."

    elif rule_type == "phone" and column_name:
        non_null = df[column_name].dropna().astype(str).str.strip()
        mask = ~non_null.apply(lambda s: bool(PHONE_RE.match(s)) and sum(c.isdigit() for c in s) >= 7)
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = f"Rule '{name}' (phone): {len(bad_indices)} value(s) in '{column_name}' failed phone format checks."

    elif rule_type == "range" and column_name:
        min_val = config.get("min")
        max_val = config.get("max")
        non_null = df[column_name].dropna()
        num = pd.to_numeric(non_null, errors="coerce")
        mask = num.isna()
        if min_val is not None:
            mask = mask | (num < float(min_val))
        if max_val is not None:
            mask = mask | (num > float(max_val))
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = (
            f"Rule '{name}' (range [{min_val}, {max_val}]): {len(bad_indices)} value(s) in '{column_name}' "
            "are outside configured bounds or non-numeric (verify domain context before editing)."
        )

    elif rule_type == "date" and column_name:
        non_null = df[column_name].dropna()
        dt = pd.to_datetime(non_null, errors="coerce", format="mixed")
        mask = dt.isna()
        if config.get("min_date"):
            mask = mask | (dt < pd.Timestamp(config["min_date"]))
        if config.get("max_date"):
            mask = mask | (dt > pd.Timestamp(config["max_date"]))
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = f"Rule '{name}' (date): {len(bad_indices)} value(s) in '{column_name}' failed date validity or date bounds."

    elif rule_type == "regex" and column_name:
        pattern = str(config.get("pattern", ""))
        if not pattern or len(pattern) > 250:
            return None
        try:
            compiled = re.compile(pattern)
        except re.error:
            return {
                "rule_id": rule_id,
                "category": "validation",
                "severity": "error",
                "column_name": column_name,
                "row_indices": [],
                "affected_count": 0,
                "confidence": 1.0,
                "explanation": f"Rule '{name}' has an invalid regular expression.",
                "sample_values": [],
            }
        non_null = df[column_name].dropna().astype(str)
        mask = ~non_null.apply(lambda s: bool(compiled.search(s[:500])))
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = f"Rule '{name}' (regex): {len(bad_indices)} value(s) in '{column_name}' did not match pattern '{pattern}'."

    elif rule_type == "allowed_values" and column_name:
        allowed = set(str(v) for v in config.get("values", []))
        non_null = df[column_name].dropna().astype(str).str.strip()
        mask = ~non_null.isin(allowed)
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = f"Rule '{name}' (allowed_values): {len(bad_indices)} value(s) in '{column_name}' are outside the permitted set."

    elif rule_type == "cross_column":
        left_col = config.get("left_column") or column_name
        right_col = config.get("right_column")
        operator = config.get("operator", "lt")  # lt | lte | eq | neq | if_present_then_required
        if not left_col or not right_col or left_col not in df.columns or right_col not in df.columns:
            return None
        if operator == "if_present_then_required":
            mask = df[left_col].notna() & df[right_col].isna()
        else:
            left_num = pd.to_numeric(df[left_col], errors="coerce")
            right_num = pd.to_numeric(df[right_col], errors="coerce")
            valid_both = left_num.notna() & right_num.notna()
            if operator == "lt":
                mask = valid_both & ~(left_num < right_num)
            elif operator == "lte":
                mask = valid_both & ~(left_num <= right_num)
            elif operator == "eq":
                mask = valid_both & ~(left_num == right_num)
            elif operator == "neq":
                mask = valid_both & ~(left_num != right_num)
            else:
                mask = pd.Series(False, index=df.index)
        bad_indices = [int(i) for i in df.index[mask].tolist()]
        explanation = (
            f"Cross-column rule '{name}' ({left_col} {operator} {right_col}): "
            f"{len(bad_indices)} row(s) violated this relationship."
        )
        column_name = f"{left_col} -> {right_col}"

    elif rule_type == "accuracy_reference" and column_name:
        # Independent verification against user-provided ground-truth allowed reference list
        verified_values = set(str(v) for v in config.get("verified_values", []))
        non_null = df[column_name].dropna().astype(str).str.strip()
        mask = ~non_null.isin(verified_values)
        bad_indices = [int(i) for i in non_null.index[mask].tolist()]
        explanation = (
            f"Verified reference rule '{name}': {len(bad_indices)} value(s) in '{column_name}' "
            "differ from the supplied ground-truth reference values."
        )

    if not bad_indices:
        return None

    return {
        "rule_id": rule_id,
        "category": "accuracy" if rule_type == "accuracy_reference" else "validation",
        "severity": severity,
        "column_name": column_name,
        "row_indices": bad_indices[:500],
        "affected_count": len(bad_indices),
        "confidence": 1.0,
        "explanation": explanation,
        "sample_values": _sample_row_values(df, column_name, bad_indices),
    }


def run_validation(
    df: pd.DataFrame,
    *,
    columns_schema: list[dict[str, Any]],
    user_rules: list[ValidationRule],
) -> dict[str, Any]:
    """Run user-configured rules plus automatic baseline schema/format checks."""
    issues: list[dict[str, Any]] = []
    evaluated_rules = 0

    # 1. User-configured enabled rules
    for rule in user_rules:
        if not rule.is_enabled:
            continue
        evaluated_rules += 1
        res = _eval_single_rule(
            df,
            rule_id=rule.id,
            name=rule.name,
            rule_type=rule.rule_type,
            column_name=rule.column_name,
            severity=rule.severity,
            config=rule.config or {},
        )
        if res is not None:
            issues.append(res)

    # 2. Automatic baseline checks based on inferred column types (missing, type mismatch, email/phone)
    schema_map = {c["name"]: c.get("dtype", "string") for c in columns_schema}
    for col in df.columns:
        dtype = schema_map.get(col, "string")
        # Missing check (informational/warning when missing > 0)
        missing_idx = [int(i) for i in df.index[df[col].isna()].tolist()]
        if missing_idx:
            issues.append(
                {
                    "rule_id": None,
                    "category": "missing",
                    "severity": "warning",
                    "column_name": col,
                    "row_indices": missing_idx[:500],
                    "affected_count": len(missing_idx),
                    "confidence": 1.0,
                    "explanation": f"Automatic completeness check: '{col}' has {len(missing_idx)} missing value(s).",
                    "sample_values": [],
                }
            )

        non_null = df[col].dropna()
        if non_null.empty:
            continue

        # Automatic format checks for email/phone/datetime/numeric anomalies
        if dtype in {"integer", "float"} and not pd.api.types.is_numeric_dtype(df[col]):
            num = pd.to_numeric(non_null, errors="coerce")
            bad = [int(i) for i in non_null.index[num.isna()].tolist()]
            if bad:
                issues.append(
                    {
                        "rule_id": None,
                        "category": "validation",
                        "severity": "error",
                        "column_name": col,
                        "row_indices": bad[:500],
                        "affected_count": len(bad),
                        "confidence": 0.95,
                        "explanation": f"Automatic type check: '{col}' is predominantly {dtype}, but {len(bad)} value(s) are non-numeric.",
                        "sample_values": _sample_row_values(df, col, bad),
                    }
                )
        elif dtype == "string":
            str_vals = non_null.astype(str).str.strip()
            if str_vals.head(200).str.match(EMAIL_RE).mean() >= 0.7:
                bad = [int(i) for i in str_vals.index[~str_vals.str.match(EMAIL_RE)].tolist()]
                if bad:
                    issues.append(
                        {
                            "rule_id": None,
                            "category": "format",
                            "severity": "warning",
                            "column_name": col,
                            "row_indices": bad[:500],
                            "affected_count": len(bad),
                            "confidence": 0.9,
                            "explanation": f"Automatic email format check: '{col}' appears to hold email addresses, and {len(bad)} value(s) do not match standard email syntax.",
                            "sample_values": _sample_row_values(df, col, bad),
                        }
                    )
            elif str_vals.head(200).apply(lambda s: bool(PHONE_RE.match(s)) and sum(c.isdigit() for c in s) >= 7).mean() >= 0.7:
                bad = [
                    int(i)
                    for i in str_vals.index[
                        ~str_vals.apply(lambda s: bool(PHONE_RE.match(s)) and sum(c.isdigit() for c in s) >= 7)
                    ].tolist()
                ]
                if bad:
                    issues.append(
                        {
                            "rule_id": None,
                            "category": "format",
                            "severity": "warning",
                            "column_name": col,
                            "row_indices": bad[:500],
                            "affected_count": len(bad),
                            "confidence": 0.85,
                            "explanation": f"Automatic phone format check: '{col}' appears to hold phone numbers, and {len(bad)} value(s) deviate from standard phone formatting.",
                            "sample_values": _sample_row_values(df, col, bad),
                        }
                    )

            # Whitespace/casing consistency check
            ws_bad = [int(i) for i in non_null.index[non_null.astype(str) != non_null.astype(str).str.strip()].tolist()]
            if ws_bad:
                issues.append(
                    {
                        "rule_id": None,
                        "category": "consistency",
                        "severity": "info",
                        "column_name": col,
                        "row_indices": ws_bad[:500],
                        "affected_count": len(ws_bad),
                        "confidence": 1.0,
                        "explanation": f"Automatic consistency check: '{col}' has {len(ws_bad)} value(s) with leading or trailing whitespace.",
                        "sample_values": _sample_row_values(df, col, ws_bad),
                    }
                )

    total_flagged = sum(i["affected_count"] for i in issues)
    return {
        "summary": {
            "evaluated_user_rules": evaluated_rules,
            "total_issue_groups": len(issues),
            "total_flagged_occurrences": total_flagged,
            "note": "Every flagged group explains the specific rule or heuristic responsible; review before modifying data.",
        },
        "issues": issues,
    }
