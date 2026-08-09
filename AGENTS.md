# AGENTS.md — Ascend Personal Operations Microlith

## Mission
Build a local-first personal operations system with:

- an Android app written in Kotlin and Jetpack Compose;
- a Python CLI and Textual TUI;
- one microlithic core for notes, tasks, calendar, files, study sessions, sync, search, and local AI;
- optional persistent services managed with Docker Compose;
- a retrofuturistic green-glass interface derived from `ascend_os`;
- usable vertical slices delivered early, before broad integrations.

The product is a daily driver. Reliability, recoverability, keyboard speed, offline behavior, and transparent sync state outrank feature count.

## Canonical product language
Use the working product name **Ascend** unless the user changes it. Prefer operational labels: `TODAY`, `LOG`, `TASKS`, `NOTES`, `FILES`, `CALENDAR`, `STUDY`, `SYNC`, `SYSTEM`.

## Repository map

```text
apps/android/       Kotlin Android client
apps/tui/           Textual UI composition and screens
src/ascend/         Python microlith, CLI, domain, storage, sync, API
contracts/          OpenAPI and schemas shared across clients
docs/               architecture, roadmap, decisions, design language
infra/               Docker and service configuration
scripts/             repeatable developer and validation commands
tests/               Python tests
.agents/             portable skills and specialist agent briefs
```

## Architectural constraints

1. **Microlith, not microservices.** Business logic lives in one codebase and one primary process. External containers are replaceable infrastructure adapters, not owners of domain behavior.
2. **Local first.** Core note, task, event, file metadata, and study workflows must work without network access.
3. **One canonical local database.** Start with SQLite in WAL mode. Migrations are mandatory. Do not introduce PostgreSQL until an evidenced requirement exists.
4. **Filesystem-native notes.** Markdown files remain readable and editable outside Ascend. Never lock the user into opaque blobs.
5. **Explicit sync state.** Every syncable record has a stable ID, local revision, remote revision/token when applicable, timestamps, origin, dirty state, and conflict state.
6. **Adapters at boundaries.** Google Drive, Google Calendar, Obsidian vaults, Syncthing, Docling, FFmpeg, and llama.cpp are adapters behind interfaces.
7. **Contracts are versioned.** Android communicates with the core through the versioned OpenAPI contract. Do not duplicate undocumented payloads.
8. **Secrets never enter git.** Use environment variables, Android encrypted storage, OS keyrings, or mounted secret files.
9. **No destructive conflict resolution.** Preserve both sides and surface conflicts. Automatic last-write-wins is forbidden for user-authored content.
10. **Vertical slices first.** Complete one end-to-end path before adding another subsystem.

## Initial vertical slice
The first runnable milestone is:

1. create/list/complete tasks;
2. create/list/search Markdown notes;
3. record a study session;
4. show all three in the Textual `TODAY` dashboard;
5. persist to SQLite and a configured vault directory;
6. expose the same data over `/api/v1`;
7. render Android read-only `TODAY` against the API;
8. run tests and a deterministic demo seed.

Google OAuth, bidirectional Drive/Calendar sync, document ingestion, and AI are later milestones. Build seams now; do not block the vertical slice on credentials.

## Technology decisions

### Python microlith and terminal
- Python 3.12+
- `uv` for environments and dependency locking
- FastAPI for the local API
- SQLAlchemy 2.x + Alembic for persistence
- Pydantic v2 for boundary models
- Textual for the TUI
- Typer for CLI commands
- Rich for renderables and standalone progress output
- `httpx` for adapters and client calls
- `pytest`, `pytest-asyncio`, `ruff`, and `mypy`

### Android
- Kotlin
- Jetpack Compose + Material 3 only as implementation substrate; visual styling must follow Ascend design language
- Coroutines and Flow
- Retrofit/OkHttp or Ktor Client, chosen once and documented
- Room for offline cache when Android write support begins
- Hilt for DI only when dependency graph complexity justifies it

### Infrastructure
- Docker Compose with named volumes
- llama.cpp server behind an OpenAI-compatible endpoint
- Syncthing as optional filesystem transport, never as the domain sync engine
- Docling as an on-demand ingestion worker/CLI, not a mandatory always-on service
- FFmpeg as an executable dependency for media normalization and extraction

## Design language: green-glass operations terminal
Preserve the reference system’s character, not merely its color.

