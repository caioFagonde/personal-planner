from pathlib import Path

import pytest

from ascend.application.services import AscendServices
from ascend.config import Settings
from ascend.domain.models import IngestionJobStatus
from ascend.infrastructure.ingestion import (
    DoclingIngestionWorker,
    FFmpegIngestionWorker,
    IngestionError,
)


def test_docling_worker_fallback(tmp_path: Path) -> None:
    doc_file = tmp_path / "sample_doc.md"
    doc_file.write_text("# Test Document\nDocling ingestion fallback test.", encoding="utf-8")

    worker = DoclingIngestionWorker()
    text, meta = worker.process_document(doc_file)

    assert "Test Document" in text
    assert meta["file_name"] == "sample_doc.md"
    assert "char_count" in meta


def test_ffmpeg_worker_rejects_invalid_media(tmp_path: Path) -> None:
    media_file = tmp_path / "sample_media.mp3"
    media_file.write_bytes(b"NOT_A_REAL_MP3")

    worker = FFmpegIngestionWorker()
    with pytest.raises(IngestionError):
        worker.process_media(media_file)


def test_ingestion_manager_job_execution(tmp_path: Path) -> None:
    vault_path = tmp_path / "vault"
    vault_path.mkdir()

    sample_doc = vault_path / "doc.txt"
    sample_doc.write_text("Hello ingestion world", encoding="utf-8")

    services = AscendServices(Settings(home=tmp_path, vault_path=vault_path))

    job = services.create_ingestion_job(
        source_path="doc.txt",
        job_type="docling_document",
    )
    assert job.status == IngestionJobStatus.PENDING

    executed = services.run_ingestion_job(job.id)
    assert executed is not None
    assert executed.status == IngestionJobStatus.COMPLETED
    assert executed.progress_percent == 100
    assert "Hello ingestion world" in (executed.extracted_text or "")


def test_job_resumption(tmp_path: Path) -> None:
    vault_path = tmp_path / "vault"
    vault_path.mkdir()
    (vault_path / "pending_doc.txt").write_text("Pending doc data", encoding="utf-8")

    services = AscendServices(Settings(home=tmp_path, vault_path=vault_path))
    job1 = services.create_ingestion_job("pending_doc.txt", "docling_document")

    assert job1.status == IngestionJobStatus.PENDING

    resumed = services.resume_pending_jobs()
    assert len(resumed) >= 1
    assert resumed[0].status == IngestionJobStatus.COMPLETED
