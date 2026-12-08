"""Local-disk FileStorage for Version 1 (files stay on the developer's machine)."""

import os
from pathlib import Path

from app.storage.base import StorageObjectNotFoundError, validate_storage_key


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _path_for(self, key: str) -> Path:
        validate_storage_key(key)
        path = (self._root / key).resolve()
        # Defence in depth: the key format already forbids "..", but never
        # touch anything that resolves outside the storage root.
        if not path.is_relative_to(self._root):
            raise PermissionError("Resolved path escapes the storage root")
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path_for(key)
        if path.exists():
            raise FileExistsError("Storage objects are never overwritten")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        # Write to a temporary file, then rename, so a crash never leaves a
        # half-written PDF under the real key.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def read(self, key: str) -> bytes:
        path = self._path_for(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise StorageObjectNotFoundError(key) from exc

    def delete(self, key: str) -> None:
        self._path_for(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path_for(key).is_file()
