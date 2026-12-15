"""Statistical data drift monitoring between a valid reference dataset and a target dataset."""

from typing import Any

import numpy as np
import pandas as pd
from scipy.spatial.distance import jensenshannon
from scipy.stats import ks_2samp, wasserstein_distance


def _compute_psi(ref: np.ndarray, target: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index using reference quantile edges."""
    if len(ref) == 0 or len(target) == 0:
        return 0.0
    quantiles = np.linspace(0, 100, bins + 1)
    edges = np.unique(np.percentile(ref, quantiles))
    if len(edges) < 2:
        return 0.0
    edges[0] = -np.inf
    edges[-1] = np.inf

    ref_counts, _ = np.histogram(ref, bins=edges)
    tgt_counts, _ = np.histogram(target, bins=edges)

    eps = 1e-4
    ref_pct = np.clip(ref_counts / max(len(ref), 1), eps, None)
    tgt_pct = np.clip(tgt_counts / max(len(target), 1), eps, None)
    ref_pct = ref_pct / ref_pct.sum()
    tgt_pct = tgt_pct / tgt_pct.sum()
    return float(np.sum((tgt_pct - ref_pct) * np.log(tgt_pct / ref_pct)))


def compute_drift(
    ref_df: pd.DataFrame,
    target_df: pd.DataFrame,
    *,
    psi_threshold: float = 0.2,
    ks_alpha: float = 0.05,
    missing_delta_threshold: float = 0.05,
    categorical_js_threshold: float = 0.15,
) -> dict[str, Any]:
    """Compare reference and target DataFrames across schema, missingness, and distributions."""
    ref_cols = set(ref_df.columns)
    tgt_cols = set(target_df.columns)
    common_cols = [c for c in ref_df.columns if c in tgt_cols]
    added_cols = sorted(list(tgt_cols - ref_cols))
    removed_cols = sorted(list(ref_cols - tgt_cols))

    column_results: list[dict[str, Any]] = []
    drifted_columns: list[str] = []

    for col in common_cols:
        ref_s = ref_df[col]
        tgt_s = target_df[col]

        ref_missing = float(ref_s.isna().mean()) if len(ref_s) > 0 else 0.0
        tgt_missing = float(tgt_s.isna().mean()) if len(tgt_s) > 0 else 0.0
        missing_delta = abs(tgt_missing - ref_missing)
        missing_drifted = missing_delta >= missing_delta_threshold

        ref_num = pd.to_numeric(ref_s, errors="coerce").dropna()
        tgt_num = pd.to_numeric(tgt_s, errors="coerce").dropna()
        is_numeric = (
            len(ref_num) >= 5
            and len(tgt_num) >= 5
            and (len(ref_num) / max(ref_s.notna().sum(), 1)) >= 0.8
            and (len(tgt_num) / max(tgt_s.notna().sum(), 1)) >= 0.8
        )

        reasons: list[str] = []
        if missing_drifted:
            reasons.append(
                f"Missing rate shifted from {ref_missing:.1%} to {tgt_missing:.1%} (delta {missing_delta:.1%} >= {missing_delta_threshold:.1%})"
            )

        if is_numeric:
            ref_arr = ref_num.to_numpy(dtype=float)
            tgt_arr = tgt_num.to_numpy(dtype=float)
            ks_res = ks_2samp(ref_arr, tgt_arr)
            ks_stat = float(ks_res.statistic)
            ks_p = float(ks_res.pvalue)
            psi = _compute_psi(ref_arr, tgt_arr)
            w_dist = float(wasserstein_distance(ref_arr, tgt_arr))

            dist_drifted = (psi >= psi_threshold) or (ks_p < ks_alpha)
            if psi >= psi_threshold:
                reasons.append(f"PSI={psi:.3f} exceeds threshold {psi_threshold:.3f}")
            if ks_p < ks_alpha:
                reasons.append(f"KS test p-value={ks_p:.4g} < alpha={ks_alpha}")

            drifted = dist_drifted or missing_drifted
            if drifted:
                drifted_columns.append(col)

            column_results.append(
                {
                    "column": col,
                    "column_type": "numerical",
                    "drift_detected": drifted,
                    "ref_missing_rate": round(ref_missing, 4),
                    "target_missing_rate": round(tgt_missing, 4),
                    "missing_rate_delta": round(missing_delta, 4),
                    "metrics": {
                        "ks_statistic": round(ks_stat, 4),
                        "ks_p_value": round(ks_p, 6),
                        "psi": round(psi, 4),
                        "wasserstein_distance": round(w_dist, 4),
                        "ref_mean": round(float(np.mean(ref_arr)), 4),
                        "target_mean": round(float(np.mean(tgt_arr)), 4),
                        "ref_std": round(float(np.std(ref_arr)), 4),
                        "target_std": round(float(np.std(tgt_arr)), 4),
                    },
                    "explanation": "; ".join(reasons) if reasons else "No statistically significant distribution or missingness drift detected.",
                }
            )
        else:
            ref_cat = ref_s.dropna().astype(str).str.strip()
            tgt_cat = tgt_s.dropna().astype(str).str.strip()
            ref_vc = ref_cat.value_counts(normalize=True)
            tgt_vc = tgt_cat.value_counts(normalize=True)
            all_cats = sorted(set(ref_vc.index).union(set(tgt_vc.index)))
            if all_cats and len(ref_cat) > 0 and len(tgt_cat) > 0:
                p = np.array([ref_vc.get(c, 0.0) for c in all_cats], dtype=float)
                q = np.array([tgt_vc.get(c, 0.0) for c in all_cats], dtype=float)
                js_div = float(jensenshannon(p, q, base=2.0))
                if np.isnan(js_div):
                    js_div = 0.0
                max_share_delta = float(np.max(np.abs(p - q)))
            else:
                js_div = 1.0 if (len(ref_cat) > 0) != (len(tgt_cat) > 0) else 0.0
                max_share_delta = 1.0 if js_div == 1.0 else 0.0

            new_cats = sorted(list(set(tgt_vc.index) - set(ref_vc.index)))[:10]
            dropped_cats = sorted(list(set(ref_vc.index) - set(tgt_vc.index)))[:10]
            cat_drifted = js_div >= categorical_js_threshold
            if cat_drifted:
                reasons.append(
                    f"Jensen-Shannon distance={js_div:.3f} >= {categorical_js_threshold:.3f}"
                )
            if new_cats:
                reasons.append(f"New categories observed: {', '.join(new_cats[:5])}")

            drifted = cat_drifted or missing_drifted
            if drifted:
                drifted_columns.append(col)

            column_results.append(
                {
                    "column": col,
                    "column_type": "categorical",
                    "drift_detected": drifted,
                    "ref_missing_rate": round(ref_missing, 4),
                    "target_missing_rate": round(tgt_missing, 4),
                    "missing_rate_delta": round(missing_delta, 4),
                    "metrics": {
                        "js_distance": round(js_div, 4),
                        "max_category_share_delta": round(max_share_delta, 4),
                        "ref_unique_count": int(len(ref_vc)),
                        "target_unique_count": int(len(tgt_vc)),
                        "new_categories": new_cats,
                        "missing_categories": dropped_cats,
                    },
                    "explanation": "; ".join(reasons) if reasons else "Categorical proportions and missingness remain stable.",
                }
            )

    overall_drift = len(drifted_columns) > 0 or len(added_cols) > 0 or len(removed_cols) > 0
    return {
        "overall_drift_detected": overall_drift,
        "drifted_column_count": len(drifted_columns),
        "thresholds": {
            "psi_threshold": psi_threshold,
            "ks_alpha": ks_alpha,
            "missing_delta_threshold": missing_delta_threshold,
            "categorical_js_threshold": categorical_js_threshold,
        },
        "column_results": column_results,
        "summary": {
            "reference_rows": int(len(ref_df)),
            "target_rows": int(len(target_df)),
            "common_columns_evaluated": len(common_cols),
            "drifted_columns": drifted_columns,
            "schema_added_columns": added_cols,
            "schema_removed_columns": removed_cols,
            "interpretation": (
                f"Detected drift in {len(drifted_columns)} common column(s)"
                + (f", plus {len(added_cols)} added / {len(removed_cols)} removed column(s)." if (added_cols or removed_cols) else ".")
                if overall_drift
                else "No significant statistical or schema drift detected against the reference dataset."
            ),
        },
    }
