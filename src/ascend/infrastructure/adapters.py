from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import urllib.parse
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ascend.domain.models import CalendarEvent, SyncState, Task


class AdapterError(RuntimeError):
    """External integration failed in a user-actionable way."""


class GoogleOAuthAdapter:
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    AUTH_SCOPE = " ".join(
        [
            "https://www.googleapis.com/auth/drive",
            "https://www.googleapis.com/auth/tasks",
            "https://www.googleapis.com/auth/calendar",
            "https://www.googleapis.com/auth/gmail.send",
        ]
    )

    def __init__(
        self,
        token_path: Path,
        creds_path: Path,
        redirect_uri: str,
        client_id: str | None = None,
        client_secret: str | None = None,
    ) -> None:
        self.token_path = token_path
        self.creds_path = creds_path
        self.state_path = token_path.with_name("google_oauth_state")
        self.redirect_uri = redirect_uri
        self.client_id = client_id
        self.client_secret = client_secret

    def _credentials(self) -> tuple[str, str]:
        client_id = self.client_id or os.getenv("ASCEND_GOOGLE_CLIENT_ID")
        client_secret = self.client_secret or os.getenv("ASCEND_GOOGLE_CLIENT_SECRET") or ""
        if self.creds_path.exists():
            try:
                data = json.loads(self.creds_path.read_text(encoding="utf-8"))
                client_id = client_id or data.get("client_id")
                client_secret = client_secret or data.get("client_secret", "")
            except (OSError, json.JSONDecodeError) as exc:
                raise AdapterError(
                    f"Invalid Google credentials file: {self.creds_path}: {exc}"
                ) from exc
        if not client_id:
            raise AdapterError(
                "Google OAuth is not configured. Set ASCEND_GOOGLE_CLIENT_ID (and usually "
                "ASCEND_GOOGLE_CLIENT_SECRET), or run `ascend sync client-id ...`."
            )
        return str(client_id), str(client_secret)

    def is_configured(self) -> bool:
        try:
            self._credentials()
            return True
        except AdapterError:
            return False

    def is_authenticated(self) -> bool:
        tokens = self.get_tokens(raise_on_error=False)
        return bool(tokens and (tokens.get("access_token") or tokens.get("refresh_token")))

    def save_client_credentials(self, client_id: str, client_secret: str = "") -> None:
        if not client_id.strip():
            raise AdapterError("Google client ID cannot be empty")
        self.creds_path.parent.mkdir(parents=True, exist_ok=True)
        self.creds_path.write_text(
            json.dumps(
                {"client_id": client_id.strip(), "client_secret": client_secret.strip()}, indent=2
            ),
            encoding="utf-8",
        )
        os.chmod(self.creds_path, 0o600)

    def get_authorization_url(self) -> str:
        client_id, _ = self._credentials()
        state = secrets.token_urlsafe(32)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(state, encoding="utf-8")
        os.chmod(self.state_path, 0o600)
        params = {
            "client_id": client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": self.AUTH_SCOPE,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
        return f"{self.AUTH_URL}?{urllib.parse.urlencode(params)}"

    def open_browser_for_auth(self) -> str:
        url = self.get_authorization_url()
        webbrowser.open(url)
        return url

    def exchange_code(self, code: str, state: str | None = None) -> dict[str, Any]:
        if not code:
            raise AdapterError("OAuth callback did not include an authorization code")
        if self.state_path.exists():
            expected = self.state_path.read_text(encoding="utf-8").strip()
            if not state or not secrets.compare_digest(expected, state):
                raise AdapterError("Google OAuth state mismatch; authentication was rejected")
        client_id, client_secret = self._credentials()
        payload = {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
        }
        try:
            response = httpx.post(self.TOKEN_URL, data=payload, timeout=20.0)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise AdapterError(f"Google token exchange failed: {exc}") from exc
        tokens = response.json()
        self._save_token_payload(tokens)
        self.state_path.unlink(missing_ok=True)
        return tokens

    def save_tokens(self, access_token: str, refresh_token: str) -> None:
        self._save_token_payload(
            {"access_token": access_token, "refresh_token": refresh_token, "expires_in": 3600}
        )

    def _save_token_payload(self, payload: dict[str, Any]) -> None:
        existing = self.get_tokens(raise_on_error=False) or {}
        now = datetime.now(UTC)
        merged = {**existing, **payload, "updated_at": now.isoformat()}
        if "expires_in" in payload:
            merged["expires_at"] = (now + timedelta(seconds=int(payload["expires_in"]))).isoformat()
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        os.chmod(self.token_path, 0o600)

    def get_tokens(self, raise_on_error: bool = True) -> dict[str, Any] | None:
        if not self.token_path.exists():
            return None
        try:
            return json.loads(self.token_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if raise_on_error:
                raise AdapterError(f"Invalid Google token file: {self.token_path}: {exc}") from exc
            return None

    def get_access_token(self) -> str:
        tokens = self.get_tokens()
        if not tokens:
            raise AdapterError("Google account is not authenticated")
        expires_at = tokens.get("expires_at")
        if expires_at:
            try:
                expires = datetime.fromisoformat(str(expires_at))
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=UTC)
                if expires <= datetime.now(UTC) + timedelta(seconds=60):
                    return self.refresh_access_token()
            except ValueError:
                pass
        access = tokens.get("access_token")
        if access:
            return str(access)
        return self.refresh_access_token()

    def refresh_access_token(self) -> str:
        tokens = self.get_tokens()
        refresh = (tokens or {}).get("refresh_token")
        if not refresh:
            raise AdapterError("Google refresh token is unavailable; authenticate again")
        client_id, client_secret = self._credentials()
        try:
            response = httpx.post(
                self.TOKEN_URL,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                },
                timeout=20.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise AdapterError(f"Google token refresh failed: {exc}") from exc
        payload = response.json()
        payload.setdefault("refresh_token", refresh)
        self._save_token_payload(payload)
        return str(payload["access_token"])

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {self.get_access_token()}"
        try:
            response = httpx.request(method, url, headers=headers, timeout=30.0, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500]
            raise AdapterError(f"Google API returned {exc.response.status_code}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise AdapterError(f"Google API request failed: {exc}") from exc


class GoogleDriveCatalogAdapter:
    API = "https://www.googleapis.com/drive/v3"
    UPLOAD_API = "https://www.googleapis.com/upload/drive/v3/files"

    def __init__(self, oauth: GoogleOAuthAdapter, repository_folder: str, downloads_path: Path):
        self.oauth = oauth
        self.repository_folder = repository_folder.strip() or "Ascend"
        self.downloads_path = downloads_path
        self.downloads_path.mkdir(parents=True, exist_ok=True)

    @property
    def name(self) -> str:
        return "google_drive"

    def set_repository_folder(self, folder_name: str) -> str:
        folder = folder_name.strip()
        if not folder:
            raise AdapterError("Drive repository folder cannot be empty")
        self.repository_folder = folder
        return folder

    def check_health(self) -> SyncState:
        if not self.oauth.is_configured():
            return SyncState(
                adapter_name=self.name,
                status="unconfigured",
                details="OAuth client credentials missing",
            )
        if not self.oauth.is_authenticated():
            return SyncState(
                adapter_name=self.name,
                status="unauthenticated",
                details="OAuth configured; account not connected",
            )
        try:
            self.oauth.request("GET", f"{self.API}/about", params={"fields": "user(displayName)"})
            return SyncState(
                adapter_name=self.name,
                status="online",
                details=f"Connected; repository folder '{self.repository_folder}'",
            )
        except AdapterError as exc:
            return SyncState(adapter_name=self.name, status="error", details=str(exc))

    def _find_folder_id(self, create: bool = False) -> str | None:
        escaped = self.repository_folder.replace("'", "\\'")
        q = f"name = '{escaped}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        data = self.oauth.request(
            "GET", f"{self.API}/files", params={"q": q, "fields": "files(id,name)", "pageSize": 10}
        ).json()
        files = data.get("files", [])
        if files:
            return str(files[0]["id"])
        if not create:
            return None
        created = self.oauth.request(
            "POST",
            f"{self.API}/files",
            json={"name": self.repository_folder, "mimeType": "application/vnd.google-apps.folder"},
            params={"fields": "id"},
        ).json()
        return str(created["id"])

    def list_remote_catalog(self) -> list[dict[str, Any]]:
        folder_id = self._find_folder_id(create=True)
        if not folder_id:
            return []
        q = f"'{folder_id}' in parents and trashed = false"
        fields = "nextPageToken,files(id,name,mimeType,size,modifiedTime,md5Checksum,version)"
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"q": q, "fields": fields, "pageSize": 1000}
            if page_token:
                params["pageToken"] = page_token
            data = self.oauth.request("GET", f"{self.API}/files", params=params).json()
            for item in data.get("files", []):
                local = self.downloads_path / str(item.get("name", "unnamed"))
                items.append(
                    {
                        "id": item["id"],
                        "name": item.get("name", "unnamed"),
                        "mime_type": item.get("mimeType", "application/octet-stream"),
                        "size_bytes": int(item.get("size", 0) or 0),
                        "modified_at": item.get("modifiedTime"),
                        "hash": item.get("md5Checksum") or str(item.get("version", "")),
                        "is_downloaded": local.exists(),
                    }
                )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return items

    def fetch_file_content(self, file_id: str) -> dict[str, Any]:
        meta = self.oauth.request(
            "GET", f"{self.API}/files/{file_id}", params={"fields": "id,name,mimeType,modifiedTime"}
        ).json()
        mime = str(meta.get("mimeType", ""))
        if mime.startswith("application/vnd.google-apps."):
            export_mime = "text/plain"
            response = self.oauth.request(
                "GET", f"{self.API}/files/{file_id}/export", params={"mimeType": export_mime}
            )
            suffix = ".txt"
        else:
            response = self.oauth.request(
                "GET", f"{self.API}/files/{file_id}", params={"alt": "media"}
            )
            suffix = Path(str(meta.get("name", "download"))).suffix
        filename = Path(str(meta.get("name", file_id))).name
        if not filename.endswith(suffix) and suffix:
            filename += suffix
        destination = (self.downloads_path / filename).resolve()
        if (
            self.downloads_path.resolve() not in destination.parents
            and destination != self.downloads_path.resolve()
        ):
            raise AdapterError("Unsafe Google Drive filename")
        destination.write_bytes(response.content)
        return {
            "id": file_id,
            "status": "downloaded",
            "name": filename,
            "local_path": str(destination),
            "size_bytes": destination.stat().st_size,
            "downloaded_at": datetime.now(UTC).isoformat(),
        }

    def read_markdown_for_sync(self, file_id: str) -> dict[str, str]:
        meta = self.oauth.request(
            "GET", f"{self.API}/files/{file_id}", params={"fields": "id,name,mimeType"}
        ).json()
        name = Path(str(meta.get("name", file_id))).name
        mime = str(meta.get("mimeType", ""))
        if mime.startswith("application/vnd.google-apps."):
            response = self.oauth.request(
                "GET", f"{self.API}/files/{file_id}/export", params={"mimeType": "text/plain"}
            )
        else:
            response = self.oauth.request(
                "GET", f"{self.API}/files/{file_id}", params={"alt": "media"}
            )
        content = response.content.decode("utf-8", errors="replace")
        import hashlib

        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return {"id": file_id, "path": name, "hash": digest, "content": content}

    def upload_markdown(self, local_path: Path, remote_id: str | None = None) -> dict[str, Any]:
        folder_id = self._find_folder_id(create=True)
        metadata: dict[str, Any] = {"name": local_path.name}
        if remote_id is None and folder_id:
            metadata["parents"] = [folder_id]
        files = {
            "metadata": (None, json.dumps(metadata), "application/json; charset=UTF-8"),
            "file": (local_path.name, local_path.read_bytes(), "text/markdown; charset=UTF-8"),
        }
        if remote_id:
            url = f"{self.UPLOAD_API}/{remote_id}"
            method = "PATCH"
        else:
            url = self.UPLOAD_API
            method = "POST"
        return self.oauth.request(
            method,
            url,
            params={"uploadType": "multipart", "fields": "id,name,modifiedTime"},
            files=files,
        ).json()


