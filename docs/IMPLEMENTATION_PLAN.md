# Ascend Milestone 4 Implementation Plan — Ingestion Jobs

## Overview
This plan details the implementation of Milestone 4 (M4) for Ascend:
1. **Document & Media Ingestion Subsystem**: Domain model, SQLite persistence (`ingestion_jobs`), process adapters for Docling and FFmpeg with bounded output capture, timeouts, exit-code checks, and offline fallbacks.
2. **Resumable Job Queue**: Track job status (`pending`, `processing`, `completed`, `failed`), progress, extracted text, and metadata in SQLite. Resumption support for interrupted jobs.
3. **OpenAPI & API Contract**: Update `contracts/openapi.yaml` with ingestion endpoints (`/api/v1/ingestion/jobs`).
4. **CLI Subcommands**: `ascend ingest doc`, `ascend ingest media`, `ascend ingest list`, `ascend ingest resume`.
5. **Textual TUI Surface**: Operational display of active ingestion jobs and system process capabilities.
6. **Testing & Quality Gate**: Unit & integration tests for Docling/FFmpeg adapters, job resumption, API, CLI, TUI, Android build, and clean `make check` / `make test`.

---

## Task List

### Task 1: Domain & Infrastructure
- [x] Ingestion domain models (`IngestionJob`, `JobResult`) in `ascend.domain.models`.
- [x] SQLite `IngestionJobModel` table in `ascend.infrastructure.database`.
- [x] `SQLiteIngestionRepository` in `ascend.infrastructure.repositories`.
- [x] Process adapters for Docling and FFmpeg in `ascend.infrastructure.ingestion`.

### Task 2: Application Service Layer
- [x] Add ingestion methods in `ascend.application.services` (`create_ingestion_job`, `list_ingestion_jobs`, `run_ingestion_job`, `resume_pending_jobs`).

### Task 3: API & Contracts
- [x] Update `contracts/openapi.yaml` with `/api/v1/ingestion/jobs` endpoints and schemas.
- [x] Implement FastAPI routes in `ascend.api`.

### Task 4: CLI Commands
- [x] `ascend ingest`: `doc`, `media`, `list`, `resume` subcommands.

### Task 5: Textual TUI Surface
- [x] Update `SYSTEM` / operational surfaces in `ascend.tui.app` to display ingestion jobs and process adapter status.

### Task 6: Verification & Quality Gate
- [x] Unit tests for Docling and FFmpeg ingestion managers.
- [x] Tests for job creation, progress tracking, and job resumption.
- [x] Tests for ingestion API endpoints and CLI commands.
- [x] `make check` and `make test` passing with zero errors.
- [x] Android client `./gradlew test assembleDebug` passing cleanly.

---

## Acceptance Criteria
1. `ascend ingest doc sample.pdf` creates and executes a document ingestion job, saving extracted text & metadata into SQLite.
2. `ascend ingest media video.mp4` processes media file metadata using FFmpeg/probe.
3. Interrupted jobs in `pending` state resume cleanly when `ascend ingest resume` is called.
4. `/api/v1/ingestion/jobs` returns JSON matching `contracts/openapi.yaml`.
5. `make check` and `make test` pass cleanly with zero lint or type errors.
