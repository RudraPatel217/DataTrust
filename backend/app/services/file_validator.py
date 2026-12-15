"""Content-based file validation: magic bytes, ZIP/XML bomb guards, macro rejection."""

import re
import zipfile
from pathlib import Path

from defusedxml import ElementTree as DefusedET
from fastapi import HTTPException, status

from app.core.config import Settings

BINARY_SIGNATURES = (
    b"PK\x03\x04",
    b"%PDF",
    b"\x7fELF",
    b"MZ",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"\xd0\xcf\x11\xe0",  # Legacy OLE2 / .xls / macro doc
)

CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_display_filename(filename: str | None) -> str:
    """Sanitize user-supplied filename for display metadata only (never used on filesystem)."""
    if not filename:
        return "dataset"
    base = Path(filename.replace("\\", "/")).name
    base = CONTROL_CHARS_RE.sub("", base).strip()
    return (base or "dataset")[:255]


def detect_declared_format(filename: str | None) -> str:
    """Determine expected format from filename extension (content validated separately)."""
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required.",
        )
    lower = Path(filename).suffix.lower()
    if lower == ".csv":
        return "csv"
    if lower == ".xlsx":
        return "xlsx"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Only CSV (.csv) and Excel (.xlsx) files are supported.",
    )


def validate_file_content(file_path: Path, expected_format: str, settings: Settings) -> None:
    """Strictly inspect file bytes and archive structure to prevent spoofing and DoS."""
    size = file_path.stat().st_size
    if size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_BYTES} bytes.",
        )

    with file_path.open("rb") as f:
        header = f.read(16)

    if expected_format == "xlsx":
        _validate_xlsx_archive(file_path, header, size, settings)
    elif expected_format == "csv":
        _validate_csv_content(file_path, header)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format.",
        )


def _validate_xlsx_archive(file_path: Path, header: bytes, compressed_size: int, settings: Settings) -> None:
    if not header.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid XLSX ZIP archive.",
        )

    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise HTTPException(status_code=400, detail="Empty XLSX archive.")

            names = {info.filename for info in infos}
            if "[Content_Types].xml" not in names or not any(
                n.startswith("xl/workbook") for n in names
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Invalid XLSX structure: missing workbook metadata.",
                )

            total_uncompressed = 0
            for info in infos:
                if info.flag_bits & 0x1:
                    raise HTTPException(
                        status_code=400,
                        detail="Encrypted XLSX files are not permitted.",
                    )
                lower_name = info.filename.lower()
                if "vbaproject.bin" in lower_name or lower_name.endswith(".bin"):
                    raise HTTPException(
                        status_code=400,
                        detail="Macro-enabled or binary embedded workbooks are not permitted.",
                    )
                if ".." in info.filename or info.filename.startswith("/"):
                    raise HTTPException(
                        status_code=400,
                        detail="Malformed archive entry path detected.",
                    )
                total_uncompressed += info.file_size
                if total_uncompressed > settings.MAX_UNCOMPRESSED_SIZE_BYTES:
                    raise HTTPException(
                        status_code=400,
                        detail="XLSX uncompressed size exceeds safety threshold.",
                    )

            ratio = total_uncompressed / max(compressed_size, 1)
            if ratio > settings.MAX_COMPRESSION_RATIO:
                raise HTTPException(
                    status_code=400,
                    detail="XLSX compression ratio exceeds anti-zip-bomb safety limit.",
                )

            # Inspect XML relationship files safely with defusedxml for external links/XXE
            for info in infos:
                if info.filename.endswith(".rels") or info.filename == "[Content_Types].xml":
                    if info.file_size > 2 * 1024 * 1024:
                        raise HTTPException(status_code=400, detail="Oversized XML metadata in XLSX.")
                    raw_xml = zf.read(info.filename)
                    try:
                        root = DefusedET.fromstring(raw_xml)
                    except Exception as exc:
                        raise HTTPException(
                            status_code=400,
                            detail="Malformed or unsafe XML detected inside XLSX.",
                        ) from exc
                    for elem in root.iter():
                        if elem.attrib.get("TargetMode") == "External":
                            raise HTTPException(
                                status_code=400,
                                detail="External relationships inside XLSX are not permitted.",
                            )
    except HTTPException:
        raise
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Corrupted or invalid XLSX archive.",
        ) from exc


def _validate_csv_content(file_path: Path, header: bytes) -> None:
    for sig in BINARY_SIGNATURES:
        if header.startswith(sig):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File appears to be a binary format rather than a CSV text file.",
            )

    # Read up to first 256 KB to inspect encoding and NUL bytes
    with file_path.open("rb") as f:
        sample = f.read(262144)

    if b"\x00" in sample:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Binary NUL bytes detected in CSV upload.",
        )

    decoded = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = sample.decode(enc)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None or not decoded.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file could not be decoded as valid text or contains no data.",
        )
