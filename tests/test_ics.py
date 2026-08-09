from datetime import UTC, datetime

from ascend.domain.models import CalendarEvent
from ascend.infrastructure.ics import generate_ics_content, parse_ics_content


def test_ics_parse_and_generate_roundtrip() -> None:
    event = CalendarEvent(
        summary="Milestone 2 Planning",
        description="Detailed roadmap review for local-first operations.",
        location="HQ",
        start_time=datetime(2026, 8, 10, 14, 0, tzinfo=UTC),
        end_time=datetime(2026, 8, 10, 15, 0, tzinfo=UTC),
    )

    ics_content = generate_ics_content([event])
    assert "BEGIN:VCALENDAR" in ics_content
    assert "SUMMARY:Milestone 2 Planning" in ics_content
    assert "LOCATION:HQ" in ics_content

    parsed = parse_ics_content(ics_content)
    assert len(parsed) == 1
    assert parsed[0].summary == "Milestone 2 Planning"
    assert parsed[0].location == "HQ"
