"""MCP server exposing Ascend tasks, notes and Google Calendar to Claude Code.

Run over stdio: `ascend-mcp`. Calendar tools talk to Google directly through the
existing OAuth adapter; task and note tools use the local Ascend services.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from mcp.server import MCPServer

from ascend.application.services import AscendServices
from ascend.infrastructure.adapters import AdapterError

DEFAULT_TZ = "America/Sao_Paulo"

server = MCPServer("ascend")
_services: AscendServices | None = None


def services() -> AscendServices:
    global _services
    if _services is None:
        _services = AscendServices()
    return _services


def _calendar_id(calendar: str) -> str:
    """Resolve a calendar by display name (case-insensitive) or id; 'primary' passes through."""
    if calendar == "primary" or "@" in calendar:
        return calendar
    for item in services().google_calendar_adapter.list_calendars():
        if item.get("summary", "").lower() == calendar.lower():
            return str(item["id"])
    raise ValueError(f"No calendar named {calendar!r}; call list_calendars to see names.")


def _day_bound(value: str, end: bool = False) -> str:
    """Accept YYYY-MM-DD or a full ISO datetime and return an RFC 3339 timestamp."""
    if len(value) == 10:
        day = date.fromisoformat(value) + (timedelta(days=1) if end else timedelta())
        return datetime.combine(day, datetime.min.time(), ZoneInfo(DEFAULT_TZ)).isoformat()
    return datetime.fromisoformat(value).isoformat()


def _when(value: str) -> dict[str, str]:
    if len(value) == 10:
        return {"date": value}
    return {"dateTime": datetime.fromisoformat(value).isoformat(), "timeZone": DEFAULT_TZ}


def _event_summary(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": event["id"],
        "title": event.get("summary", ""),
        "start": event["start"].get("dateTime") or event["start"].get("date"),
        "end": event["end"].get("dateTime") or event["end"].get("date"),
        "description": event.get("description", ""),
    }


def _events(calendar_id: str, start: str, end: str) -> list[dict[str, Any]]:
    items = services().google_calendar_adapter.list_events(
        calendar_id, time_min=_day_bound(start), time_max=_day_bound(end, end=True)
    )["items"]
    items = [e for e in items if e.get("status") != "cancelled"]
    return sorted(items, key=lambda e: e["start"].get("dateTime") or e["start"].get("date"))


# --- Calendar ---


@server.tool()
def list_calendars() -> list[dict[str, str]]:
    """List the Google calendars on the connected account (name, id, access role)."""
    return [
        {"name": c.get("summary", ""), "id": c["id"], "role": c.get("accessRole", "")}
        for c in services().google_calendar_adapter.list_calendars()
    ]


@server.tool()
def agenda(start: str, end: str, calendar: str = "all") -> list[dict[str, Any]]:
    """Events between two dates (YYYY-MM-DD, inclusive).

    calendar is a calendar name, or 'all' to merge every calendar.
    """
    if calendar != "all":
        return [_event_summary(e) for e in _events(_calendar_id(calendar), start, end)]
    rows: list[dict[str, Any]] = []
    for cal in services().google_calendar_adapter.list_calendars():
        for event in _events(cal["id"], start, end):
            rows.append({"calendar": cal.get("summary", ""), **_event_summary(event)})
    return sorted(rows, key=lambda r: r["start"])


@server.tool()
def create_event(
    calendar: str, title: str, start: str, end: str, description: str = ""
) -> dict[str, Any]:
    """Create an event.

    start/end are ISO datetimes (America/Sao_Paulo when no offset) or YYYY-MM-DD for all-day.
    """
    body = {"summary": title, "start": _when(start), "end": _when(end)}
    if description:
        body["description"] = description
    created = services().google_calendar_adapter.create_event(_calendar_id(calendar), body)
    return _event_summary(created)


@server.tool()
def update_event(
    calendar: str,
    event_id: str,
    title: str | None = None,
    start: str | None = None,
    end: str | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """Change an event's title, times or description; omitted fields are left as they are."""
    body: dict[str, Any] = {}
    if title is not None:
        body["summary"] = title
    if start is not None:
        body["start"] = _when(start)
    if end is not None:
        body["end"] = _when(end)
    if description is not None:
        body["description"] = description
    updated = services().google_calendar_adapter.update_event(
        _calendar_id(calendar), event_id, body
    )
    return _event_summary(updated)


@server.tool()
def delete_event(calendar: str, event_id: str) -> str:
    """Delete one event."""
    services().google_calendar_adapter.delete_event(_calendar_id(calendar), event_id)
    return f"deleted {event_id}"


