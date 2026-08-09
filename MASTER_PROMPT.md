# Master implementation prompt

Copy the prompt below into `agy` from the repository root after adding this scaffold.

---

You are the lead engineer for **Ascend**, a local-first personal operations microlith. Read `AGENTS.md` completely, then read every file in `docs/`, inspect the repository, and execute the work rather than only proposing it.

## Objective
Produce the first genuinely usable vertical slice of an integrated personal system with:

- a Python 3.12 microlith exposing a versioned local API;
- a beautiful keyboard-first Textual TUI;
- a Kotlin/Jetpack Compose Android client;
- local Markdown notes compatible with an Obsidian vault;
- SQLite persistence for tasks, indexed note metadata, study sessions, sync state, and settings;
- optional Docker Compose infrastructure for llama.cpp and Syncthing;
- architecture seams for Google Drive, Google Calendar, Docling, and FFmpeg without requiring credentials for the first run.

The visual system must inherit the `ascend_os` green-glass operational terminal: near-black green background, phosphor-green type, square panels, box drawing, compact uppercase labels, inverse-video selection, visible keyboard shortcuts, scanline/phosphor restraint, and meaningful terminal-responsive animation. Use the uploaded animation idea as inspiration: live status plus an ASCII field that adapts to terminal dimensions. Do not copy unrelated geospatial behavior.

## Mandatory first milestone
Implement and verify this complete path:

1. `ascend init` creates configuration, database, and vault safely.
2. `ascend seed-demo` creates deterministic demo data.
3. `ascend task add`, `ascend task list`, and `ascend task done` work.
4. `ascend note add` creates an atomic Markdown file with front matter; `ascend note list` and `ascend search` find it.
5. `ascend study start/stop` or an equivalent deterministic command records a study session.
6. `ascend api` starts FastAPI with health, today, tasks, notes, search, and study endpoints under `/api/v1`.
7. `ascend tui` opens a Textual app with `TODAY`, `TASKS`, `NOTES`, `CALENDAR`, `FILES`, `STUDY`, `SYNC`, and `SYSTEM` navigation. Nonimplemented areas must show honest staged-state panels, never fake success.
8. `TODAY` displays real persisted tasks, recent notes, study summary, service health, sync state, and an adaptive restrained ASCII activity visualization.
9. Android builds a read-only `TODAY` screen against the OpenAPI endpoint, with an explicit offline/error state when the API is unavailable. Preview/demo data may exist only in Compose previews or tests.
10. Tests exercise the domain, repositories, API, CLI smoke path, file atomicity, and at least one Textual pilot test.
11. `make bootstrap`, `make check`, `make test`, `make run-api`, `make run-tui`, and `make seed-demo` are correct.

## Implementation discipline

- Preserve the microlith. Do not split domain behavior into networked services.
- Keep domain code independent from UI and transport frameworks.
- Use SQLite WAL, migrations, UTC internally, stable IDs, and explicit status enums.
- Markdown is canonical note content; SQLite stores metadata and search/index state.
- Use atomic file writes and prevent path traversal outside the configured vault.
- Implement real Google and local-inference adapters. When credentials/endpoints are unavailable, expose honest unconfigured/offline states and test protocol behavior with mocked HTTP; never return fabricated production data.
- Expose service capability and health rather than assuming dependencies exist.
- Never overwrite conflicting user content. Design conflict records now even if real remote sync is deferred.
- Avoid TODO-only architecture. Any placeholder must be represented as a typed port, a tested fake, and a documented milestone.
- Do not introduce Kubernetes, message brokers, Redis, or PostgreSQL.
- Do not block on choosing the perfect model. Accept an OpenAI-compatible base URL and model name in configuration.

## Work sequence

1. Inventory the existing repository and record deviations from the expected layout.
2. Write or update `docs/IMPLEMENTATION_PLAN.md` with checkboxes and acceptance criteria.
3. Establish Python packaging, configuration, logging, database, migrations, and domain types.
4. Implement the mandatory vertical slice through CLI, API, and TUI.
5. Add and validate the Android shell and generated/handwritten API boundary.
6. Add Docker Compose optional profiles and health checks.
7. Run formatting, type checking, tests, API smoke tests, TUI pilot tests, and Android build checks available in the environment.
8. Fix failures rather than reporting them as future work.
9. Finish with a concise report containing:
   - files changed;
   - commands run and actual results;
   - how to launch each surface;
   - current screenshots or textual UI description where screenshots are unavailable;
   - limitations and the next three vertical milestones.

## Decision policy
Make reasonable choices without interrupting for preferences. Record consequential choices in `docs/adr/`. Ask only when a decision is irreversible, involves credentials, or risks destroying existing user data. Prefer reversible defaults.

Begin now. Do not stop after planning or scaffolding; deliver the runnable first milestone.
