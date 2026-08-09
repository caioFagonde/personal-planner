# Ascend setup guide

This guide takes a Linux workstation from a clean clone to a usable Ascend installation. It distinguishes **required core setup** from **optional capabilities**. Ascend must remain usable when optional integrations are absent.

## 0. What runs where

- **Python microlith**: SQLite, vault/indexing, task/note/study/calendar services, FastAPI, CLI, Textual TUI.
- **Obsidian**: optional editor/viewer for the same Markdown vault.
- **Google**: optional OAuth-backed Drive, Tasks, and Calendar connectivity.
- **Syncthing**: optional device-to-device vault synchronization.
- **llama.cpp**: optional local OpenAI-compatible model server.
- **Docling**: optional document extraction for PDF/DOCX/etc.
- **FFmpeg/ffprobe**: optional media inspection/processing.
- **Android**: Kotlin/Compose client that talks to the Ascend API.

The default data locations are stable per-user paths:

```text
~/.local/share/ascend/
├── ascend.db
├── vault/
└── downloads/

~/.config/ascend/
├── google_credentials.json
├── google_tokens.json
└── integrations.json
```

Override them with `ASCEND_HOME`, `ASCEND_VAULT_PATH`, or other `ASCEND_*` settings.

---

## 1. Core Python environment

Do not copy `.venv` between machines. Recreate it locally.

```bash
cd ~/Documentos/github/fun_projects/personal_planner
rm -rf .venv
uv venv --python 3.12
source .venv/bin/activate
uv sync --extra dev
```

You can avoid activation entirely by using `uv run`:

```bash
uv run ascend init
uv run pytest
uv run ascend tui
```

Initialize the data directories/database:

```bash
ascend init
```

Verify the core:

```bash
pytest
ruff check .
mypy src
ascend setup guided
ascend sync status
```

Launch the TUI:

```bash
ascend tui
```

Launch the API in another terminal when Android or OAuth callbacks need it:

```bash
ascend api
```

API default: `http://127.0.0.1:8742`.

---

## 2. TUI navigation

The sidebar and keyboard shortcuts now use one canonical route table:

```text
1 TODAY       daily command surface
2 TASKS       task board and priorities
3 NOTES       Obsidian-compatible vault
4 STUDY       study sessions
5 SYSTEM      health/capabilities
6 CALENDAR    local agenda
7 FILES       indexed files
8 SYNC        Google/Syncthing state
9 TOOLS       local utilities
```

Navigation controls:

- `1`…`9`: jump directly to a section.
- `←`: focus the sidebar.
- `→`: focus the first meaningful control/card in the workspace.
- `[` / `]`: backward/forward through section history.
- `Enter`: open the focused task/note card.
- `c`: quick capture.
- `n`: task.
- `m`: note.
- `a`: calendar event.
- `v`: change the current section's view/filter.
- `?`: setup/help overlay.
- `q`: quit.

The action bar is contextual rather than showing every possible action on every screen.

---

## 3. Obsidian

Ascend does not need an Obsidian plugin. The vault is ordinary Markdown on disk.

Install Obsidian using the official Linux package/AppImage/Flatpak, then open this folder as a vault:

```bash
~/.local/share/ascend/vault
```

If you want an existing vault instead, put its absolute path in `.env`:

```dotenv
ASCEND_VAULT_PATH=/home/caion/path/to/my/obsidian-vault
```

Restart Ascend after changing it. The service reindexes external Markdown changes on startup.

Check:

```bash
ascend note list
ascend note add "Ascend smoke test" --tags setup
ascend search "smoke"
```

Inside the TUI, `e` uses `$EDITOR`/Vim and `o` opens through an `obsidian://` URI.

---

## 4. Google Drive + Tasks + Calendar OAuth

### 4.1 Create a Google Cloud project

In Google Cloud:

1. Create/select a project for Ascend.
2. Enable **Google Drive API**.
3. Enable **Google Tasks API**.
4. Enable **Google Calendar API**.
5. Configure the Google Auth consent screen.
6. Add your Google account as a test user if the app is in testing mode.

Ascend currently asks for Drive, Tasks, and Calendar scopes together.

### 4.2 Create the correct OAuth client

Because Ascend uses a fixed callback handled by FastAPI, create a **Web application** OAuth client and add this exact authorized redirect URI:

```text
http://127.0.0.1:8742/api/v1/sync/google/callback
```

The URI must match exactly.

Save the client ID/secret using either `.env`:

```dotenv
ASCEND_GOOGLE_CLIENT_ID=...
ASCEND_GOOGLE_CLIENT_SECRET=...
ASCEND_GOOGLE_REDIRECT_URI=http://127.0.0.1:8742/api/v1/sync/google/callback
ASCEND_GOOGLE_DRIVE_FOLDER=Ascend
```

