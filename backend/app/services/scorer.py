"""Documented, configurable Data Quality Scoring engine."""

from typing import Any

import pandas as pd

DEFAULT_WEIGHTS = {
    "completeness": 0.30,
    "validity": 0.30,
    "uniqueness": 0.25,
    "consistency": 0.15,
    "accuracy": 0.0,
}


def compute_quality_score(
    df: pd.DataFrame,
    *,
    validation_issues: list[dict[str, Any]],
    weights: dict[str, float] | None = None,
    accuracy_rule_evaluated: bool = False,
) -> dict[str, Any]:
    """Compute documented 0-100 quality dimensions and weighted overall score.

    Accuracy is ONLY calculated when independently verifiable reference rules
    (category == 'accuracy') were evaluated; otherwise it is reported as null and
    never fabricated.
    """
    row_count = int(len(df))
    col_count = int(len(df.columns))
    total_cells = max(row_count * col_count, 1)

    # 1. Completeness: proportion of non-missing cells
    missing_cells = int(df.isna().sum().sum()) if row_count > 0 and col_count > 0 else 0
    completeness = round(max(0.0, 100.0 * (1.0 - (missing_cells / total_cells))), 2)

    # 2. Uniqueness: proportion of non-duplicate rows
    dup_rows = int(df.duplicated().sum()) if row_count > 0 else 0
    uniqueness = round(max(0.0, 100.0 * (1.0 - (dup_rows / max(row_count, 1)))), 2)

    # 3. Validity: penalize format/validation rule violations relative to total cells
    validity_violations = sum(
        int(i["affected_count"])
        for i in validation_issues
        if i.get("category") in {"validation", "format"}
    )
    validity = round(max(0.0, 100.0 * (1.0 - min(1.0, validity_violations / total_cells))), 2)

    # 4. Consistency: penalize whitespace/casing/cross-column consistency violations
    consistency_violations = sum(
        int(i["affected_count"])
        for i in validation_issues
        if i.get("category") == "consistency"
    )
    consistency = round(max(0.0, 100.0 * (1.0 - min(1.0, consistency_violations / total_cells))), 2)

    # 5. Accuracy: only when independently verifiable ground-truth checks exist
    accuracy_issues = [i for i in validation_issues if i.get("category") == "accuracy"]
    has_verifiable_accuracy = accuracy_rule_evaluated or len(accuracy_issues) > 0
    accuracy: float | None = None
    if has_verifiable_accuracy:
        acc_violations = sum(int(i["affected_count"]) for i in accuracy_issues)
        accuracy = round(max(0.0, 100.0 * (1.0 - min(1.0, acc_violations / total_cells))), 2)

    # Normalize configurable weights across active dimensions
    merged_weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    active_dims = {
        "completeness": completeness,
        "validity": validity,
        "uniqueness": uniqueness,
        "consistency": consistency,
    }
    if accuracy is not None and merged_weights.get("accuracy", 0.0) > 0:
        active_dims["accuracy"] = accuracy

    weight_sum = sum(max(0.0, float(merged_weights.get(k, 0.0))) for k in active_dims)
    if weight_sum <= 0:
        normalized_weights = {k: 1.0 / len(active_dims) for k in active_dims}
    else:
        normalized_weights = {
            k: round(max(0.0, float(merged_weights.get(k, 0.0))) / weight_sum, 4)
            for k in active_dims
        }

    overall_score = round(
        sum(active_dims[k] * normalized_weights[k] for k in active_dims),
        2,
    )

    dimension_scores = {
        "completeness": completeness,
        "validity": validity,
        "uniqueness": uniqueness,
        "consistency": consistency,
        "accuracy": accuracy,
        "accuracy_verifiable": has_verifiable_accuracy,
        "accuracy_note": (
            "Measured against user-supplied verified reference values."
            if has_verifiable_accuracy
            else "Not scored: accuracy cannot be verified objectively without an external ground-truth reference."
        ),
        "weights_applied": normalized_weights,
        "formula": "overall = sum(dimension_score * normalized_weight for verifiable dimensions)",
    }

    return {
        "overall_score": overall_score,
        "dimension_scores": dimension_scores,
        "summary": {
            "overall_score": overall_score,
            "missing_cells": missing_cells,
            "duplicate_rows": dup_rows,
            "validity_violations": validity_violations,
            "consistency_violations": consistency_violations,
            "accuracy_verifiable": has_verifiable_accuracy,
        },
    }
