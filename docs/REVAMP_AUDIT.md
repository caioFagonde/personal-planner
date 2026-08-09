# Revamp audit

This audit was produced from the generated repository and the supplied agy transcript.

## Primary failure mode

The repository has broad surface area but several integrations report plausible success without performing the underlying operation. The scaffold instruction to use fake adapters was appropriate for an initial seam, but it leaked into production behavior. The revamp rule is now: **real protocol or honest unavailable state**.

## Confirmed issues in the supplied version

1. Google OAuth callback manufactured `acc_*` and `ref_*` tokens from the authorization code instead of exchanging the code at Google's token endpoint.
2. Google Drive returned a fixed three-file catalog and generated synthetic downloaded content.
3. Google Tasks generated `gtask_*` identifiers without calling Google Tasks.
4. Sync reconciliation injected a hard-coded remote file when no remote state was supplied.
5. Health/capability reporting advertised Docling, FFmpeg, Syncthing and AI seams as if they were operational.
6. Android silently returned fixed demo values when the API was offline, and its Kanban/calendar surfaces were hard-coded.
7. The Android project included a release keystore and fallback signing passwords.
8. Runtime storage defaulted to a repository-relative `.ascend`, so launching from a different working directory selected a different database.
9. Python declared unused async SQLite dependencies even though the database layer is synchronous SQLAlchemy. This also made dependency resolution fail in the supplied execution environment.
10. The TUI `INGEST EMAIL` action ingested a hard-coded sample email instead of user input.
11. Several UI inputs silently replace invalid values with current timestamps or defaults instead of surfacing validation errors.
12. The project expanded into many novelty tool adapters before core Google sync, Android parity, local AI, and robust configuration were complete.

## Revamp priorities

### P0 — trustworthy daily-driver core
- stable per-user configuration and storage;
- tasks, notes, calendar, files, study, search;
- explicit errors and capability states;
- no implicit demo/fake data;
- safe Android signing and network configuration;
- migrations and backups.

### P1 — real integrations
- Google OAuth code exchange/refresh;
- Drive repository folder/catalog/download/upload and reconciliation;
- Google Tasks and Calendar bidirectional mappings;
- llama.cpp OpenAI-compatible chat/search assistance;
- Syncthing/Docling/FFmpeg capability detection and invocation.

### P2 — client parity
- Textual screens backed only by services/repositories;
- Android TODAY/TASKS/NOTES/CALENDAR from live API with explicit offline state;
- mutation queue/offline cache on Android.

### P3 — optional tools
Novelty utilities remain optional and must not expand until P0–P2 acceptance criteria are green.