or the CLI:

```bash
ascend sync client-id 'YOUR_CLIENT_ID' --secret 'YOUR_CLIENT_SECRET'
```

The CLI stores these outside the repo under `~/.config/ascend/`.

### 4.3 Complete OAuth

Terminal 1 must run the callback server:

```bash
ascend api
```

Terminal 2:

```bash
ascend sync auth --guided
```

Approve the browser consent. Google redirects to the local API, which exchanges and stores the tokens.

Verify:

```bash
ascend sync status
ascend sync catalog
```

### 4.4 Choose the Drive repository folder

```bash
ascend sync drive-folder 'Ascend'
```

This setting is persisted in `~/.config/ascend/integrations.json`.

Drive is currently used as an explicit repository/fetch/sync surface rather than pretending the entire Google Drive filesystem is local.

### 4.5 Google Tasks

Push/update local tasks against the default Google Tasks list:

```bash
ascend sync tasks
```

Current limitation: the adapter is not yet a complete identity-mapped bidirectional task engine; title matching still exists. Treat it as an integration under active hardening, not as the sole copy of critical tasks.

### 4.6 Google Calendar

OAuth/health connectivity is present, but the current core calendar repository remains local/ICS-first. Google Calendar bidirectional event synchronization is **not yet complete**. The TUI no longer fabricates calendar entries: GRID/DAY/LIST render the actual local event repository.

Use local calendar now:

```bash
ascend calendar add "Deep work" \
  --start 2026-08-07T14:00:00 \
  --end   2026-08-07T16:00:00
ascend calendar list
```

ICS import/export is also available through the API/service layer.

---

## 5. Syncthing

Choose **one** operational model.

### Option A — native user service (recommended on a desktop)

Install Syncthing using your distro or Syncthing's official Debian/Ubuntu repository, then:

```bash
systemctl --user enable --now syncthing.service
systemctl --user status syncthing.service
```

The GUI/API normally appears at:

```text
http://127.0.0.1:8384
```

Point a Syncthing folder at the exact Ascend vault path:

```text
~/.local/share/ascend/vault
```

Share that folder with your other computers/devices.

### Option B — Docker Compose

Set an absolute host vault path in `.env`:

```dotenv
ASCEND_VAULT_PATH=/home/caion/.local/share/ascend/vault
```

Then:

```bash
docker compose --profile sync up -d syncthing
```

Open `http://127.0.0.1:8384`, configure devices, and secure the GUI.

Verify from Ascend:

```bash
ascend sync status
```

Ascend now accepts a reachable Syncthing REST endpoint even when no `syncthing` executable exists on the host, which supports the Docker deployment.

**Do not run both native and Docker Syncthing against the same vault.**

---

## 6. llama.cpp local AI

Ascend expects an OpenAI-compatible llama.cpp server at `ASCEND_LLAMA_BASE_URL` (default `http://127.0.0.1:8080`).

### Option A — native llama-server

Build/install llama.cpp, then start a GGUF model:

```bash
llama-server -m /path/to/model.gguf \
  --host 127.0.0.1 \
  --port 8080 \
  --ctx-size 8192
```

Or with a Hugging Face GGUF reference supported by current llama.cpp:

```bash
llama-server -hf <repo/model-GGUF> --host 127.0.0.1 --port 8080
```

### Option B — Docker Compose

Put a GGUF at:

```text
./models/model.gguf
```

or set:

```dotenv
LLAMA_MODEL_FILE=my-model.gguf
ASCEND_LLAMA_BASE_URL=http://127.0.0.1:8080
ASCEND_LLAMA_MODEL=
```

Start:

```bash
docker compose --profile local-ai up -d llama
```

The Compose file uses the official current image namespace:

```text
ghcr.io/ggml-org/llama.cpp:server
```

Verify:

```bash
curl http://127.0.0.1:8080/v1/models
ascend setup guided
ascend ai chat 'Give me a concise status check'
ascend ai chat --notes 'What have I written about sync?'
```

### Model choice

Use the largest **Qwen-family instruct GGUF that fits comfortably in your RAM/VRAM at your desired context**, usually a Q4_K_M/Q5_K_M quantization for a workstation. Do not hardcode a model name into Ascend; keep it configurable because llama.cpp model support and available Qwen releases change quickly.

---

## 7. Docling document ingestion

Docling is intentionally optional because its ML dependencies are much heavier than the Ascend core.

Recommended isolated installation:

```bash
uv tool install docling
```

Or install into the Ascend environment if you prefer:

```bash
uv pip install docling
```

Verify:

```bash
docling --help
ascend sync status
```

Create and execute a document job:

