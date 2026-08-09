# Ascend

**Start here:** [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) for full installation and integration setup.

Ascend is a local-first personal operations microlith: Markdown/Obsidian notes, tasks, calendar, files, study sessions, safe synchronization, and local AI across a Textual terminal application and a Kotlin/Compose Android client.

## Current architecture

- **Core:** Python, FastAPI, Typer, SQLAlchemy + SQLite WAL.
- **TUI:** Textual/Rich, keyboard-first green-glass interface.
- **Android:** Kotlin + Jetpack Compose, reading live `/api/v1` data. API failure is shown explicitly; production code does not substitute demo data.
- **Notes:** ordinary Markdown files in a configurable vault. Externally-created/edited Markdown is re-indexed so Obsidian/Syncthing changes become visible.
- **Google:** real OAuth authorization-code exchange/refresh plus Drive catalog/download/upload primitives and Google Tasks API calls. Credentials are not bundled.
- **Optional services:** llama.cpp and Syncthing via Docker Compose; Docling/FFmpeg are detected at runtime.

Read `docs/REVAMP_AUDIT.md` for the audit of the generated version and `AGENTS.md` for engineering invariants.

## Bootstrap

```bash
cp .env.example .env
./scripts/doctor.sh
make bootstrap
```

Ascend defaults to stable per-user XDG locations instead of a working-directory-relative database. Override them when desired:

```bash
export ASCEND_HOME="$HOME/.local/share/ascend"
export ASCEND_VAULT_PATH="$HOME/Documents/Obsidian/Ascend"
```

Run the core:

```bash
make run-api
```

Run the terminal UI:

```bash
make run-tui
```

Use `ascend seed-demo` only when you explicitly want demo fixtures.

## Google connection

Create an OAuth client in Google Cloud with the APIs/scopes you intend to use, then configure the client ID/secret through `.env` or:

```bash
ascend sync client-id 'YOUR_CLIENT_ID' --secret 'YOUR_CLIENT_SECRET'
ascend sync auth --guided
```

The configured redirect URI must match `ASCEND_GOOGLE_REDIRECT_URI` (default `http://127.0.0.1:8742/api/v1/sync/google/callback`), and the API must be running while completing browser authentication.

No catalog, token, synchronization result, or health state is fabricated when Google is not configured.

## Android

The emulator default core URL is `http://10.0.2.2:8742`. Override it at build time:

```bash
cd apps/android
./gradlew assembleDebug -PASCEND_API_BASE_URL=http://192.168.1.10:8742
```

For physical devices, bind the API to an appropriate LAN interface only when you understand the network exposure and configure Android to use that address.

Release signing requires explicit environment variables; the repository contains no release keystore or default signing password:

```bash
export KEYSTORE_PATH=/secure/path/ascend-release.jks
export KEYSTORE_PASSWORD='...'
export KEY_ALIAS='...'
export KEY_PASSWORD='...'
./scripts/build_signed_apk.sh
```

## Validation

```bash
make check
make test
```

The revamp audit records any checks that could not be executed in a restricted environment rather than claiming them as successful.
