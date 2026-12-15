"""Phase 4 tests: Isolation Forest anomaly detection and statistical data drift monitoring."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_isolation_forest_anomaly_detection_with_missing_values(client: TestClient):
    auth = register_and_login(client, email="ml_analyst@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    rows = ["id,salary,hours,dept"]
    for i in range(1, 26):
        salary = 70000 + (i % 5) * 2000
        hours = 40 + (i % 3)
        if i == 5:
            # Missing salary handled explicitly by SimpleImputer
            rows.append(f"{i},,{hours},eng")
        elif i == 25:
            # Multivariate anomaly
            rows.append(f"{i},950000,95,eng")
        else:
            rows.append(f"{i},{salary},{hours},eng")

    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("workforce.csv", "\n".join(rows).encode("utf-8"), "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Non-numeric column rejected cleanly
    bad = client.post(
        f"/api/v1/datasets/{ds_id}/analyze/anomalies",
        headers=headers,
        json={"columns": ["dept"], "contamination": 0.05},
    )
    assert bad.status_code == 422

    # Run Isolation Forest on salary + hours
    run = client.post(
        f"/api/v1/datasets/{ds_id}/analyze/anomalies",
        headers=headers,
        json={"columns": ["salary", "hours"], "contamination": 0.08, "n_estimators": 100},
    )
    assert run.status_code == 200, run.text

    report = client.get(f"/api/v1/datasets/{ds_id}/anomalies").json()
    summary = report["summary"]
    assert summary["total_rows_evaluated"] == 25
    assert summary["flagged_anomaly_count"] >= 1
    assert "NOT automatically an error" in summary["caution_note"]
    assert summary["model_config"]["algorithm"] == "IsolationForest"
    assert "SimpleImputer" in summary["model_config"]["preprocessing"][0]

    flagged = report["details"]["flagged_records"]
    flagged_indices = [r["row_index"] for r in flagged]
    # Row index 24 (id=25) should be flagged with explanation
    assert 24 in flagged_indices
    top_flag = flagged[0]
    assert len(top_flag["top_contributors"]) >= 1
    assert "std dev" in top_flag["explanation"]


def test_data_drift_monitoring_requires_valid_reference(client: TestClient):
    auth = register_and_login(client, email="drift@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    ref_rows = ["amount,region,status"]
    tgt_rows = ["amount,region,status"]
    for i in range(40):
        ref_rows.append(f"{100 + (i % 10) * 5},NA,active")
        # Target shifts amount dramatically, introduces new region 'LATAM', and adds missingness
        miss_amt = "" if i % 4 == 0 else str(500 + (i % 10) * 20)
        reg = "LATAM" if i % 2 == 0 else "EU"
        tgt_rows.append(f"{miss_amt},{reg},active")

    ref_up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("ref.csv", "\n".join(ref_rows).encode("utf-8"), "text/csv")},
    )
    tgt_up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("tgt.csv", "\n".join(tgt_rows).encode("utf-8"), "text/csv")},
    )
    ref_id = ref_up.json()["id"]
    tgt_id = tgt_up.json()["id"]

    # Self-comparison rejected
    self_cmp = client.post(
        f"/api/v1/datasets/{tgt_id}/drift/compare",
        headers=headers,
        json={"reference_dataset_id": tgt_id},
    )
    assert self_cmp.status_code == 400

    # Valid comparison detects numerical, categorical, and missingness drift
    cmp = client.post(
        f"/api/v1/datasets/{tgt_id}/drift/compare",
        headers=headers,
        json={"reference_dataset_id": ref_id, "psi_threshold": 0.2, "ks_alpha": 0.05},
    )
    assert cmp.status_code == 201, cmp.text
    report = cmp.json()
    assert report["overall_drift_detected"] is True
    assert report["drifted_column_count"] >= 2

    cols = {c["column"]: c for c in report["column_results"]}
    assert cols["amount"]["drift_detected"] is True
    assert cols["amount"]["metrics"]["ks_p_value"] < 0.05
    assert cols["amount"]["missing_rate_delta"] >= 0.2
    assert cols["region"]["drift_detected"] is True
    assert "LATAM" in cols["region"]["metrics"]["new_categories"]
    assert cols["status"]["drift_detected"] is False

    # Historical drift reports listed
    hist = client.get(f"/api/v1/datasets/{tgt_id}/drift")
    assert hist.status_code == 200
    assert len(hist.json()) == 1