```bash
ascend ingest add /path/to/document.pdf --kind document
ascend ingest list
```

For plain `.md`, `.txt`, `.rst`, `.csv`, `.json`, `.yaml`, and `.yml`, Ascend can use a strict plain-text fallback. Binary office/PDF formats require Docling and fail explicitly if it is missing.

For scanned documents, configure one of Docling's OCR options/extras as needed; do not install every OCR backend by default.

---

## 8. FFmpeg media ingestion

On Debian/Ubuntu:

```bash
sudo apt update
sudo apt install ffmpeg
```

Verify both binaries:

```bash
ffmpeg -version
ffprobe -version
```

Use Ascend:

```bash
ascend ingest add /path/to/audio-or-video.mp4 --kind media
ascend ingest list
```

Current media ingestion records real `ffprobe` metadata. It does not pretend that transcription has happened. Speech-to-text is a separate future capability.

---

## 9. Files

The Files section indexes the configured vault/filesystem surface into SQLite; content remains on disk.

From the API:

```bash
curl -X POST http://127.0.0.1:8742/api/v1/files/index
curl http://127.0.0.1:8742/api/v1/files
```

Google Drive catalog entries are remote metadata until explicitly fetched.

---

## 10. Study sessions

No external service is needed:

```bash
ascend study start 'Algorithms' --notes 'graphs and DP'
ascend study list
ascend study stop
```

The TODAY dashboard uses the durable SQLite study records.

---

## 11. Android client

Requirements for the current Android project:

- JDK 17.
- Android SDK with API 34 available.
- Android Studio or command-line SDK tooling.
- A running Ascend API.

For the emulator, the default API URL is already:

```text
http://10.0.2.2:8742
```

Build:

```bash
cd apps/android
./gradlew testDebugUnitTest
./gradlew assembleDebug
```

For a physical Android phone, `127.0.0.1`/`10.0.2.2` will not reach your computer. Supply your computer's LAN/Tailscale address at build time:

```bash
ASCEND_API_BASE_URL=http://192.168.1.50:8742 ./gradlew assembleDebug
```

If exposing the API beyond localhost, do not treat the current unauthenticated development API as Internet-safe. Prefer a private Tailscale/LAN path and add API authentication before broader exposure.

Release signing requires externally supplied values:

```text
KEYSTORE_PATH
KEYSTORE_PASSWORD
KEY_ALIAS
KEY_PASSWORD
```

No release keystore/password is stored in the repository.

---

## 12. Recommended startup model

For daily use on your workstation:

```text
systemd --user: Syncthing
systemd --user: Ascend API (recommended future unit)
Docker/native:   llama-server only when wanted
interactive:     ascend tui
Obsidian:         same vault directory
Android:          talks to Ascend API over private network
```

Until an Ascend systemd unit is committed, use separate terminals or your preferred terminal multiplexer for `ascend api` and `ascend tui`.

---

## 13. Full verification checklist

```bash
# Python/core
uv sync --extra dev
ascend init
pytest
ruff check .
mypy src

# Runtime health
./scripts/doctor.sh
ascend setup guided
ascend sync status

# TUI
ascend tui

# API
ascend api
curl http://127.0.0.1:8742/api/v1/health
curl http://127.0.0.1:8742/api/v1/today

# Optional integrations
ffprobe -version
docling --help
curl http://127.0.0.1:8080/v1/models
curl http://127.0.0.1:8384/rest/noauth/health

# Android
cd apps/android
./gradlew testDebugUnitTest
./gradlew assembleDebug
```

## 14. Feature truth table

| Capability | State after this revamp | Needs setup |
|---|---|---|
| Tasks | Real SQLite CRUD | No |
| Notes/vault | Real Markdown + SQLite index | No |
| Obsidian opening/editing | Real URI/files | Obsidian optional |
| Study sessions | Real durable records | No |
| Calendar local | Real durable events + dynamic TUI | No |
| ICS | Implemented service/API paths | No |
| File indexing | Real | No |
| Email/message extraction | Conservative explicit parser | No |
| Drive catalog/fetch/Markdown sync | Real Google API | Google OAuth |
| Google Tasks | Real API, partial sync semantics | Google OAuth |
| Google Calendar API | Connectivity/health only; full sync pending | Google OAuth |
| Syncthing health/device sync | Real external service | Syncthing |
| llama.cpp chat | Real OpenAI-compatible HTTP | llama-server + GGUF |
| Docling jobs | Real executable integration | Docling for binary docs |
| FFmpeg media jobs | Real ffprobe integration | FFmpeg |
| Android live dashboard | Real API, no fake fallback | JDK/SDK + API |
| Legacy novelty commands | Not trusted as core | Should be removed/rebuilt |
