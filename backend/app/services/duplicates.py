"""Exact, normalized, and fuzzy duplicate detection without automatic merging or deletion."""

import re
from collections import defaultdict
from typing import Any

import pandas as pd
from rapidfuzz import fuzz

PUNCT_RE = re.compile(r"[^\w\s]")


def _normalize_cell(
    val: Any,
    *,
    trim_whitespace: bool,
    case_insensitive: bool,
    strip_punctuation: bool,
) -> str:
    if pd.isna(val):
        return "__NULL__"
    s = str(val)
    if trim_whitespace:
        s = " ".join(s.split())
    if case_insensitive:
        s = s.lower()
    if strip_punctuation:
        s = PUNCT_RE.sub("", s)
    return s


def detect_duplicates(
    df: pd.DataFrame,
    *,
    columns: list[str] | None = None,
    trim_whitespace: bool = True,
    case_insensitive: bool = True,
    strip_punctuation: bool = False,
    enable_fuzzy: bool = False,
    fuzzy_threshold: float = 0.88,
) -> dict[str, Any]:
    """Detect exact, normalized-subset, and optional fuzzy duplicate clusters."""
    target_cols = [c for c in (columns or list(df.columns)) if c in df.columns]
    if not target_cols:
        target_cols = list(df.columns)

    row_count = int(len(df))
    if row_count == 0:
        return {
            "summary": {
                "total_rows": 0,
                "columns_evaluated": target_cols,
                "exact_duplicate_groups": 0,
                "exact_duplicate_rows": 0,
                "normalized_duplicate_groups": 0,
                "fuzzy_candidate_pairs": 0,
                "note": "No rows to evaluate.",
            },
            "details": {"groups": [], "fuzzy_pairs": []},
        }

    # 1. Exact duplicate rows across full record
    exact_mask = df.duplicated(keep=False)
    exact_indices = [int(i) for i in df.index[exact_mask].tolist()]
    exact_dup_extra_rows = int(df.duplicated(keep="first").sum())

    # 2. Normalized key grouping across target_cols
    key_buckets: dict[tuple[str, ...], list[int]] = defaultdict(list)
    normalized_strings: list[str] = []
    for idx, row in df[target_cols].iterrows():
        norm_tuple = tuple(
            _normalize_cell(
                row[c],
                trim_whitespace=trim_whitespace,
                case_insensitive=case_insensitive,
                strip_punctuation=strip_punctuation,
            )
            for c in target_cols
        )
        key_buckets[norm_tuple].append(int(idx))
        normalized_strings.append(" | ".join(norm_tuple))

    groups: list[dict[str, Any]] = []
    flagged_normalized_rows = 0
    for norm_key, indices in key_buckets.items():
        if len(indices) > 1:
            flagged_normalized_rows += len(indices) - 1
            is_strict_exact = df.iloc[indices][target_cols].drop_duplicates().shape[0] == 1
            reason = (
                "exact_match"
                if is_strict_exact
                else "normalized_match_after_whitespace_or_case_normalization"
            )
            groups.append(
                {
                    "row_indices": indices[:200],
                    "record_count": len(indices),
                    "matching_reason": reason,
                    "confidence": 1.0,
                    "columns": target_cols,
                    "sample_key": list(norm_key),
                }
            )

    # 3. Optional fuzzy matching using blocking by prefix + rapidfuzz token_sort_ratio
    fuzzy_pairs: list[dict[str, Any]] = []
    fuzzy_truncated = False
    if enable_fuzzy and row_count > 1:
        max_rows_for_fuzzy = 2000
        eval_limit = min(row_count, max_rows_for_fuzzy)
        if row_count > max_rows_for_fuzzy:
            fuzzy_truncated = True

        # Group by exact normalized string first so we only compare distinct normalized records
        distinct_reps: list[tuple[int, str]] = []
        seen_norm: set[str] = set()
        for i in range(eval_limit):
            s = normalized_strings[i]
            if s not in seen_norm and s.replace("__NULL__", "").replace("|", "").strip():
                seen_norm.add(s)
                distinct_reps.append((i, s))

        # Block by first 2 alphanumeric characters to keep fuzzy matching fast
        blocks: dict[str, list[tuple[int, str]]] = defaultdict(list)
        for idx, s in distinct_reps:
            alnum = "".join(ch for ch in s if ch.isalnum())
            prefix = alnum[:2] if len(alnum) >= 2 else alnum
            blocks[prefix].append((idx, s))

        seen_pairs: set[tuple[int, int]] = set()
        threshold_pct = fuzzy_threshold * 100.0
        for bucket in blocks.values():
            if len(bucket) < 2:
                continue
            for i in range(len(bucket)):
                idx_a, str_a = bucket[i]
                for j in range(i + 1, min(len(bucket), i + 100)):
                    idx_b, str_b = bucket[j]
                    pair_key = (min(idx_a, idx_b), max(idx_a, idx_b))
                    if pair_key in seen_pairs:
                        continue
                    score = fuzz.token_sort_ratio(str_a, str_b)
                    if score >= threshold_pct:
                        seen_pairs.add(pair_key)
                        fuzzy_pairs.append(
                            {
                                "row_index_a": idx_a,
                                "row_index_b": idx_b,
                                "confidence": round(score / 100.0, 4),
                                "matching_reason": f"fuzzy_token_similarity ({score:.1f}% >= {threshold_pct:.1f}%)",
                                "columns": target_cols,
                                "value_a": str_a[:200],
                                "value_b": str_b[:200],
                            }
                        )
                        if len(fuzzy_pairs) >= 250:
                            break
                if len(fuzzy_pairs) >= 250:
                    break
            if len(fuzzy_pairs) >= 250:
                break

    return {
        "summary": {
            "total_rows": row_count,
            "columns_evaluated": target_cols,
            "normalization": {
                "trim_whitespace": trim_whitespace,
                "case_insensitive": case_insensitive,
                "strip_punctuation": strip_punctuation,
            },
            "exact_duplicate_extra_rows": exact_dup_extra_rows,
            "exact_duplicate_involved_rows": len(exact_indices),
            "normalized_duplicate_groups": len(groups),
            "normalized_duplicate_extra_rows": flagged_normalized_rows,
            "fuzzy_enabled": enable_fuzzy,
            "fuzzy_candidate_pairs": len(fuzzy_pairs),
            "fuzzy_truncated": fuzzy_truncated,
            "note": "Records are flagged for human review; no rows are automatically merged or deleted.",
        },
        "details": {
            "groups": groups[:200],
            "fuzzy_pairs": fuzzy_pairs,
        },
    }
