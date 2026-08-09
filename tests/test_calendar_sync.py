from pathlib import Path

from ascend.domain.models import CalendarAccount, CalendarProvider
from ascend.infrastructure.calendar_sync import (
    CalendarAccountRepository,
    CalendarEventLinkRepository,
    CalendarSyncCursorRepository,
)
from ascend.infrastructure.database import DatabaseManager


def test_calendar_account_upsert(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = CalendarAccountRepository(db)
    assert repo.list_all() == []

    account = CalendarAccount(
        provider=CalendarProvider.GOOGLE,
        email="test@gmail.com",
        display_name="Test",
    )
    saved = repo.upsert(account)
    assert saved.provider == CalendarProvider.GOOGLE
    assert saved.email == "test@gmail.com"

    # Upsert same provider+email updates display_name
    account2 = CalendarAccount(
        provider=CalendarProvider.GOOGLE,
        email="test@gmail.com",
        display_name="Test Updated",
    )
    updated = repo.upsert(account2)
    assert updated.display_name == "Test Updated"
    assert len(repo.list_all()) == 1

    found = repo.get_by_provider_email("google", "test@gmail.com")
    assert found is not None
    assert found.display_name == "Test Updated"


def test_calendar_event_link_roundtrip(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = CalendarEventLinkRepository(db)

    link = repo.upsert_by_remote(
        provider=CalendarProvider.GOOGLE,
        account_id="acct-1",
        remote_calendar_id="primary",
        remote_event_id="gcal-event-123",
        local_event_id="local-event-456",
        etag='"etag-v1"',
    )
    assert link.remote_event_id == "gcal-event-123"
    assert link.local_event_id == "local-event-456"
    assert link.sync_state == "synced"

    found = repo.find_by_remote("google", "acct-1", "gcal-event-123")
    assert found is not None
    assert found.local_event_id == "local-event-456"

    by_local = repo.find_by_local("local-event-456")
    assert len(by_local) == 1

    # Upsert updates existing
    link2 = repo.upsert_by_remote(
        provider=CalendarProvider.GOOGLE,
        account_id="acct-1",
        remote_calendar_id="primary",
        remote_event_id="gcal-event-123",
        local_event_id="local-event-456",
        etag='"etag-v2"',
    )
    assert link2.etag == '"etag-v2"'

    repo.delete_by_remote("google", "acct-1", "gcal-event-123")
    assert repo.find_by_remote("google", "acct-1", "gcal-event-123") is None


def test_sync_cursor_roundtrip(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = CalendarSyncCursorRepository(db)

    assert repo.get("acct-1", "primary") is None

    from ascend.domain.models import CalendarSyncCursor

    cursor = CalendarSyncCursor(
        account_id="acct-1",
        calendar_id="primary",
        sync_token="sync-token-abc",
    )
    saved = repo.save(cursor)
    assert saved.sync_token == "sync-token-abc"

    fetched = repo.get("acct-1", "primary")
    assert fetched is not None
    assert fetched.sync_token == "sync-token-abc"

    # Update token
    cursor2 = CalendarSyncCursor(
        account_id="acct-1",
        calendar_id="primary",
        sync_token="sync-token-def",
    )
    repo.save(cursor2)
    updated = repo.get("acct-1", "primary")
    assert updated is not None
    assert updated.sync_token == "sync-token-def"


def test_multi_account_isolation(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    acct_repo = CalendarAccountRepository(db)
    link_repo = CalendarEventLinkRepository(db)

    google = acct_repo.upsert(
        CalendarAccount(
            provider=CalendarProvider.GOOGLE,
            email="user@gmail.com",
            display_name="Personal",
        )
    )
    microsoft = acct_repo.upsert(
        CalendarAccount(
            provider=CalendarProvider.MICROSOFT,
            email="user@work.com",
            display_name="Work",
        )
    )

    link_repo.upsert_by_remote(
        CalendarProvider.GOOGLE, google.id, "primary", "g-event-1", "local-1"
    )
    link_repo.upsert_by_remote(
        CalendarProvider.MICROSOFT, microsoft.id, "calendar", "ms-event-1", "local-2"
    )

    assert link_repo.find_by_remote("google", google.id, "g-event-1") is not None
    assert link_repo.find_by_remote("microsoft", microsoft.id, "ms-event-1") is not None
    assert link_repo.find_by_remote("google", google.id, "ms-event-1") is None
