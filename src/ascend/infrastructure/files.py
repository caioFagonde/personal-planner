import hashlib
import mimetypes
from datetime import UTC, datetime
from pathlib import Path

from ascend.domain.models import FileArtifact


class FileSecurityError(Exception):
    pass


class FilesystemManager:
    def __init__(self, root_path: Path):
        self.root_path = root_path.resolve()
        self.root_path.mkdir(parents=True, exist_ok=True)

    def resolve_safe_path(self, target_path: str | Path) -> Path:
        target = Path(target_path)
        if not target.is_absolute():
            target = self.root_path / target
        target = target.resolve()
        try:
            target.relative_to(self.root_path)
        except ValueError as err:
            msg = f"Path traversal blocked: '{target_path}' escapes '{self.root_path}'"
            raise FileSecurityError(msg) from err
        return target

    def index_directory(self, target_dir: Path | None = None) -> list[FileArtifact]:
        dir_to_scan = self.resolve_safe_path(target_dir) if target_dir else self.root_path
        artifacts: list[FileArtifact] = []

        for p in dir_to_scan.glob("**/*"):
            if p.is_file() and not p.name.startswith("."):
                rel_path = str(p.relative_to(self.root_path))
                stat = p.stat()
                mtime = datetime.fromtimestamp(stat.st_mtime, tz=UTC)
                mime_type, _ = mimetypes.guess_type(p.name)

                # Bounded hash calculation
                h = hashlib.sha256()
                try:
                    with open(p, "rb") as f:
                        h.update(f.read(65536))
                    content_hash = h.hexdigest()
                except Exception:
                    content_hash = None

                artifact = FileArtifact(
                    path=rel_path,
                    filename=p.name,
                    extension=p.suffix.lstrip("."),
                    size_bytes=stat.st_size,
                    content_hash=content_hash,
                    mime_type=mime_type or "application/octet-stream",
                    last_modified=mtime,
                )
                artifacts.append(artifact)

        return artifacts

    def read_file_text(self, relative_path: str) -> str:
        safe_p = self.resolve_safe_path(relative_path)
        if not safe_p.exists():
            raise FileSecurityError(f"File not found: {relative_path}")
        with open(safe_p, encoding="utf-8", errors="replace") as f:
            return f.read(4096)
