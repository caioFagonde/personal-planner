import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ascend.domain.models import IngestionJob, IngestionJobStatus
from ascend.infrastructure.repositories import SQLiteIngestionRepository


class IngestionError(Exception):
    pass


class DoclingIngestionWorker:
    TEXT_SUFFIXES = {".md", ".txt", ".rst", ".csv", ".json", ".yaml", ".yml"}

    def process_document(self, file_path: Path) -> tuple[str, dict[str, Any]]:
        docling_bin = shutil.which("docling")
        if docling_bin:
            try:
                res = subprocess.run(
                    [docling_bin, str(file_path), "--output-format", "json"],
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=True,
                )
                data = json.loads(res.stdout)
                return str(data.get("text", "")), data
            except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
                raise IngestionError(f"Docling failed for {file_path.name}: {exc}") from exc
        if file_path.suffix.lower() not in self.TEXT_SUFFIXES:
            raise IngestionError(
                f"Docling is required to ingest {file_path.suffix or 'this document type'}; install `docling`"
            )
        raw_text = file_path.read_text(encoding="utf-8", errors="strict")
        return raw_text, {
            "extractor": "plain_text",
            "file_name": file_path.name,
            "char_count": len(raw_text),
            "size_bytes": file_path.stat().st_size,
        }


class FFmpegIngestionWorker:
    def process_media(self, file_path: Path) -> tuple[str, dict[str, Any]]:
        ffprobe_bin = shutil.which("ffprobe")
        if not ffprobe_bin:
            raise IngestionError("ffprobe is required for media ingestion; install FFmpeg")
        try:
            res = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(file_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=True,
            )
            data = json.loads(res.stdout)
        except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
            raise IngestionError(f"ffprobe failed for {file_path.name}: {exc}") from exc
        format_info = data.get("format", {})
        dur = format_info.get("duration", "unknown")
        fmt_name = format_info.get("format_name", "unknown")
        return f"Media probe: duration={dur}s, format={fmt_name}", data


class IngestionJobManager:
    def __init__(self, repo: SQLiteIngestionRepository, vault_path: Path):
        self.repo = repo
        self.vault_path = vault_path
        self.docling_worker = DoclingIngestionWorker()
        self.ffmpeg_worker = FFmpegIngestionWorker()

    def execute_job(self, job: IngestionJob) -> IngestionJob:
        job.status = IngestionJobStatus.PROCESSING
        job.progress_percent = 10
        self.repo.save(job)

        full_path = self.vault_path / job.source_path
        if not full_path.exists():
            full_path = Path(job.source_path)

        if not full_path.exists():
            job.status = IngestionJobStatus.FAILED
            job.error_message = f"File not found: {job.source_path}"
            job.progress_percent = 0
            return self.repo.save(job)

        try:
            if job.job_type == "docling_document":
                text, meta = self.docling_worker.process_document(full_path)
            elif job.job_type == "ffmpeg_media":
                text, meta = self.ffmpeg_worker.process_media(full_path)
            else:
                raise IngestionError(f"Unsupported job type: {job.job_type}")

            job.status = IngestionJobStatus.COMPLETED
            job.progress_percent = 100
            job.extracted_text = text
            job.metadata_json = json.dumps(meta)
            job.error_message = None
        except Exception as e:
            job.status = IngestionJobStatus.FAILED
            job.error_message = str(e)
            job.progress_percent = 0

        return self.repo.save(job)
