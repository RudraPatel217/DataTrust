"""Private server-side file storage abstraction with strict path traversal protection."""

import hashlib
import shutil
import uuid
from pathlib import Path

from fastapi import HTTPException, status

from app.core.config import Settings


class PrivateStorage:
    """Stores dataset files outside web roots using server-generated UUID paths."""

    def __init__(self, settings: Settings) -> None:
        self.root = settings.storage_path
        self.root.mkdir(parents=True, exist_ok=True)

    def build_key(self, owner_id: uuid.UUID, dataset_id: uuid.UUID, version_id: uuid.UUID, ext: str) -> str:
        safe_ext = ext.lower().lstrip(".")
        if safe_ext not in {"csv", "xlsx"}:
            raise ValueError(f"Unsupported storage extension: {safe_ext}")
        return f"{owner_id}/{dataset_id}/{version_id}.{safe_ext}"

    def resolve_safe_path(self, storage_key: str) -> Path:
        """Resolve storage key safely, blocking any path traversal outside storage_root."""
        if not storage_key or "\\" in storage_key or ".." in storage_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid storage key.",
            )
        candidate = (self.root / storage_key).resolve()
        if not candidate.is_relative_to(self.root):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid storage path.",
            )
        return candidate

    def save_from_temp(self, temp_path: Path, storage_key: str) -> tuple[str, int]:
        """Move validated temp file into private storage and compute SHA-256 + byte size."""
        dest = self.resolve_safe_path(storage_key)
        dest.parent.mkdir(parents=True, exist_ok=True)

        sha256 = hashlib.sha256()
        total_bytes = 0
        with temp_path.open("rb") as src, dest.open("wb") as out:
            while chunk := src.read(65536):
                sha256.update(chunk)
                out.write(chunk)
                total_bytes += len(chunk)

        return sha256.hexdigest(), total_bytes

    def delete_key(self, storage_key: str) -> None:
        """Delete a stored object if it exists."""
        path = self.resolve_safe_path(storage_key)
        if path.exists() and path.is_file():
            path.unlink()

    def delete_dataset_tree(self, owner_id: uuid.UUID, dataset_id: uuid.UUID) -> None:
        """Remove the dataset directory safely."""
        target = (self.root / str(owner_id) / str(dataset_id)).resolve()
        if target.is_relative_to(self.root) and target.exists() and target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