class GoogleTasksAdapter:
    API = "https://tasks.googleapis.com/tasks/v1"

    def __init__(self, oauth: GoogleOAuthAdapter):
        self.oauth = oauth

    @property
    def name(self) -> str:
        return "google_tasks"

    def check_health(self) -> SyncState:
        if not self.oauth.is_authenticated():
            return SyncState(
                adapter_name=self.name,
                status="unconfigured",
                details="Google account not connected",
            )
        try:
            self.oauth.request("GET", f"{self.API}/users/@me/lists", params={"maxResults": 1})
            return SyncState(
                adapter_name=self.name, status="online", details="Google Tasks API reachable"
            )
        except AdapterError as exc:
            return SyncState(adapter_name=self.name, status="error", details=str(exc))

    def sync_tasks(self, local_tasks: list[Task]) -> list[dict[str, Any]]:
        remote = (
            self.oauth.request(
                "GET",
                f"{self.API}/lists/@default/tasks",
                params={"showCompleted": "true", "maxResults": 100},
            )
            .json()
            .get("items", [])
        )
        by_title = {str(item.get("title", "")): item for item in remote}
        results: list[dict[str, Any]] = []
        for task in local_tasks:
            payload: dict[str, Any] = {
                "title": task.title,
                "status": "completed" if task.status.value == "done" else "needsAction",
            }
            if task.due_date:
                due = task.due_date
                if "T" not in due:
                    due = f"{due}T00:00:00.000Z"
                payload["due"] = due
            existing = by_title.get(task.title)
            if existing:
                item = self.oauth.request(
                    "PATCH", f"{self.API}/lists/@default/tasks/{existing['id']}", json=payload
                ).json()
            else:
                item = self.oauth.request(
                    "POST", f"{self.API}/lists/@default/tasks", json=payload
                ).json()
            results.append(item)
        return results