- Background: near-black green, approximately `#0a140c`.
- Primary phosphor: approximately `#5dff86`.
- Secondary/muted text: desaturated green.
- Alerts: amber and red used sparingly and semantically.
- Square geometry. Avoid decorative rounded cards.
- Thin box-drawing borders, scanline texture, restrained phosphor bloom.
- Monospace typography. Android may use a bundled open-licensed monospace face, but do not commit unlicensed fonts.
- Uppercase compact system labels; readable sentence case for user content.
- Dense information hierarchy without clutter.
- Keyboard-first TUI: visible shortcuts, command palette, predictable focus, Vim-like navigation where appropriate.
- Motion communicates state. Honor reduced-motion settings.
- TUI animations must adapt to terminal dimensions and degrade to static content on narrow or non-interactive terminals.

Study `docs/DESIGN_LANGUAGE.md` before changing UI. Do not reproduce reference source verbatim.

## Engineering rules

### Before editing
1. Read this file and the relevant files in `docs/`.
2. Inspect current code and tests; do not infer nonexistent modules.
3. State the smallest vertical outcome being implemented.
4. Identify migration, compatibility, sync, and data-loss risk.

### While editing
- Keep domain logic independent of FastAPI, Textual, and Android UI classes.
- Prefer typed values and explicit result types over ad hoc dictionaries.
- Keep functions small enough to test directly.
- Add structured logs around sync, ingestion, migrations, and external commands.
- External processes require timeouts, exit-code checks, bounded output capture, and actionable errors.
- All background work must support cancellation and visible status.
- Never silently swallow exceptions.
- Avoid speculative abstractions. Introduce an interface when there are two implementations or a clear external boundary.
- Update OpenAPI and generated clients together when contracts change.

### Data safety
- Write files atomically via temporary file plus rename.
- Normalize paths but never escape configured roots.
- Back up before migration or bulk mutation.
- Store content hashes for file-backed artifacts.
- Use UTC internally and preserve source timezone metadata.
- Use UUIDv7 or another documented stable identifier strategy.
- Make import operations idempotent.

### Sync semantics
Every sync adapter must document:
- source of truth;
- identity mapping;
- cursor/token handling;
- create/update/delete semantics;
- conflict detection;
- retries and backoff;
- rate-limit behavior;
- tombstone policy;
- dry-run behavior;
- reconciliation tests.

A sync command must offer `--dry-run` before destructive behavior is enabled.

## Required commands
Keep these commands working or update this file and the Makefile together:

```bash
make bootstrap
make check
make test
make run-api
make run-tui
make seed-demo
make compose-up
make compose-down
```


## Truthfulness and capability rules

- **No production fake data.** Demo fixtures may exist only behind an explicit `seed-demo`, fixture, preview, or test path. Runtime API/TUI/Android flows must never silently substitute invented records.
- **No fake integrations.** A configured external adapter either performs the real protocol or returns a typed `unconfigured`, `offline`, or `error` state.
- **Health is observed, not asserted.** `available` means an executable was found; `online` means a live endpoint/API check succeeded.
- **Configuration is centralized.** URLs, ports, filesystem roots, model names, OAuth redirect URIs, Drive folder names, and timeouts come from `Settings`/environment configuration, not scattered literals.
- **Core before novelty.** Do not add new tool adapters or API routes until tasks, notes, calendar, files, study, search, Google sync, Android parity, and local AI chat each have an end-to-end tested path.
- **Errors remain errors.** Do not convert parse failures, network failures, or missing dependencies into plausible-looking success values. Surface actionable errors in the current UI.

## Verification gate
Before declaring work complete, run the narrowest relevant checks and then, when practical:

```bash
make check
make test
```

For Android changes, also run Gradle unit tests and a debug build. For UI changes, capture or describe the tested terminal sizes and Android configuration. For schema changes, test an empty database and an upgrade from the previous migration.

## Definition of done
A change is complete only when:
- the user-visible behavior works end to end;
- failure behavior is explicit;
- tests cover core paths;
- docs/contracts are updated;
- no secrets or machine-specific paths were introduced;
- commands to reproduce the result are provided;
- known limitations are recorded, not concealed.

## Agent behavior
- Work autonomously and make conservative, reversible decisions.
- Do not ask for information discoverable from the repository.
- Do not redesign the architecture without documenting an ADR.
- Do not add services merely because they are fashionable.
- Do not claim commands passed unless they were run.
- Prefer a working, narrow slice over a broad scaffold that does not execute.
- When credentials are unavailable, implement the real adapter up to the credential boundary, expose an honest `unconfigured` state, test it with mocked HTTP at the adapter boundary, and continue with non-credential work. Never fabricate remote records, tokens, successful sync, service health, or user data.
