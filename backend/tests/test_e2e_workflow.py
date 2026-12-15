"""Phase 7 end-to-end workflow test covering the full DataTrust user lifecycle."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_full_end_to_end_datatrust_workflow(client: TestClient):
    # 1. Register & authenticate
    auth = register_and_login(client, email="e2e@example.com", password="E2EStrongPass!2026")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    # 2. Upload baseline dataset v1
    baseline_csv = (
        b"customer_id,email,spend,tenure_months,segment\n"
        b"1,alice@example.com,120.0,12,enterprise\n"
        b"2,bob@example.com,135.0,14,enterprise\n"
        b"3,carol@example.com,110.0,10,growth\n"
        b"4,dave@example.com,140.0,16,enterprise\n"
        b"5,eve@example.com,125.0,11,growth\n"
        b"6,frank@example.com,130.0,13,enterprise\n"
        b"7,gina@example.com,128.0,12,enterprise\n"
        b"8,hank@example.com,118.0,11,growth\n"
        b"9,ivy@example.com,132.0,15,enterprise\n"
        b"10,jack@example.com,122.0,12,growth\n"
    )
    up_ref = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("baseline.csv", baseline_csv, "text/csv")},
        data={"name": "Baseline Cohort"},
    )
    assert up_ref.status_code == 201
    ref_id = up_ref.json()["id"]

    # 3. Upload new dataset with quality, duplicate, anomaly, and drift signals
    target_csv = (
        b"customer_id,email,spend,tenure_months,segment\n"
        b"10, alice@example.com ,480.0,2,enterprise\n"
        b"10, alice@example.com ,480.0,2,enterprise\n"
        b"11,BAD-EMAIL,510.0,3,starter\n"
        b"12,carol@example.com,,1,starter\n"
        b"13,dave@example.com,495.0,2,starter\n"
        b"14,eve@example.com,520.0,3,starter\n"
        b"15,frank@example.com,505.0,2,starter\n"
        b"16,gina@example.com,490.0,2,starter\n"
        b"17,hank@example.com,515.0,3,starter\n"
        b"18,ivy@example.com,500.0,2,starter\n"
        b"19,jack@example.com,485.0,2,starter\n"
        b"20,grace@example.com,9900.0,45,starter\n"
    )
    up_tgt = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("current.csv", target_csv, "text/csv")},
        data={"name": "Current Cohort"},
    )
    assert up_tgt.status_code == 201
    tgt_id = up_tgt.json()["id"]
    v1_id = up_tgt.json()["latest_version"]["id"]

    # 4. Profiling
    prof = client.get(f"/api/v1/datasets/{tgt_id}/profiling")
    assert prof.status_code == 200
    assert prof.json()["summary"]["exact_duplicate_rows"] == 1

    # 5. Validation rules + quality scoring
    assert (
        client.post(
            f"/api/v1/datasets/{tgt_id}/validation-rules",
            headers=headers,
            json={"name": "Spend positive", "rule_type": "range", "column_name": "spend", "severity": "error", "config": {"min": 0}},
        ).status_code
        == 201
    )
    assert (
        client.post(f"/api/v1/datasets/{tgt_id}/analyze/quality", headers=headers, json={}).status_code
        == 200
    )
    qual = client.get(f"/api/v1/datasets/{tgt_id}/quality").json()
    assert 0 < qual["overall_score"] < 100

    # 6. Duplicate detection
    assert (
        client.post(
            f"/api/v1/datasets/{tgt_id}/analyze/duplicates",
            headers=headers,
            json={"trim_whitespace": True, "case_insensitive": True},
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/datasets/{tgt_id}/duplicates").json()["summary"]["exact_duplicate_extra_rows"] == 1

    # 7. Isolation Forest anomaly detection
    assert (
        client.post(
            f"/api/v1/datasets/{tgt_id}/analyze/anomalies",
            headers=headers,
            json={"columns": ["spend", "tenure_months"], "contamination": 0.15},
        ).status_code
        == 200
    )
    anom = client.get(f"/api/v1/datasets/{tgt_id}/anomalies").json()
    assert anom["summary"]["flagged_anomaly_count"] >= 1

    # 8. Data drift monitoring vs baseline
    drift = client.post(
        f"/api/v1/datasets/{tgt_id}/drift/compare",
        headers=headers,
        json={"reference_dataset_id": ref_id},
    )
    assert drift.status_code == 201
    assert drift.json()["overall_drift_detected"] is True

    # 9. Cleaning suggestions -> approve -> apply -> v2
    recs = client.post(f"/api/v1/datasets/{tgt_id}/cleaning/recommendations", headers=headers).json()
    for s in recs:
        if s["action_type"] != "flag_for_review":
            client.post(
                f"/api/v1/datasets/{tgt_id}/cleaning/suggestions/{s['id']}/review",
                headers=headers,
                json={"decision": "approved"},
            )
    v2 = client.post(f"/api/v1/datasets/{tgt_id}/cleaning/apply", headers=headers, json={})
    assert v2.status_code == 201
    assert v2.json()["version_number"] == 2
    assert v2.json()["parent_version_id"] == v1_id

    # 10. Export cleaned v2 & report bundle
    exp_csv = client.get(f"/api/v1/datasets/{tgt_id}/export?format=csv&version_id={v2.json()['id']}")
    assert exp_csv.status_code == 200
    exp_rep = client.get(f"/api/v1/datasets/{tgt_id}/reports/export?format=json&version_id={v1_id}")
    assert exp_rep.status_code == 200

    # 11. Logout invalidates session
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get(f"/api/v1/datasets/{tgt_id}").status_code == 401
