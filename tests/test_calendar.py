from datetime import UTC, datetime
from pathlib import Path

from ascend.domain.models import CalendarEvent
from ascend.infrastructure.database import DatabaseManager
from ascend.infrastructure.repositories import SQLiteCalendarRepository


def test_sqlite_calendar_repository(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "test.db")
    repo = SQLiteCalendarRepository(db)

    event = CalendarEvent(
        summary="Sprint Demo",
        start_time=datetime(2026, 8, 15, 10, 0, tzinfo=UTC),
        end_time=datetime(2026, 8, 15, 11, 0, tzinfo=UTC),
        location="Room 101",
    )

    added = repo.add(event)
    assert added.id == event.id

    all_events = repo.list_all()
    assert len(all_events) == 1
    assert all_events[0].summary == "Sprint Demo"
