"""Phase 2 profiling tests: missing counts, types, distributions, duplicates, outliers."""

from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_automated_profiling_metrics(client: TestClient):
    auth = register_and_login(client, email="profiler@example.com")
    csv_data = (
        b"id,email,age,signup_date,tier\n"
        b"1,alice@example.com,28,2026-01-05,gold\n"
        b"2,bob@example.com,34,2026-01-06,silver\n"
        b"3,bad-email,31,2026-01-07,gold\n"
        b"4,carol@example.com,,2026-01-08,bronze\n"
        b"5,dave@example.com,29,2026-01-09,gold\n"
        b"6,eve@example.com,30,2026-01-10,gold\n"
        b"7,frank@example.com,32,2026-01-11,silver\n"
        b"8,grace@example.com,27,2026-01-12,gold\n"
        b"9,heidi@example.com,220,2026-01-13,gold\n"
        b"1,alice@example.com,28,2026-01-05,gold\n"
    )

    upload = client.post(
        "/api/v1/datasets/upload",
        headers={"X-CSRF-Token": auth["csrf_token"]},
        files={"file": ("users.csv", csv_data, "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    ds_id = upload.json()["id"]

    prof_resp = client.get(f"/api/v1/datasets/{ds_id}/profiling")
    assert prof_resp.status_code == 200, prof_resp.text
    prof = prof_resp.json()
    summary = prof["summary"]
    assert summary["row_count"] == 10
    assert summary["column_count"] == 5
    assert summary["missing_cells"] == 1
    assert summary["exact_duplicate_rows"] == 1
    assert summary["columns_with_outliers"] >= 1

    cols = {c["name"]: c for c in prof["details"]["columns"]}
    assert cols["email"]["semantic_type"] == "email"
    assert cols["email"]["statistics"]["invalid_format_count"] == 1
    assert cols["age"]["missing_count"] == 1
    assert cols["age"]["statistics"]["iqr_outlier_count"] == 1
    assert cols["age"]["statistics"]["max"] == 220.0
    assert cols["tier"]["semantic_type"] == "categorical"
