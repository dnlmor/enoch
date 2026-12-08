from uuid import uuid4

import pytest

from app.storage.base import (
    InvalidStorageKeyError,
    StorageObjectNotFoundError,
    key_belongs_to,
    new_storage_key,
)
from app.storage.local import LocalFileStorage


@pytest.fixture
def storage(tmp_path):
    return LocalFileStorage(tmp_path / "uploads")


def test_save_read_delete_roundtrip(storage):
    key = new_storage_key(uuid4())
    storage.save(key, b"%PDF-data")
    assert storage.exists(key)
    assert storage.read(key) == b"%PDF-data"
    storage.delete(key)
    assert not storage.exists(key)


def test_files_are_private_to_the_os_user(storage, tmp_path):
    key = new_storage_key(uuid4())
    storage.save(key, b"x")
    path = tmp_path / "uploads" / key
    assert path.stat().st_mode & 0o077 == 0


def test_save_never_overwrites_an_existing_object(storage):
    key = new_storage_key(uuid4())
    storage.save(key, b"first")
    with pytest.raises(FileExistsError):
        storage.save(key, b"second")
    assert storage.read(key) == b"first"


def test_read_missing_raises_not_found(storage):
    with pytest.raises(StorageObjectNotFoundError):
        storage.read(new_storage_key(uuid4()))


@pytest.mark.parametrize(
    "key",
    [
        "../../etc/passwd",
        "/etc/passwd",
        f"{uuid4()}/../{uuid4()}.pdf",
        f"{uuid4()}/report.pdf",
        f"{uuid4()}/{uuid4()}.exe",
        "",
    ],
)
def test_rejects_malformed_or_traversal_keys(storage, key):
    with pytest.raises(InvalidStorageKeyError):
        storage.read(key)
    with pytest.raises(InvalidStorageKeyError):
        storage.save(key, b"x")


def test_keys_are_scoped_to_their_owner():
    owner, other = uuid4(), uuid4()
    key = new_storage_key(owner)
    assert key_belongs_to(key, owner)
    assert not key_belongs_to(key, other)


def test_keys_never_contain_the_uploaded_filename():
    assert "report" not in new_storage_key(uuid4())
