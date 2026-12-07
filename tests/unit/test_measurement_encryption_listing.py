"""Honest listing of encrypted measurement records (issue #762 regression).

These tests stay Qt-free so a missing native OpenGL library cannot hide a
storage regression.  A record that cannot be authenticated is unavailable to
the application, not evidence that its encrypted payload is damaged.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from echo_personal_tool.application.saved_records import (
    STATUS_CORRUPT,
    STATUS_READABLE,
    STATUS_UNAVAILABLE,
    STATUS_UNSUPPORTED,
    read_saved_records,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.infrastructure.measurement_codec import MeasurementStorageError, study_key
from echo_personal_tool.infrastructure.measurement_repository import MeasurementRepository
from echo_personal_tool.infrastructure.measurements_encryption import (
    MeasurementsCipher,
    load_or_create_cipher,
)

UID = "1.2.3"
SOURCES = {"1.2.3.4": {"fingerprint": "a" * 64, "frames": 1, "spacing": [0.5, 0.5]}}


class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.store[(service, username)] = password


def _write_encrypted(root: Path, *, key: bytes = b"K" * 32) -> MeasurementsCipher:
    cipher = MeasurementsCipher(key)
    repository = MeasurementRepository(root, cipher=cipher)
    repository.save(UID, StudyMeasurementData(), SOURCES, 0)
    repository.close()
    return cipher


def test_missing_vault_key_does_not_create_a_replacement_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An existing envelope must never be paired with a newly minted key."""
    _write_encrypted(tmp_path)
    fake = _FakeKeyring()
    monkeypatch.setitem(sys.modules, "keyring", fake)

    with pytest.raises(MeasurementStorageError) as excinfo:
        load_or_create_cipher(tmp_path, portable=False, allow_create=False)

    assert getattr(excinfo.value, "code", None) == "key_unavailable"
    assert fake.store == {}


def test_encrypted_records_are_unavailable_without_the_key(tmp_path: Path) -> None:
    _write_encrypted(tmp_path)

    listing = read_saved_records(MeasurementRepository(tmp_path))

    assert listing.unreadable == 1
    assert listing.records[0].status == STATUS_UNAVAILABLE
    assert listing.records[0].error == "encrypted_unavailable"


def test_wrong_key_is_not_reported_as_a_damaged_file(tmp_path: Path) -> None:
    _write_encrypted(tmp_path)

    listing = read_saved_records(MeasurementRepository(tmp_path, cipher=MeasurementsCipher(b"Z" * 32)))

    assert listing.unreadable == 1
    assert listing.records[0].status == STATUS_UNAVAILABLE
    assert listing.records[0].error == "key_mismatch"


def test_encrypted_envelope_version_is_unsupported_not_corrupt(tmp_path: Path) -> None:
    _write_encrypted(tmp_path)
    path = tmp_path / (study_key(UID) + ".json")
    envelope = json.loads(path.read_bytes())
    envelope["version"] = 999
    path.write_text(json.dumps(envelope), encoding="ascii")

    listing = read_saved_records(MeasurementRepository(tmp_path, cipher=MeasurementsCipher(b"K" * 32)))

    assert listing.records[0].status == STATUS_UNSUPPORTED
    assert listing.records[0].error == "unsupported_envelope"


def test_encrypted_failure_does_not_hide_plaintext_or_corrupt_neighbours(tmp_path: Path) -> None:
    repository = MeasurementRepository(tmp_path)
    repository.save(UID, StudyMeasurementData(), SOURCES, 0)
    repository.close()
    (tmp_path / (study_key("1.2.4") + ".json")).write_bytes(b"not-json")

    listing = read_saved_records(MeasurementRepository(tmp_path))
    statuses = {record.status for record in listing.records}

    assert statuses == {STATUS_READABLE, STATUS_CORRUPT}
    assert listing.unreadable == 1
