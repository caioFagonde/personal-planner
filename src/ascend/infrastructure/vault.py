import os
import re
import tempfile
from pathlib import Path
from typing import Any

from ascend.domain.models import Note


class VaultError(Exception):
    pass


WIKILINK_PATTERN = re.compile(r"\[\[([^\]\|]+)(?:\|[^\]]+)?\]\]")
TAG_PATTERN = re.compile(r"(?:^|\s)#([a-zA-Z0-9_\-/]+)")


def extract_wikilinks(content: str) -> list[str]:
    matches = WIKILINK_PATTERN.findall(content)
    return [m.strip() for m in matches if m.strip()]


def extract_tags(content: str) -> list[str]:
    matches = TAG_PATTERN.findall(content)
    return list(dict.fromkeys(m.strip() for m in matches if m.strip()))


class VaultManager:
    def __init__(self, vault_path: Path):
        self.vault_path = vault_path.resolve()
        self.vault_path.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, relative_or_abs_path: str | Path) -> Path:
        target = Path(relative_or_abs_path)
        if not target.is_absolute():
            target = self.vault_path / target
        target = target.resolve()
        try:
            target.relative_to(self.vault_path)
        except ValueError as err:
            msg = f"Path traversal blocked: '{relative_or_abs_path}' escapes '{self.vault_path}'"
            raise VaultError(msg) from err
        return target

    def write_note(self, note: Note) -> Note:
        safe_path = self._resolve_safe_path(note.path)
        safe_path.parent.mkdir(parents=True, exist_ok=True)

        frontmatter = (
            "---\n"
            f"id: {note.id}\n"
            f"title: {note.title}\n"
            f"tags: [{', '.join(note.tags)}]\n"
            f"created_at: {note.created_at.isoformat()}\n"
            f"updated_at: {note.updated_at.isoformat()}\n"
            # Obsidian Map View reads `location: [lat, lon]`
            + (f"location: [{note.geo.lat}, {note.geo.lon}]\n" if note.geo else "")
            + (
                f"altitude_m: {note.geo.alt_m}\n"
                if note.geo and note.geo.alt_m is not None
                else ""
            )
            + "---\n\n"
        )
        full_content = frontmatter + note.content

        # Atomic write via temporary file + rename
        temp_fd, temp_path = tempfile.mkstemp(dir=self.vault_path, prefix=".note_tmp_")
        try:
            with os.fdopen(temp_fd, "w", encoding="utf-8") as f:
                f.write(full_content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, safe_path)
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise

        rel_path = str(safe_path.relative_to(self.vault_path))
        note.path = rel_path
        return note

    def read_note_content(self, relative_path: str) -> tuple[dict[str, Any], str]:
        safe_path = self._resolve_safe_path(relative_path)
        if not safe_path.exists():
            raise VaultError(f"Note file not found: {relative_path}")

        with open(safe_path, encoding="utf-8") as f:
            raw = f.read()

        metadata: dict[str, Any] = {}
        content = raw

        if raw.startswith("---\n"):
            parts = raw.split("---\n", 2)
            if len(parts) >= 3:
                fm_raw = parts[1]
                content = parts[2].lstrip()
                for line in fm_raw.splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        k = k.strip()
                        v = v.strip()
                        if k == "tags" and v.startswith("[") and v.endswith("]"):
                            tags_inner = v[1:-1].strip()
                            metadata[k] = (
                                [t.strip() for t in tags_inner.split(",") if t.strip()]
                                if tags_inner
                                else []
                            )
                        else:
                            metadata[k] = v

        return metadata, content

    def list_note_files(self) -> list[Path]:
        return list(self.vault_path.glob("**/*.md"))