class GoogleCalendarAdapter:
    API = "https://www.googleapis.com/calendar/v3"

    def __init__(self, oauth: GoogleOAuthAdapter):
        self.oauth = oauth

    @property
    def name(self) -> str:
        return "google_calendar"

    def check_health(self) -> SyncState:
        if not self.oauth.is_authenticated():
            return SyncState(
                adapter_name=self.name,
                status="unconfigured",
                details="Google account not connected",
            )
        try:
            self.oauth.request("GET", f"{self.API}/users/me/calendarList", params={"maxResults": 1})
            return SyncState(
                adapter_name=self.name, status="online", details="Google Calendar API reachable"
            )
        except AdapterError as exc:
            return SyncState(adapter_name=self.name, status="error", details=str(exc))

    def list_calendars(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {"maxResults": 250}
            if page_token:
                params["pageToken"] = page_token
            data = self.oauth.request(
                "GET", f"{self.API}/users/me/calendarList", params=params
            ).json()
            items.extend(data.get("items", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return items

    def list_events(
        self,
        calendar_id: str = "primary",
        sync_token: str | None = None,
        time_min: str | None = None,
        time_max: str | None = None,
        max_results: int = 2500,
    ) -> dict[str, Any]:
        all_items: list[dict[str, Any]] = []
        params: dict[str, Any] = {"maxResults": min(max_results, 2500), "singleEvents": "true"}
        if sync_token:
            params["syncToken"] = sync_token
        else:
            if time_min:
                params["timeMin"] = time_min
            if time_max:
                params["timeMax"] = time_max
        page_token: str | None = None
        next_sync_token: str | None = None
        while True:
            if page_token:
                params["pageToken"] = page_token
            try:
                data = self.oauth.request(
                    "GET",
                    f"{self.API}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events",
                    params=params,
                ).json()
            except AdapterError as exc:
                if "410" in str(exc) and sync_token:
                    params.pop("syncToken", None)
                    if time_min:
                        params["timeMin"] = time_min
                    continue
                raise
            all_items.extend(data.get("items", []))
            page_token = data.get("nextPageToken")
            next_sync_token = data.get("nextSyncToken") or next_sync_token
            if not page_token:
                break
        return {"items": all_items, "nextSyncToken": next_sync_token}

    def get_event(self, calendar_id: str, event_id: str) -> dict[str, Any]:
        return self.oauth.request(
            "GET",
            f"{self.API}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events/{urllib.parse.quote(event_id, safe='')}",
        ).json()

    def create_event(self, calendar_id: str, event_body: dict[str, Any]) -> dict[str, Any]:
        return self.oauth.request(
            "POST",
            f"{self.API}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events",
            json=event_body,
        ).json()

    def update_event(
        self, calendar_id: str, event_id: str, event_body: dict[str, Any]
    ) -> dict[str, Any]:
        return self.oauth.request(
            "PATCH",
            f"{self.API}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events/{urllib.parse.quote(event_id, safe='')}",
            json=event_body,
        ).json()

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self.oauth.request(
            "DELETE",
            f"{self.API}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events/{urllib.parse.quote(event_id, safe='')}",
        )


class GmailSendingAdapter:
    API = "https://gmail.googleapis.com/gmail/v1"

    def __init__(self, oauth: GoogleOAuthAdapter):
        self.oauth = oauth

    @property
    def name(self) -> str:
        return "gmail"

    def check_health(self) -> SyncState:
        if not self.oauth.is_authenticated():
            return SyncState(
                adapter_name=self.name,
                status="unconfigured",
                details="Google account not connected",
            )
        return SyncState(
            adapter_name=self.name, status="available", details="Gmail sending ready (OAuth)"
        )

    def send_email(
        self, to: str, subject: str, body: str, from_addr: str | None = None
    ) -> dict[str, Any]:
        import base64
        from email.mime.text import MIMEText

        msg = MIMEText(body, "plain", "utf-8")
        msg["To"] = to
        msg["Subject"] = subject
        if from_addr:
            msg["From"] = from_addr
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        result = self.oauth.request(
            "POST",
            f"{self.API}/users/me/messages/send",
            json={"raw": raw},
        ).json()
        return {
            "message_id": result.get("id", ""),
            "thread_id": result.get("threadId", ""),
            "status": "sent",
        }


class LlamaCppAdapter:
    def __init__(self, base_url: str, model: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.model = model

    @property
    def name(self) -> str:
        return "llama_cpp"

    def check_health(self) -> SyncState:
        try:
            response = httpx.get(f"{self.base_url}/v1/models", timeout=1.5)
            response.raise_for_status()
            models = response.json().get("data", [])
            names = ", ".join(str(m.get("id", "unknown")) for m in models[:3]) or "model loaded"
            return SyncState(
                adapter_name=self.name, status="online", details=f"{self.base_url}: {names}"
            )
        except Exception as exc:
            return SyncState(
                adapter_name=self.name, status="offline", details=f"{self.base_url}: {exc}"
            )

    def chat(self, prompt: str, system: str | None = None) -> str:
        if not prompt.strip():
            raise AdapterError("Prompt cannot be empty")
        model = self.model
        if not model:
            try:
                data = httpx.get(f"{self.base_url}/v1/models", timeout=3.0).json().get("data", [])
                if data:
                    model = str(data[0].get("id"))
            except Exception:
                model = None
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload: dict[str, Any] = {"messages": messages, "temperature": 0.2, "stream": False}
        if model:
            payload["model"] = model
        try:
            response = httpx.post(
                f"{self.base_url}/v1/chat/completions", json=payload, timeout=120.0
            )
            response.raise_for_status()
            return str(response.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, TypeError) as exc:
            raise AdapterError(f"llama.cpp chat request failed: {exc}") from exc


class ExecutableAdapter:
    def __init__(self, name: str, executable: str):
        self._name = name
        self.executable = executable

    @property
    def name(self) -> str:
        return self._name

    def check_health(self) -> SyncState:
        path = shutil.which(self.executable)
        if path:
            return SyncState(adapter_name=self.name, status="available", details=path)
        return SyncState(
            adapter_name=self.name,
            status="unavailable",
            details=f"'{self.executable}' not found on PATH",
        )


class SyncthingAdapter:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    @property
    def name(self) -> str:
        return "syncthing"

    def check_health(self) -> SyncState:
        # The REST endpoint is authoritative: Syncthing may run in Docker rather
        # than as a host executable. Only use PATH presence as additional detail.
        try:
            response = httpx.get(f"{self.base_url}/rest/noauth/health", timeout=1.5)
            response.raise_for_status()
            runtime = "host executable" if shutil.which("syncthing") else "remote/container service"
            return SyncState(
                adapter_name=self.name,
                status="online",
                details=f"{self.base_url} ({runtime})",
            )
        except Exception as exc:
            if shutil.which("syncthing"):
                return SyncState(
                    adapter_name=self.name,
                    status="offline",
                    details=f"host executable installed; REST API unavailable at {self.base_url}: {exc}",
                )
            return SyncState(
                adapter_name=self.name,
                status="unavailable",
                details=f"no host executable and REST API unavailable at {self.base_url}: {exc}",
            )


class EmailIngestionWorker:
    """Conservative parser for explicitly-marked tasks and dated meetings in pasted email text."""

    DATE_PATTERN = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")

    def process_email(self, email_text: str) -> tuple[list[Task], list[CalendarEvent]]:
        extracted_tasks: list[Task] = []
        extracted_events: list[CalendarEvent] = []
        lines = email_text.splitlines()
        now = datetime.now(UTC)
        dates = self.DATE_PATTERN.findall(email_text)
        if dates and ("meeting" in email_text.lower() or "call" in email_text.lower()):
            start_dt = datetime.fromisoformat(dates[0]).replace(tzinfo=UTC)
            extracted_events.append(
                CalendarEvent(
                    summary=(lines[0].removeprefix("Subject:").strip() if lines else "Email event"),
                    description=email_text[:2000],
                    start_time=start_dt,
                    end_time=start_dt + timedelta(hours=1),
                    location=None,
                    tags=["email_ingested"],
                    source="email_ingest",
                )
            )
        for line in lines:
            raw = line.strip()
            lowered = raw.lower()
            if (
                raw.startswith("- [ ]")
                or lowered.startswith("todo:")
                or lowered.startswith("action:")
            ):
                title = re.sub(
                    r"^(?:- \[ \]|todo:|action:)\s*", "", raw, flags=re.IGNORECASE
                ).strip()
                if title:
                    extracted_tasks.append(Task(title=title, tags=["email_action"]))
        return extracted_tasks, extracted_events


def open_note_in_vim(note_path: Path) -> bool:
    editor = os.getenv("EDITOR", "vim")
    try:
        completed = subprocess.run([editor, str(note_path)], check=False)
        return completed.returncode == 0
    except OSError:
        return False


def open_note_in_obsidian(vault_name: str, note_filename: str) -> str:
    uri = (
        "obsidian://open?vault="
        f"{urllib.parse.quote(vault_name)}&file={urllib.parse.quote(note_filename)}"
    )
    webbrowser.open(uri)
    return uri
