"""Phase 5 tests: reviewable cleaning approval, immutable versioning, and formula-injection-safe exports."""

import io

import openpyxl
from fastapi.testclient import TestClient

from tests.conftest import register_and_login


def test_cleaning_approval_creates_new_version_without_mutating_raw(client: TestClient):
    auth = register_and_login(client, email="cleaner@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    csv_data = (
        b"name,email,age,joined\n"
        b" Alice ,ALICE@EXAMPLE.COM,30,2026/01/05\n"
        b" Alice ,ALICE@EXAMPLE.COM,30,2026/01/05\n"
        b"Bob,bob@example.com,,2026-01-06\n"
        b"Carol,carol@example.com,28,01-07-2026\n"
        b"Dave,dave@example.com,32,2026-01-08\n"
        b"Eve,eve@example.com,29,2026-01-09\n"
        b"Frank,frank@example.com,31,2026-01-10\n"
    )

    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("dirty.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]
    v1_id = up.json()["latest_version"]["id"]

    # Cannot apply without approved suggestions
    apply_empty = client.post(
        f"/api/v1/datasets/{ds_id}/cleaning/apply",
        headers=headers,
        json={},
    )
    assert apply_empty.status_code == 400

    # Generate recommendations
    recs = client.post(
        f"/api/v1/datasets/{ds_id}/cleaning/recommendations",
        headers=headers,
    )
    assert recs.status_code == 200, recs.text
    suggestions = recs.json()
    assert len(suggestions) >= 3

    # Approve trim_whitespace and drop_exact_duplicates; reject others
    for s in suggestions:
        decision = (
            "approved"
            if s["action_type"] in {"trim_whitespace", "drop_exact_duplicates", "normalize_case", "impute_median"}
            else "rejected"
        )
        rv = client.post(
            f"/api/v1/datasets/{ds_id}/cleaning/suggestions/{s['id']}/review",
            headers=headers,
            json={"decision": decision},
        )
        assert rv.status_code == 200

    # Apply approved suggestions -> creates v2
    applied = client.post(
        f"/api/v1/datasets/{ds_id}/cleaning/apply",
        headers=headers,
        json={},
    )
    assert applied.status_code == 201, applied.text
    v2 = applied.json()
    assert v2["version_number"] == 2
    assert v2["source_type"] == "cleaned"
    assert v2["parent_version_id"] == v1_id
    assert v2["row_count"] == 6  # 1 exact duplicate removed

    # Original v1 preview remains completely unchanged (7 rows, untrimmed)
    v1_prev = client.get(f"/api/v1/datasets/{ds_id}/preview?version_id={v1_id}").json()
    assert v1_prev["total_rows"] == 7
    assert v1_prev["rows"][0]["name"] == " Alice "

    # v2 preview shows cleaned values
    v2_prev = client.get(f"/api/v1/datasets/{ds_id}/preview?version_id={v2['id']}").json()
    assert v2_prev["total_rows"] == 6
    assert v2_prev["rows"][0]["name"] == "Alice"
    assert v2_prev["rows"][0]["email"] == "alice@example.com"


def test_formula_injection_protection_on_csv_and_xlsx_exports(client: TestClient):
    auth = register_and_login(client, email="exporter@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    csv_data = (
        b"user_input,notes\n"
        b'"=CMD()","safe"\n'
        b'"+SUM(1,2)","@HYPERLINK(""http://evil.example"")"\n'
        b'"-1+1"," =leading_space"\n'
    )

    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("formula.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    ds_id = up.json()["id"]

    # CSV export neutralizes formula triggers
    csv_exp = client.get(f"/api/v1/datasets/{ds_id}/export?format=csv")
    assert csv_exp.status_code == 200
    text = csv_exp.text
    assert "'=CMD()" in text
    assert "'+SUM(1,2)" in text
    assert "'@HYPERLINK" in text
    assert "'-1+1" in text
    assert "' =leading_space" in text

    # XLSX export neutralizes formula triggers
    xlsx_exp = client.get(f"/api/v1/datasets/{ds_id}/export?format=xlsx")
    assert xlsx_exp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_exp.content), data_only=False)
    ws = wb.active
    vals = [cell.value for row in ws.iter_rows(min_row=2) for cell in row]
    assert all(isinstance(v, str) and v.startswith("'") for v in vals if v != "safe")

    # Report bundle export (JSON + XLSX)
    rep_json = client.get(f"/api/v1/datasets/{ds_id}/reports/export?format=json")
    assert rep_json.status_code == 200
    assert "profiling" in rep_json.json()["reports"]

    rep_xlsx = client.get(f"/api/v1/datasets/{ds_id}/reports/export?format=xlsx")
    assert rep_xlsx.status_code == 200
