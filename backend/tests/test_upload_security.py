"""Phase 2 security tests: file validation, zip bombs, macro rejection, path traversal, isolation."""

import io
import os
import zipfile

import openpyxl
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import register_and_login


def _make_valid_xlsx_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["id", "email", "amount"])
    ws.append([1, "a@example.com", 100.5])
    ws.append([2, "b@example.com", 250.0])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_csv_and_xlsx_upload_preview_and_delete(client: TestClient, test_env):
    _, _, storage_dir = test_env
    auth = register_and_login(client, email="uploader@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    csv_content = b"id,name,score\n1,Alice,95.5\n2,Bob,88.0\n"
    resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("../../evil\\..\\customers.csv", csv_content, "text/csv")},
        data={"name": "Customers", "retention_days": "30"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "Customers"
    assert body["original_filename"] == "customers.csv"
    assert body["latest_version"]["row_count"] == 2
    assert body["latest_version"]["column_count"] == 3

    # Verify stored file uses server-generated UUID path inside storage_dir
    stored_files = list(storage_dir.rglob("*.csv"))
    assert len(stored_files) == 1
    assert "evil" not in str(stored_files[0])
    assert "customers" not in str(stored_files[0])

    # Preview pagination
    ds_id = body["id"]
    prev = client.get(f"/api/v1/datasets/{ds_id}/preview?page=1&page_size=1")
    assert prev.status_code == 200
    assert len(prev.json()["rows"]) == 1
    assert prev.json()["total_rows"] == 2

    # Valid XLSX upload
    xlsx_bytes = _make_valid_xlsx_bytes()
    resp_x = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={
            "file": (
                "metrics.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp_x.status_code == 201, resp_x.text
    assert resp_x.json()["file_format"] == "xlsx"

    # Delete removes files from storage
    del_resp = client.delete(f"/api/v1/datasets/{ds_id}", headers=headers)
    assert del_resp.status_code == 200
    assert len(list(storage_dir.rglob("*.csv"))) == 0
    assert client.get(f"/api/v1/datasets/{ds_id}").status_code == 404


def test_malicious_and_spoofed_uploads_rejected(client: TestClient):
    auth = register_and_login(client, email="sec@example.com")
    headers = {"X-CSRF-Token": auth["csrf_token"]}

    # 1. Binary EXE disguised as CSV
    exe_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("payload.csv", b"MZ\x90\x00\x03\x00\x00\x00", "text/csv")},
    )
    assert exe_resp.status_code == 400

    # 2. Fake XLSX (plain text with .xlsx extension)
    fake_xlsx = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("fake.xlsx", b"id,name\n1,test\n", "application/octet-stream")},
    )
    assert fake_xlsx.status_code == 400

    # 3. Macro-enabled XLSX containing vbaProject.bin
    valid_xlsx = _make_valid_xlsx_bytes()
    macro_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as zin, zipfile.ZipFile(
        macro_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("xl/vbaProject.bin", b"fake macro payload")
    macro_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("macro.xlsx", macro_buf.getvalue(), "application/octet-stream")},
    )
    assert macro_resp.status_code == 400
    assert "Macro" in macro_resp.json()["detail"]

    # 4. External XML relationship in XLSX
    ext_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as zin, zipfile.ZipFile(
        ext_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr(
            "xl/_rels/external.xml.rels",
            b'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://example.com" Target="http://169.254.169.254/latest" TargetMode="External"/></Relationships>',
        )
    ext_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("ssrf.xlsx", ext_buf.getvalue(), "application/octet-stream")},
    )
    assert ext_resp.status_code == 400
    assert "External" in ext_resp.json()["detail"]

    # 5. Zip bomb (high compression ratio)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(valid_xlsx), "r") as zin, zipfile.ZipFile(
        bomb_buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("xl/bomb.xml", b"A" * (5 * 1024 * 1024))
    bomb_resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        files={"file": ("bomb.xlsx", bomb_buf.getvalue(), "application/octet-stream")},
    )
    assert bomb_resp.status_code == 400
    assert "compression ratio" in bomb_resp.json()["detail"].lower()

    # 6. Oversized upload rejected (413)
    os.environ["MAX_UPLOAD_SIZE_BYTES"] = "64"
    get_settings.cache_clear()
    try:
        big = client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            files={"file": ("big.csv", b"a,b\n" + b"1,2\n" * 50, "text/csv")},
        )
        assert big.status_code == 413
    finally:
        os.environ["MAX_UPLOAD_SIZE_BYTES"] = str(25 * 1024 * 1024)
        get_settings.cache_clear()


def test_cross_user_dataset_isolation(client: TestClient):
    auth_a = register_and_login(client, email="user_a@example.com")
    resp = client.post(
        "/api/v1/datasets/upload",
        headers={"X-CSRF-Token": auth_a["csrf_token"]},
        files={"file": ("secret.csv", b"col\nval1\n", "text/csv")},
    )
    assert resp.status_code == 201
    ds_id = resp.json()["id"]

    # Clear cookies and login as User B
    client.cookies.clear()
    auth_b = register_and_login(client, email="user_b@example.com")
    b_headers = {"X-CSRF-Token": auth_b["csrf_token"]}

    assert client.get("/api/v1/datasets").json()["total"] == 0
    assert client.get(f"/api/v1/datasets/{ds_id}").status_code == 404
    assert client.get(f"/api/v1/datasets/{ds_id}/preview").status_code == 404
    assert client.get(f"/api/v1/datasets/{ds_id}/profiling").status_code == 404
    assert client.delete(f"/api/v1/datasets/{ds_id}", headers=b_headers).status_code == 404
