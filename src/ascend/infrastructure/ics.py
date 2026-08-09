from datetime import UTC, datetime

from ascend.domain.models import CalendarEvent


def parse_ics_datetime(dt_str: str) -> datetime:
    clean = dt_str.strip()
    if ":" in clean:
        clean = clean.split(":")[-1]

    try:
        if clean.endswith("Z"):
            return datetime.strptime(clean, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        elif "T" in clean:
            return datetime.strptime(clean, "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        else:
            return datetime.strptime(clean, "%Y%m%d").replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def format_ics_datetime(dt: datetime) -> str:
    utc_dt = dt.astimezone(UTC)
    return utc_dt.strftime("%Y%m%dT%H%M%SZ")


def parse_ics_content(content: str) -> list[CalendarEvent]:
    events: list[CalendarEvent] = []
    lines = content.splitlines()

    current_event: dict[str, str] = {}
    in_event = False

    for line in lines:
        stripped = line.strip()
        if stripped == "BEGIN:VEVENT":
            in_event = True
            current_event = {}
        elif stripped == "END:VEVENT":
            if in_event and "summary" in current_event:
                start_t = (
                    parse_ics_datetime(current_event["dtstart"])
                    if "dtstart" in current_event
                    else datetime.now(UTC)
                )
                end_t = (
                    parse_ics_datetime(current_event["dtend"])
                    if "dtend" in current_event
                    else start_t
                )
                evt = CalendarEvent(
                    summary=current_event.get("summary", "Untitled Event"),
                    description=current_event.get("description"),
                    location=current_event.get("location"),
                    start_time=start_t,
                    end_time=end_t,
                    source="ics_import",
                )
                events.append(evt)
            in_event = False
        elif in_event:
            if ":" in stripped:
                key_part, val_part = stripped.split(":", 1)
                key_norm = key_part.split(";")[0].lower().strip()
                current_event[key_norm] = val_part.strip()

    return events


def generate_ics_content(events: list[CalendarEvent]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Ascend Personal Operations//NONSGML v0.1.0//EN",
    ]

    for evt in events:
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:{evt.id}")
        lines.append(f"SUMMARY:{evt.summary}")
        if evt.description:
            lines.append(f"DESCRIPTION:{evt.description}")
        if evt.location:
            lines.append(f"LOCATION:{evt.location}")
        lines.append(f"DTSTART:{format_ics_datetime(evt.start_time)}")
        lines.append(f"DTEND:{format_ics_datetime(evt.end_time)}")
        lines.append(f"DTSTAMP:{format_ics_datetime(evt.created_at)}")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return "\n".join(lines) + "\n"
