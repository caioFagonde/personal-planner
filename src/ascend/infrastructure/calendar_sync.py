from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from ascend.domain.models import (
    CalendarAccount,
    CalendarEvent,
    CalendarEventLink,
    CalendarProvider,
    CalendarSyncCursor,
    generate_id,
)
from ascend.infrastructure.adapters import AdapterError, GoogleCalendarAdapter
from ascend.infrastructure.database import (
    CalendarAccountModel,
    CalendarEventLinkModel,
    CalendarEventModel,
    CalendarSyncCursorModel,
    DatabaseManager,
)

logger = logging.getLogger(__name__)


class CalendarAccountRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, m: CalendarAccountModel) -> CalendarAccount:
        return CalendarAccount(
            id=str(m.id),
            provider=CalendarProvider(m.provider),
            email=str(m.email),
            display_name=str(m.display_name),
            is_active=bool(m.is_active),
            created_at=m.created_at.replace(tzinfo=UTC),
            updated_at=m.updated_at.replace(tzinfo=UTC),
        )

    def upsert(self, account: CalendarAccount) -> CalendarAccount:
        with self.db.get_session() as session:
            existing = (
                session.query(CalendarAccountModel)
                .filter(
                    CalendarAccountModel.provider == account.provider.value,
                    CalendarAccountModel.email == account.email,
                )
                .first()
            )
            if existing:
                existing.display_name = account.display_name
                existing.is_active = account.is_active
                existing.updated_at = datetime.now(UTC).replace(tzinfo=None)
                session.commit()
                return self._to_domain(existing)
            model = CalendarAccountModel(
                id=account.id,
                provider=account.provider.value,
                email=account.email,
                display_name=account.display_name,
                is_active=account.is_active,
                created_at=account.created_at.replace(tzinfo=None),
                updated_at=account.updated_at.replace(tzinfo=None),
            )
            session.add(model)
            session.commit()
            return self._to_domain(model)

    def get(self, account_id: str) -> CalendarAccount | None:
        with self.db.get_session() as session:
            m = (
                session.query(CalendarAccountModel)
                .filter(CalendarAccountModel.id == account_id)
                .first()
            )
            return self._to_domain(m) if m else None

    def get_by_provider_email(self, provider: str, email: str) -> CalendarAccount | None:
        with self.db.get_session() as session:
            m = (
                session.query(CalendarAccountModel)
                .filter(
                    CalendarAccountModel.provider == provider,
                    CalendarAccountModel.email == email,
                )
                .first()
            )
            return self._to_domain(m) if m else None

    def list_all(self) -> list[CalendarAccount]:
        with self.db.get_session() as session:
            models = (
                session.query(CalendarAccountModel)
                .order_by(CalendarAccountModel.created_at.asc())
                .all()
            )
            return [self._to_domain(m) for m in models]

    def list_active(self) -> list[CalendarAccount]:
        with self.db.get_session() as session:
            models = (
                session.query(CalendarAccountModel)
                .filter(
                    CalendarAccountModel.is_active == True  # noqa: E712
                )
                .all()
            )
            return [self._to_domain(m) for m in models]


class CalendarEventLinkRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def _to_domain(self, m: CalendarEventLinkModel) -> CalendarEventLink:
        return CalendarEventLink(
            id=str(m.id),
            local_event_id=str(m.local_event_id),
            provider=CalendarProvider(m.provider),
            account_id=str(m.account_id),
            remote_calendar_id=str(m.remote_calendar_id),
            remote_event_id=str(m.remote_event_id),
            etag=m.etag,
            remote_updated_at=m.remote_updated_at.replace(tzinfo=UTC)
            if m.remote_updated_at
            else None,
            local_updated_at=m.local_updated_at.replace(tzinfo=UTC) if m.local_updated_at else None,
            sync_state=str(m.sync_state),
        )

    def upsert_by_remote(
        self,
        provider: CalendarProvider,
        account_id: str,
        remote_calendar_id: str,
        remote_event_id: str,
        local_event_id: str,
        etag: str | None = None,
        remote_updated_at: datetime | None = None,
    ) -> CalendarEventLink:
        with self.db.get_session() as session:
            existing = (
                session.query(CalendarEventLinkModel)
                .filter(
                    CalendarEventLinkModel.provider == provider.value,
                    CalendarEventLinkModel.account_id == account_id,
                    CalendarEventLinkModel.remote_event_id == remote_event_id,
                )
                .first()
            )
            now = datetime.now(UTC).replace(tzinfo=None)
            if existing:
                existing.local_event_id = local_event_id
                existing.etag = etag
                existing.remote_updated_at = (
                    remote_updated_at.replace(tzinfo=None) if remote_updated_at else None
                )
                existing.local_updated_at = now
                existing.sync_state = "synced"
                session.commit()
                return self._to_domain(existing)
            model = CalendarEventLinkModel(
                id=generate_id(),
                local_event_id=local_event_id,
                provider=provider.value,
                account_id=account_id,
                remote_calendar_id=remote_calendar_id,
                remote_event_id=remote_event_id,
                etag=etag,
                remote_updated_at=remote_updated_at.replace(tzinfo=None)
                if remote_updated_at
                else None,
                local_updated_at=now,
                sync_state="synced",
            )
            session.add(model)
            session.commit()
            return self._to_domain(model)

    def find_by_remote(
        self, provider: str, account_id: str, remote_event_id: str
    ) -> CalendarEventLink | None:
        with self.db.get_session() as session:
            m = (
                session.query(CalendarEventLinkModel)
                .filter(
                    CalendarEventLinkModel.provider == provider,
                    CalendarEventLinkModel.account_id == account_id,
                    CalendarEventLinkModel.remote_event_id == remote_event_id,
                )
                .first()
            )
            return self._to_domain(m) if m else None

    def find_by_local(self, local_event_id: str) -> list[CalendarEventLink]:
        with self.db.get_session() as session:
            models = (
                session.query(CalendarEventLinkModel)
                .filter(
                    CalendarEventLinkModel.local_event_id == local_event_id,
                )
                .all()
            )
            return [self._to_domain(m) for m in models]

    def delete_by_remote(self, provider: str, account_id: str, remote_event_id: str) -> None:
        with self.db.get_session() as session:
            session.query(CalendarEventLinkModel).filter(
                CalendarEventLinkModel.provider == provider,
                CalendarEventLinkModel.account_id == account_id,
                CalendarEventLinkModel.remote_event_id == remote_event_id,
            ).delete()
            session.commit()


class CalendarSyncCursorRepository:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def get(self, account_id: str, calendar_id: str = "primary") -> CalendarSyncCursor | None:
        with self.db.get_session() as session:
            m = (
                session.query(CalendarSyncCursorModel)
                .filter(
                    CalendarSyncCursorModel.account_id == account_id,
                    CalendarSyncCursorModel.calendar_id == calendar_id,
                )
                .first()
            )
            if not m:
                return None
            return CalendarSyncCursor(
                account_id=str(m.account_id),
                calendar_id=str(m.calendar_id),
                sync_token=m.sync_token,
                page_token=m.page_token,
                last_sync_at=m.last_sync_at.replace(tzinfo=UTC) if m.last_sync_at else None,
            )

    def save(self, cursor: CalendarSyncCursor) -> CalendarSyncCursor:
        with self.db.get_session() as session:
            existing = (
                session.query(CalendarSyncCursorModel)
                .filter(
                    CalendarSyncCursorModel.account_id == cursor.account_id,
                    CalendarSyncCursorModel.calendar_id == cursor.calendar_id,
                )
                .first()
            )
            now = datetime.now(UTC).replace(tzinfo=None)
            if existing:
                existing.sync_token = cursor.sync_token
                existing.page_token = cursor.page_token
                existing.last_sync_at = now
                session.commit()
            else:
                model = CalendarSyncCursorModel(
                    account_id=cursor.account_id,
                    calendar_id=cursor.calendar_id,
                    sync_token=cursor.sync_token,
                    page_token=cursor.page_token,
                    last_sync_at=now,
                )
                session.add(model)
                session.commit()
            return CalendarSyncCursor(
                account_id=cursor.account_id,
                calendar_id=cursor.calendar_id,
                sync_token=cursor.sync_token,
                page_token=cursor.page_token,
                last_sync_at=datetime.now(UTC),
            )


