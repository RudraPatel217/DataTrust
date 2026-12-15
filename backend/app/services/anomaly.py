"""Scikit-learn Isolation Forest anomaly detection with explicit preprocessing & explainability."""

from typing import Any

import numpy as np
import pandas as pd
import sklearn
from fastapi import HTTPException, status
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ANOMALY_MODEL_VERSION = "isolation-forest-v1.0.0"


def run_isolation_forest(
    df: pd.DataFrame,
    *,
    columns: list[str],
    contamination: float = 0.05,
    n_estimators: int = 150,
    random_state: int = 42,
) -> dict[str, Any]:
    """Detect multivariate numerical anomalies using an explicit impute+scale+IsolationForest pipeline."""
    if not columns:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one numerical column must be selected for anomaly detection.",
        )

    missing_cols = [c for c in columns if c not in df.columns]
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Selected column(s) not found in dataset: {', '.join(missing_cols)}",
        )

    numeric_df = pd.DataFrame(index=df.index)
    non_numeric_cols: list[str] = []
    for col in columns:
        coerced = pd.to_numeric(df[col], errors="coerce")
        if coerced.notna().sum() < 5:
            non_numeric_cols.append(col)
        else:
            numeric_df[col] = coerced

    if non_numeric_cols:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Column(s) lack sufficient numerical values (>= 5 non-null numeric entries required): "
                + ", ".join(non_numeric_cols)
            ),
        )

    if len(numeric_df) < 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least 10 rows are required to fit Isolation Forest reliably.",
        )

    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            (
                "model",
                IsolationForest(
                    contamination=contamination,
                    n_estimators=n_estimators,
                    random_state=random_state,
                    n_jobs=1,
                ),
            ),
        ]
    )

    pipeline.fit(numeric_df)
    preprocessed = pipeline[:-1].transform(numeric_df)
    model: IsolationForest = pipeline.named_steps["model"]
    predictions = model.predict(preprocessed)  # -1 = anomaly, 1 = normal
    decision_scores = model.decision_function(preprocessed)  # lower/negative = more anomalous

    # Rank percentile where 100 = most anomalous
    ranks = pd.Series(decision_scores).rank(ascending=False, pct=True) * 100.0

    # Compute per-feature z-scores from the fitted StandardScaler for explainability
    scaler: StandardScaler = pipeline.named_steps["scaler"]
    means = scaler.mean_
    scales = np.where(scaler.scale_ == 0, 1.0, scaler.scale_)

    flagged_records: list[dict[str, Any]] = []
    anomaly_indices = [int(i) for i in np.where(predictions == -1)[0]]

    # Sort flagged records by most negative decision_score first
    anomaly_indices.sort(key=lambda idx: float(decision_scores[idx]))

    for row_pos in anomaly_indices[:250]:
        z_scores = (preprocessed[row_pos] - means) / scales
        # Top contributing features by absolute z-score
        contrib_order = sorted(
            range(len(columns)), key=lambda c_idx: abs(float(z_scores[c_idx])), reverse=True
        )
        top_contributors = []
        for c_idx in contrib_order[:3]:
            col_name = columns[c_idx]
            raw_val = numeric_df.iloc[row_pos][col_name]
            z = float(z_scores[c_idx])
            direction = "above" if z >= 0 else "below"
            top_contributors.append(
                {
                    "column": col_name,
                    "value": None if pd.isna(raw_val) else round(float(raw_val), 6),
                    "z_score": round(z, 3),
                    "reason": f"'{col_name}' is {abs(z):.2f} std dev {direction} dataset mean",
                }
            )

        explanation_parts = [c["reason"] for c in top_contributors]
        flagged_records.append(
            {
                "row_index": int(df.index[row_pos]),
                "anomaly_score": round(float(decision_scores[row_pos]), 6),
                "severity_percentile": round(float(ranks.iloc[row_pos]), 2),
                "values": {
                    col: (
                        None
                        if pd.isna(numeric_df.iloc[row_pos][col])
                        else round(float(numeric_df.iloc[row_pos][col]), 6)
                    )
                    for col in columns
                },
                "top_contributors": top_contributors,
                "explanation": "; ".join(explanation_parts),
            }
        )

    model_config = {
        "algorithm": "IsolationForest",
        "model_version": ANOMALY_MODEL_VERSION,
        "scikit_learn_version": sklearn.__version__,
        "preprocessing": ["SimpleImputer(strategy='median')", "StandardScaler()"],
        "selected_columns": columns,
        "contamination": contamination,
        "n_estimators": n_estimators,
        "random_state": random_state,
    }

    summary = {
        "total_rows_evaluated": int(len(numeric_df)),
        "flagged_anomaly_count": len(anomaly_indices),
        "flagged_percentage": round((len(anomaly_indices) / len(numeric_df)) * 100, 2),
        "score_interpretation": (
            "IsolationForest decision_function scores: negative values indicate statistical outliers "
            "(lower = stronger isolation / more unusual); severity_percentile near 100 indicates top-ranked anomalies."
        ),
        "caution_note": (
            "Anomalies represent statistically unusual records based on the selected columns. "
            "An anomaly is NOT automatically an error—verify domain context before altering records."
        ),
        "model_config": model_config,
    }

    return {
        "summary": summary,
        "details": {
            "model_config": model_config,
            "flagged_records": flagged_records,
            "all_anomaly_row_indices": anomaly_indices[:500],
        },
    }
