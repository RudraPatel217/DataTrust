"""Phase 3 tests: validation rules, quality scoring, duplicate detection, background jobs."""

import time

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_validation_rules_and_quality_scoring(client: TestClient):
    auth = register_and_login(client, email="qa_scorer@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    csv_data = (
        b"order_id,email,min_price,max_price,country\n"
        b"101,alice@example.com,10,50,US\n"
        b"102,invalid-email,60,40,CA\n"
        b"103, bob@example.com ,20,30,XX\n"
        b"104,,15,25,US\n"
    )

    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("orders.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Create range and cross-column rules
    r1 = client.post(
        f"/api/v1/datasets/{ds_id}/validation-rules",
        headers=headers,
        json={
            "name": "Min <= Max Price",
            "rule_type": "cross_column",
            "severity": "error",
            "config": {"left_column": "min_price", "right_column": "max_price", "operator": "lte"},
        },
    )
    assert r1.status_code == 201

    r2 = client.post(
        f"/api/v1/datasets/{ds_id}/validation-rules",
        headers=headers,
        json={
            "name": "Email format check",
            "rule_type": "email",
            "column_name": "email",
            "severity": "error",
        },
    )
    assert r2.status_code == 201

    # Run quality analysis WITHOUT accuracy reference rule
    job_resp = client.post(
        f"/api/v1/datasets/{ds_id}/analyze/quality",
        headers=headers,
        json={"run_async": False},
    )
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "completed"

    q_resp = client.get(f"/api/v1/datasets/{ds_id}/quality")
    assert q_resp.status_code == 200
    q = q_resp.json()
    assert 0 <= q["overall_score"] < 100
    assert q["dimension_scores"]["accuracy"] is None
    assert q["dimension_scores"]["accuracy_verifiable"] is False

    # Issues explain which rule flagged each problem
    issues_resp = client.get(f"/api/v1/datasets/{ds_id}/issues")
    assert issues_resp.status_code == 200
    explanations = [i["explanation"] for i in issues_resp.json()["items"]]
    assert any("Min <= Max Price" in e for e in explanations)
    assert any("Email format check" in e for e in explanations)

    # Now add an independently verifiable accuracy_reference rule
    r3 = client.post(
        f"/api/v1/datasets/{ds_id}/validation-rules",
        headers=headers,
        json={
            "name": "ISO Country Verification",
            "rule_type": "accuracy_reference",
            "column_name": "country",
            "severity": "error",
            "config": {"verified_values": ["US", "CA", "GB"]},
        },
    )
    assert r3.status_code == 201

    client.post(
        f"/api/v1/datasets/{ds_id}/analyze/quality",
        headers=headers,
        json={"weights": {"completeness": 0.2, "validity": 0.3, "uniqueness": 0.2, "consistency": 0.1, "accuracy": 0.2}},
    )
    q2 = client.get(f"/api/v1/datasets/{ds_id}/quality").json()
    assert q2["dimension_scores"]["accuracy_verifiable"] is True
    assert q2["dimension_scores"]["accuracy"] is not None
    assert q2["dimension_scores"]["accuracy"] < 100.0


def test_duplicate_detection_normalized_and_fuzzy_async(client: TestClient):
    auth = register_and_login(client, email="dups@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    csv_data = (
        b"customer_name,city\n"
        b"Alice Johnson,New York\n"
        b" alice   johnson ,new york\n"
        b"Alice Johnsson,New York\n"
        b"Bob Smith,Chicago\n"
    )

    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("customers.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # Trigger async duplicate detection with fuzzy matching enabled
    job = client.post(
        f"/api/v1/datasets/{ds_id}/analyze/duplicates",
        headers=headers,
        json={
            "columns": ["customer_name", "city"],
            "trim_whitespace": True,
            "case_insensitive": True,
            "enable_fuzzy": True,
            "fuzzy_threshold": 0.85,
            "run_async": True,
        },
    )
    assert job.status_code == 200
    job_id = job.json()["id"]

    # Poll job status until completion
    for _ in range(30):
        st = client.get(f"/api/v1/jobs/{job_id}").json()
        if st["status"] in {"completed", "failed"}:
            break
        time.sleep(0.1)
    assert st["status"] == "completed"

    dup_report = client.get(f"/api/v1/datasets/{ds_id}/duplicates").json()
    assert dup_report["summary"]["normalized_duplicate_groups"] == 1
    assert dup_report["summary"]["fuzzy_candidate_pairs"] >= 1
    # Verify dataset still has all 4 original rows (never auto-merged/deleted)
    preview = client.get(f"/api/v1/datasets/{ds_id}/preview").json()
    assert preview["total_rows"] == 4
