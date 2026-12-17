# Revamp status — 2026-08-07

## Completed in this pass

- Replaced repository-relative runtime data defaults with stable XDG-style per-user paths.
- Removed unused `aiosqlite` / async SQLAlchemy dependency declarations from the synchronous database stack.
- Replaced fabricated Google OAuth callback tokens with real authorization-code exchange, CSRF state checking, token persistence, expiry, and refresh.
- Replaced fixed Google Drive catalog/download records with real Drive API calls and Markdown upload/download primitives.
- Replaced generated Google Task IDs with real Google Tasks API calls.
- Added a real llama.cpp OpenAI-compatible chat path (`ascend ai chat` and `/api/v1/ai/chat`).
- Reworked sync reconciliation around baselines and conflict preservation; first-contact divergence is a conflict, never an implicit overwrite.
- Added vault re-indexing so Markdown created/edited externally (Obsidian/Syncthing) is discovered without rewriting source files.
- Made Android TODAY/TASKS/NOTES/CALENDAR read live API data and show an explicit offline error/retry state instead of fake fallback records.
- Removed the bundled release keystore and predictable signing passwords; release signing now fails closed without explicit credentials.
- Replaced the TUI canned email-ingestion action with a real paste/input modal.
- Fixed TUI task priority selection and calendar validation that previously silently substituted defaults.
- Changed Docling/FFmpeg ingestion so missing/failed dependencies produce real failures rather than plausible-looking completed jobs.
- Reduced the default TUI TOOLS surface to locally-computed renderers plus observed capability status rather than fabricated astronomy/weather/network content.
- Updated `AGENTS.md` with strict no-fake-runtime-data / no-fake-integration rules.

## Validation actually run

```text
python -m compileall -q src                                  PASS
31 selected Python core/API/CLI tests                         PASS
Android ./gradlew testDebugUnitTest assembleDebug             NOT RUN TO COMPLETION
  reason: sandbox DNS/network cannot resolve services.gradle.org
Full Textual test suite                                       NOT RUN
  reason: Textual is not installed in this sandbox and package installation is unavailable here
ruff/mypy                                                     NOT RUN
  reason: executables/dependencies unavailable in this sandbox
```

## Still not considered finished

1. Google Drive orchestration now has real protocol primitives, but needs mocked-HTTP adapter tests and live credential verification on the user's machine.
2. Google Calendar has real authentication/health probing but bidirectional event sync/mapping is not yet implemented.
3. Google Tasks currently synchronizes local tasks toward Google; true bidirectional mapping/deletes/tombstones still need a persisted identity mapping.
4. Android is read-only and has no Room cache/write queue yet.
5. Terminal tools no longer fabricate data. `extended_tools.py` runs real executables (`playerctl`, `grpcurl`, `qalc`, `papis`, `birdnet-analyze`, `ip neigh`/`arp`) or local stores/files, and `public_tools.py` calls NASA DSN Now, NASA APOD, PubChem, wttr.in and skyfield. Missing executables/settings/locations surface as `unavailable`/`unconfigured`/`offline`/`error` (HTTP 503 with `{"status", "error"}`). The amux agent pool, mapscii, the gcalcli/Obsidian CLI stubs and the old weather/RSS stubs were removed. Executables are not yet listed in the health adapters.
6. Alembic is declared but the current database boot path still relies on `create_all`; a real migration chain + backup/upgrade test is required before schema evolution.
7. Drive sync currently targets Markdown content. General binary Drive storage synchronization needs its own content-addressed mapping and delete/tombstone policy.
8. Android transport security/LAN discovery and authenticated remote access are not designed yet; do not bind the API broadly without adding authentication/TLS or a trusted tunnel.
9. Local AI exists as a chat endpoint/CLI, but TUI/Android chat surfaces and tool-calling against Ascend domain actions are not yet implemented.

## Recommended next acceptance gate

Do not add more novelty tools. Finish these in order:

1. ~~Remove/replace legacy fake tool endpoints.~~ Done (see item 5 above).
2. Add Alembic migration 0001 and migration backup/restore tests.
3. Add mocked HTTP tests for OAuth refresh, Drive list/download/upload, Tasks, and Calendar.
4. Implement persisted Google identity mappings + bidirectional Tasks/Calendar sync.
5. Add Textual AI screen and Android Room offline cache/write queue.

## Navigation/setup follow-up

- Centralized TUI route table and synchronized sidebar selection.
- Added section back/forward history and explicit sidebar/workspace focus.
- Replaced global action-button sprawl with contextual actions.
- Replaced hard-coded Calendar GRID/DAY data with real repository-backed rendering.
- Google Drive folder configuration now persists in `~/.config/ascend/integrations.json`.
- Syncthing health now supports a Docker-only daemon.
- Updated llama.cpp Compose image to `ghcr.io/ggml-org/llama.cpp:server`.
- Added durable CLI commands for document/media ingestion jobs (`ascend ingest add/list/run/resume`).
- Added `docs/SETUP_GUIDE.md`.
- Core validation in this pass: 32 tests passed excluding Textual-only tests; Python syntax compilation passed.