class GoogleCalendarSyncEngine:
    def __init__(
        self,
        adapter: GoogleCalendarAdapter,
        db: DatabaseManager,
        account_repo: CalendarAccountRepository,
        link_repo: CalendarEventLinkRepository,
        cursor_repo: CalendarSyncCursorRepository,
    ):
        self.adapter = adapter
        self.db = db
        self.account_repo = account_repo
        self.link_repo = link_repo
        self.cursor_repo = cursor_repo

    def ensure_account(self, email: str, display_name: str = "") -> CalendarAccount:
        existing = self.account_repo.get_by_provider_email("google", email)
        if existing:
            return existing
        return self.account_repo.upsert(
            CalendarAccount(
                provider=CalendarProvider.GOOGLE,
                email=email,
                display_name=display_name or email,
            )
        )

    def discover_account_email(self) -> str:
        try:
            data = self.adapter.oauth.request(
                "GET",
                "https://www.googleapis.com/oauth2/v2/userinfo",
            ).json()
            return str(data.get("email", ""))
        except AdapterError:
            return ""

    def sync_pull(
        self,
        account: CalendarAccount,
        calendar_id: str = "primary",
        full_sync: bool = False,
    ) -> dict[str, int]:
        cursor = self.cursor_repo.get(account.id, calendar_id)
        sync_token = None if full_sync else (cursor.sync_token if cursor else None)

        time_min = None
        if not sync_token:
            time_min = (datetime.now(UTC) - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")

        result = self.adapter.list_events(
            calendar_id=calendar_id,
            sync_token=sync_token,
            time_min=time_min,
        )

        created = 0
        updated = 0
        deleted = 0

        for item in result.get("items", []):
            event_id = str(item.get("id", ""))
            status = str(item.get("status", "confirmed"))

            if status == "cancelled":
                link = self.link_repo.find_by_remote("google", account.id, event_id)
                if link:
                    self._delete_local_event(link.local_event_id)
                    self.link_repo.delete_by_remote("google", account.id, event_id)
                    deleted += 1
                continue

            local_event = self._google_item_to_local(item, account, calendar_id)
            link = self.link_repo.find_by_remote("google", account.id, event_id)
            if link:
                self._update_local_event(link.local_event_id, local_event)
                self.link_repo.upsert_by_remote(
                    provider=CalendarProvider.GOOGLE,
                    account_id=account.id,
                    remote_calendar_id=calendar_id,
                    remote_event_id=event_id,
                    local_event_id=link.local_event_id,
                    etag=item.get("etag"),
                    remote_updated_at=_parse_gcal_datetime(item.get("updated")),
                )
                updated += 1
            else:
                saved_id = self._create_local_event(local_event)
                self.link_repo.upsert_by_remote(
                    provider=CalendarProvider.GOOGLE,
                    account_id=account.id,
                    remote_calendar_id=calendar_id,
                    remote_event_id=event_id,
                    local_event_id=saved_id,
                    etag=item.get("etag"),
                    remote_updated_at=_parse_gcal_datetime(item.get("updated")),
                )
                created += 1

        next_sync_token = result.get("nextSyncToken")
        if next_sync_token:
            self.cursor_repo.save(
                CalendarSyncCursor(
                    account_id=account.id,
                    calendar_id=calendar_id,
                    sync_token=next_sync_token,
                )
            )

        return {"created": created, "updated": updated, "deleted": deleted}

    def push_event(
        self,
        local_event_id: str,
        account: CalendarAccount,
        calendar_id: str = "primary",
    ) -> CalendarEventLink:
        event = self._get_local_event(local_event_id)
        if not event:
            raise AdapterError(f"Local event {local_event_id} not found")

        links = self.link_repo.find_by_local(local_event_id)
        google_link = next(
            (
                lnk
                for lnk in links
                if lnk.provider == CalendarProvider.GOOGLE and lnk.account_id == account.id
            ),
            None,
        )

        body = self._local_to_google_body(event)
        if google_link:
            result = self.adapter.update_event(calendar_id, google_link.remote_event_id, body)
        else:
            result = self.adapter.create_event(calendar_id, body)

        return self.link_repo.upsert_by_remote(
            provider=CalendarProvider.GOOGLE,
            account_id=account.id,
            remote_calendar_id=calendar_id,
            remote_event_id=str(result["id"]),
            local_event_id=local_event_id,
            etag=result.get("etag"),
            remote_updated_at=_parse_gcal_datetime(result.get("updated")),
        )

    def delete_remote_event(
        self,
        local_event_id: str,
        account: CalendarAccount,
        calendar_id: str = "primary",
    ) -> None:
        links = self.link_repo.find_by_local(local_event_id)
        google_link = next(
            (
                lnk
                for lnk in links
                if lnk.provider == CalendarProvider.GOOGLE and lnk.account_id == account.id
            ),
            None,
        )
        if google_link:
            try:
                self.adapter.delete_event(calendar_id, google_link.remote_event_id)
            except AdapterError:
                logger.warning("Failed to delete remote event %s", google_link.remote_event_id)
            self.link_repo.delete_by_remote("google", account.id, google_link.remote_event_id)

    def _google_item_to_local(
        self, item: dict[str, Any], account: CalendarAccount, calendar_id: str
    ) -> CalendarEvent:
        start_raw = item.get("start", {})
        end_raw = item.get("end", {})
        all_day = "date" in start_raw and "dateTime" not in start_raw
        if all_day:
            start_time = datetime.fromisoformat(start_raw["date"]).replace(tzinfo=UTC)
            end_time = datetime.fromisoformat(end_raw.get("date", start_raw["date"])).replace(
                tzinfo=UTC
            )
        else:
            start_time = datetime.fromisoformat(str(start_raw.get("dateTime", "")))
            end_time = datetime.fromisoformat(str(end_raw.get("dateTime", "")))
        if start_time.tzinfo is None:
            start_time = start_time.replace(tzinfo=UTC)
        if end_time.tzinfo is None:
            end_time = end_time.replace(tzinfo=UTC)
        tz = str(start_raw.get("timeZone", "UTC"))
        recurrence_list = item.get("recurrence", [])
        recurrence = ";".join(recurrence_list) if recurrence_list else None

        return CalendarEvent(
            summary=str(item.get("summary", "(No title)")),
            description=item.get("description"),
            start_time=start_time,
            end_time=end_time,
            location=item.get("location"),
            all_day=all_day,
            recurrence=recurrence,
            timezone=tz,
            calendar_id=calendar_id,
            account_id=account.id,
            source="google",
            tags=["google"],
        )

    def _local_to_google_body(self, event: CalendarEvent) -> dict[str, Any]:
        body: dict[str, Any] = {
            "summary": event.summary,
        }
        if event.description:
            body["description"] = event.description
        if event.location:
            body["location"] = event.location
        if event.all_day:
            body["start"] = {"date": event.start_time.strftime("%Y-%m-%d")}
            body["end"] = {"date": event.end_time.strftime("%Y-%m-%d")}
        else:
            body["start"] = {"dateTime": event.start_time.isoformat(), "timeZone": event.timezone}
            body["end"] = {"dateTime": event.end_time.isoformat(), "timeZone": event.timezone}
        return body

    def _create_local_event(self, event: CalendarEvent) -> str:
        with self.db.get_session() as session:
            model = CalendarEventModel(
                id=event.id,
                summary=event.summary,
                description=event.description,
                start_time=event.start_time.replace(tzinfo=None),
                end_time=event.end_time.replace(tzinfo=None),
                location=event.location,
                all_day=event.all_day,
                recurrence=event.recurrence,
                timezone=event.timezone,
                tags=",".join(event.tags),
                calendar_id=event.calendar_id,
                account_id=event.account_id,
                source=event.source,
                created_at=event.created_at.replace(tzinfo=None),
                updated_at=event.updated_at.replace(tzinfo=None),
            )
            session.add(model)
            session.commit()
            return event.id

    def _update_local_event(self, event_id: str, event: CalendarEvent) -> None:
        with self.db.get_session() as session:
            model = (
                session.query(CalendarEventModel).filter(CalendarEventModel.id == event_id).first()
            )
            if model:
                model.summary = event.summary
                model.description = event.description
                model.start_time = event.start_time.replace(tzinfo=None)
                model.end_time = event.end_time.replace(tzinfo=None)
                model.location = event.location
                model.all_day = event.all_day
                model.recurrence = event.recurrence
                model.timezone = event.timezone
                model.tags = ",".join(event.tags)
                model.updated_at = datetime.now(UTC).replace(tzinfo=None)
                session.commit()

    def _delete_local_event(self, event_id: str) -> None:
        with self.db.get_session() as session:
            session.query(CalendarEventModel).filter(CalendarEventModel.id == event_id).delete()
            session.commit()

    def _get_local_event(self, event_id: str) -> CalendarEvent | None:
        with self.db.get_session() as session:
            m = session.query(CalendarEventModel).filter(CalendarEventModel.id == event_id).first()
            if not m:
                return None
            tags = [t.strip() for t in m.tags.split(",") if t.strip()] if m.tags else []
            return CalendarEvent(
                id=str(m.id),
                summary=str(m.summary),
                description=m.description,
                start_time=m.start_time.replace(tzinfo=UTC),
                end_time=m.end_time.replace(tzinfo=UTC),
                location=m.location,
                all_day=bool(m.all_day),
                recurrence=m.recurrence,
                timezone=str(m.timezone),
                tags=tags,
                calendar_id=str(m.calendar_id),
                account_id=m.account_id,
                source=str(m.source),
                created_at=m.created_at.replace(tzinfo=UTC),
                updated_at=m.updated_at.replace(tzinfo=UTC),
            )


def _parse_gcal_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError:
        return None
