# Architecture

## Shape
Ascend is a modular microlith. The Python package owns domain behavior, persistence, sync orchestration, and the local API. The Textual TUI invokes application services in-process by default. Android consumes the versioned HTTP API and later maintains an offline cache.

```text
Android Compose ───────┐
                       │ HTTP /api/v1
Textual TUI ─ in-proc ─┼─ Application services ─ Domain
Typer CLI ─── in-proc ─┘          │
                                  ├─ SQLite repositories
                                  ├─ Markdown vault
                                  ├─ Google adapters
                                  ├─ process adapters: ffmpeg/docling
                                  └─ OpenAI-compatible local inference
```

## Modules

- `domain`: entities, value objects, invariants, ports.
- `application`: use cases and orchestration.
- `infrastructure`: SQLite, filesystem, external APIs and processes.
- `api`: FastAPI transport and DTO mapping.
- `tui`: Textual screens, widgets, bindings, and presentation models.
- `cli`: Typer entry points; no business logic.

## Data ownership
Markdown files own note bodies. SQLite owns IDs, metadata, task state, study sessions, provider mappings, cursors, hashes, conflicts, and search state. The database must be reconstructable from files where practical, but not all domain data is file-backed.

## Android boundary
`contracts/openapi.yaml` is canonical. Contract changes are reviewed as compatibility changes. Android's first slice is read-only and supports demo data when the core is unreachable.

## External systems
Syncthing transports bytes between devices; it does not understand domain revisions. Google Drive and Calendar adapters perform reconciliation. llama.cpp is optional and accessed through an OpenAI-compatible interface. Docling and FFmpeg execute as bounded jobs.
