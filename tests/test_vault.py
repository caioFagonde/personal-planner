from pathlib import Path

import pytest

from ascend.domain.models import Note
from ascend.infrastructure.vault import VaultError, VaultManager


def test_vault_atomic_write_and_read(tmp_path: Path) -> None:
    vault = VaultManager(tmp_path)
    note = Note(
        title="Atomic Test Note",
        path="subfolder/test_note.md",
        tags=["test", "vault"],
        content="Testing atomic writes in vault.",
    )

    saved = vault.write_note(note)
    assert saved.path == "subfolder/test_note.md"

    # Check file exists on filesystem
    expected_file = tmp_path / "subfolder" / "test_note.md"
    assert expected_file.exists()

    # Read back metadata and content
    metadata, content = vault.read_note_content("subfolder/test_note.md")
    assert metadata["title"] == "Atomic Test Note"
    assert "test" in metadata["tags"]
    assert "Testing atomic writes in vault." in content


def test_vault_path_traversal_prevention(tmp_path: Path) -> None:
    vault = VaultManager(tmp_path)
    escaped_note = Note(
        title="Escaped Note",
        path="../../outside.md",
        content="Attempting path traversal",
    )

    with pytest.raises(VaultError, match="Path traversal blocked"):
        vault.write_note(escaped_note)

    with pytest.raises(VaultError, match="Path traversal blocked"):
        vault.read_note_content("../outside.md")