@server.tool()
def shift_events(
    calendar: str, from_date: str, days: int, to_date: str = "2100-01-01", apply: bool = False
) -> dict[str, Any]:
    """Move every timed event between from_date and to_date (YYYY-MM-DD) by a number of days.

    Use multiples of 7 to keep weekdays. Without apply=True this is a dry run that
    returns what would move; always show the dry run to the user before applying.
    """
    calendar_id = _calendar_id(calendar)
    delta = timedelta(days=days)
    events = [e for e in _events(calendar_id, from_date, to_date) if "dateTime" in e["start"]]
    preview = [
        {
            "title": e.get("summary", ""),
            "from": e["start"]["dateTime"],
            "to": (datetime.fromisoformat(e["start"]["dateTime"]) + delta).isoformat(),
        }
        for e in events
    ]
    if not apply:
        return {"dry_run": True, "count": len(events), "first": preview[:10], "last": preview[-5:]}
    adapter = services().google_calendar_adapter
    failed: list[str] = []
    for event in events:
        body = {
            key: {
                "dateTime": (datetime.fromisoformat(event[key]["dateTime"]) + delta).isoformat(),
                "timeZone": event[key].get("timeZone", DEFAULT_TZ),
            }
            for key in ("start", "end")
        }
        for attempt in range(5):
            try:
                adapter.update_event(calendar_id, event["id"], body)
                break
            except AdapterError as exc:
                if not any(code in str(exc) for code in ("403", "429", "500", "503")):
                    failed.append(f"{event.get('summary', '')}: {exc}")
                    break
                time.sleep(2**attempt)
        else:
            failed.append(f"{event.get('summary', '')}: rate limited")
    return {"moved": len(events) - len(failed), "failed": failed}


@server.tool()
def plan_sessions(day: str = "") -> list[dict[str, Any]]:
    """Ascend plan sessions for a day (YYYY-MM-DD, default today): done, skipped or planned."""
    return services().list_plan_sessions(date.fromisoformat(day) if day else None)


@server.tool()
def mark_session(event_id: str, status: str) -> dict[str, Any]:
    """Set a plan session's status: done (green), skipped (red; rescheduled at 07:00) or planned."""
    return services().set_plan_session_status(event_id, status)


@server.tool()
def world_brief() -> dict[str, Any]:
    """Where the user is, weather (now, today, next hours), air quality, today's holiday, FX."""
    return services().open_data.brief()


@server.tool()
def headlines() -> dict[str, Any]:
    """Latest items from the user's RSS feeds (~/.config/ascend/feeds.txt)."""
    return services().open_data.headlines()


# --- Trip ---


@server.tool()
def trip_status() -> dict[str, Any]:
    """Live trip status: current leg, km done, delay vs plan, pace-adjusted ETA, weather ahead at the new passing times."""
    svc = services().trip_service()
    if not svc.active:
        return {"error": "no active trip"}
    return svc.status() or {"trip": svc.trip_id, "status": "no positions yet"}


@server.tool()
def trip_brief(day: str, departs: str = "") -> str:
    """Portuguese brief for a travel day (YYYY-MM-DD) with fresh forecasts; departs e.g. "06:00,08:00" compares options."""
    return services().trip_brief(day, departs.split(",") if departs else None)


# --- AWS ---


@server.tool()
def aws_overview(refresh: bool = False) -> dict[str, Any]:
    """Latest AWS snapshot: resources, their links, cost estimates, actuals and credits left.

    refresh=True rescans AWS now (about 30 s; Cost Explorer bills $0.01).
    The daily timer normally keeps the snapshot fresh.
    """
    snapshot = services().take_aws_snapshot() if refresh else services().get_aws_snapshot()
    return snapshot or {"error": "No snapshot yet; call aws_overview(refresh=True)."}


# --- Tasks & notes (local Ascend data) ---


@server.tool()
def list_tasks(pending_only: bool = True) -> list[dict[str, Any]]:
    """List Ascend tasks."""
    return [t.model_dump(mode="json") for t in services().list_tasks(pending_only=pending_only)]


@server.tool()
def add_task(
    title: str, priority: str = "med", due_date: str | None = None, tags: list[str] | None = None
) -> dict[str, Any]:
    """Add an Ascend task. priority is low, med or high; due_date is YYYY-MM-DD."""
    return (
        services()
        .add_task(title, priority=priority, due_date=due_date, tags=tags)
        .model_dump(mode="json")
    )


@server.tool()
def complete_task(task_id: str) -> dict[str, Any] | str:
    """Mark an Ascend task as done."""
    task = services().complete_task(task_id)
    return task.model_dump(mode="json") if task else f"no task {task_id}"


@server.tool()
def search_notes(query: str) -> list[dict[str, Any]]:
    """Search the Ascend Markdown vault; returns title, path and the start of each note."""
    return [
        {"id": n.id, "title": n.title, "path": n.path, "excerpt": (n.content or "")[:400]}
        for n in services().search_notes(query)
    ]


@server.tool()
def add_note(
    title: str,
    content: str,
    tags: list[str] | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    """Write a new Markdown note into the Ascend vault, optionally geotagged at lat/lon."""
    from ascend.domain.models import GeoTag

    geo = GeoTag(lat=lat, lon=lon) if lat is not None and lon is not None else None
    note = services().add_note(title, content=content, tags=tags, geo=geo)
    return {"id": note.id, "title": note.title, "path": note.path, "geo": geo and geo.model_dump()}


@server.tool()
def notes_near(lat: float, lon: float, radius_m: float = 1000) -> list[dict[str, Any]]:
    """Geotagged notes near a point, nearest first, with distance (m) and bearing (deg)."""
    return services().notes_near(lat, lon, radius_m)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
