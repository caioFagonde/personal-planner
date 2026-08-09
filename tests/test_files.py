from pathlib import Path

import pytest

from ascend.infrastructure.files import FileSecurityError, FilesystemManager


def test_filesystem_manager_index_and_reveal(tmp_path: Path) -> None:
    # Create test files
    (tmp_path / "sub").mkdir()
    file1 = tmp_path / "doc.txt"
    file1.write_text("Text document content", encoding="utf-8")
    file2 = tmp_path / "sub" / "data.csv"
    file2.write_text("a,b,c\n1,2,3", encoding="utf-8")

    fs = FilesystemManager(tmp_path)
    indexed = fs.index_directory()
    assert len(indexed) == 2

    # Test safe path text read
    content = fs.read_file_text("doc.txt")
    assert content == "Text document content"


def test_filesystem_manager_traversal_blocked(tmp_path: Path) -> None:
    fs = FilesystemManager(tmp_path)
    with pytest.raises(FileSecurityError, match="Path traversal blocked"):
        fs.resolve_safe_path("../../secret.txt")

    with pytest.raises(FileSecurityError, match="Path traversal blocked"):
        fs.read_file_text("../outside.txt")
