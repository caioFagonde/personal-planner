# ADR 0002: Architecture Seams and Adapter Interfaces

Status: accepted

## Context
Ascend requires future integrations with external services (Google Drive, Google Calendar, llama.cpp, Syncthing, Docling, FFmpeg). The first milestone must run offline without external credentials or services while providing fully typed ports and deterministic fakes.

## Decision
1. Define abstract base classes / protocols for external capabilities in `ascend.domain.ports`.
2. Implement fake/stub adapters in `ascend.infrastructure.adapters` that return structured mock metadata, capabilities, and offline health status.
3. Expose service capability discovery via `/api/v1/health` and the TUI `SYSTEM` screen.
4. Require all adapters to accept optional configuration (endpoints, OAuth credentials) and report `unavailable` or `healthy` state deterministically.

## Consequences
The microlith remains completely runnable offline. External services can be added incrementally without breaking existing domain invariants or client contracts.
