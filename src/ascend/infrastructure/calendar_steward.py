"""Daily calendar steward.

Past sessions on the plan calendar count as done unless the user colored them red
(Google's "Tomato", colorId 11). Each run moves every red, already-ended session to
the first free gap of the same length within the next week, in the same part of the
day, checking busy time across all of the user's calendars. Then it emails a summary
of today's agenda plus what moved.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ascend.infrastructure.adapters import GmailSendingAdapter, GoogleCalendarAdapter

SKIPPED_COLOR = "11"  # Tomato
DONE_COLOR = "10"  # Basil
STATUS_COLORS = {"done": DONE_COLOR, "skipped": SKIPPED_COLOR, "planned": None}
LOOKBACK_DAYS = 14
SEARCH_DAYS = 7
STEP = timedelta(minutes=15)
BUFFER = timedelta(minutes=5)
# Parts of the day a session may move within, chosen by its original start time.
BANDS = ((time(5, 0), time(12, 0)), (time(12, 0), time(18, 0)), (time(18, 0), time(23, 0)))


@dataclass
class StewardReport:
    moved: list[tuple[str, datetime, datetime]] = field(default_factory=list)
    unplaced: list[tuple[str, datetime]] = field(default_factory=list)
    agenda: list[tuple[str, str, str]] = field(default_factory=list)


def _band(start: datetime) -> tuple[time, time]:
    for lo, hi in BANDS:
        if lo <= start.time() < hi:
            return lo, hi
    return BANDS[-1]


def _parse(value: dict[str, str], tz: ZoneInfo) -> datetime:
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"]).astimezone(tz)
    return datetime.combine(date.fromisoformat(value["date"]), time(0), tz)


class CalendarSteward:
    def __init__(
        self,
        calendar: GoogleCalendarAdapter,
        gmail: GmailSendingAdapter,
        plan_calendar: str = "Ascend",
        timezone: str = "America/Sao_Paulo",
        open_data: Any = None,
    ):
        self.calendar = calendar
        self.gmail = gmail
        self.open_data = open_data
        self.plan_calendar = plan_calendar
        self.tz = ZoneInfo(timezone)

    def _calendars(self) -> tuple[str, str, list[dict[str, Any]]]:
        calendars = self.calendar.list_calendars()
        plan = next(c for c in calendars if c.get("summary") == self.plan_calendar)
        primary = next(c for c in calendars if c.get("primary"))
        return plan["id"], primary["id"], calendars

    def sessions(self, day: date) -> list[dict[str, Any]]:
        """Plan-calendar sessions for one day, with status read from the event color."""
        plan_id, _, _ = self._calendars()
        start = datetime.combine(day, time(0), self.tz)
        items = self.calendar.list_events(
            plan_id,
            time_min=start.isoformat(),
            time_max=(start + timedelta(days=1)).isoformat(),
        )["items"]
        by_color = {color: status for status, color in STATUS_COLORS.items()}
        rows = []
        for item in items:
            if item.get("status") == "cancelled" or "dateTime" not in item.get("start", {}):
                continue
            rows.append(
                {
                    "id": item["id"],
                    "title": item.get("summary", ""),
                    "start": _parse(item["start"], self.tz).isoformat(),
                    "end": _parse(item["end"], self.tz).isoformat(),
                    "status": by_color.get(item.get("colorId"), "planned"),
                    "description": item.get("description", ""),
                }
            )
        return sorted(rows, key=lambda r: r["start"])

    def set_status(self, event_id: str, status: str) -> dict[str, Any]:
        if status not in STATUS_COLORS:
            raise ValueError(f"status must be one of {sorted(STATUS_COLORS)}")
        plan_id, _, _ = self._calendars()
        updated = self.calendar.update_event(plan_id, event_id, {"colorId": STATUS_COLORS[status]})
        return {"id": updated["id"], "title": updated.get("summary", ""), "status": status}

    def _busy(
        self, calendar_ids: list[str], start: datetime, end: datetime
    ) -> list[list[datetime]]:
        data = self.calendar.oauth.request(
            "POST",
            f"{self.calendar.API}/freeBusy",
            json={
                "timeMin": start.isoformat(),
                "timeMax": end.isoformat(),
                "items": [{"id": cid} for cid in calendar_ids],
            },
        ).json()
        busy = [
            [
                datetime.fromisoformat(b["start"]).astimezone(self.tz),
                datetime.fromisoformat(b["end"]).astimezone(self.tz),
            ]
            for cal in data.get("calendars", {}).values()
            for b in cal.get("busy", [])
        ]
        return sorted(busy)

    def _find_slot(
        self,
        duration: timedelta,
        band: tuple[time, time],
        now: datetime,
        busy: list[list[datetime]],
    ) -> datetime | None:
        for offset in range(SEARCH_DAYS + 1):
            day = (now + timedelta(days=offset)).date()
            if self.open_data and self.open_data.holiday_on(day):
                continue
            candidate = datetime.combine(day, band[0], self.tz)
            band_end = datetime.combine(day, band[1], self.tz)
            if candidate < now:
                # round up to the next quarter hour from now
                candidate = now.replace(second=0, microsecond=0)
                candidate += timedelta(minutes=-candidate.minute % 15)
            while candidate + duration <= band_end:
                end = candidate + duration
                if not any(b0 < end + BUFFER and candidate - BUFFER < b1 for b0, b1 in busy):
                    return candidate
                candidate += STEP
        return None

    def run(self, apply: bool = False, now: datetime | None = None) -> StewardReport:
        now = (now or datetime.now(self.tz)).astimezone(self.tz)
        plan_id, primary_id, calendars = self._calendars()
        report = StewardReport()

        events = self.calendar.list_events(
            plan_id,
            time_min=(now - timedelta(days=LOOKBACK_DAYS)).isoformat(),
            time_max=now.isoformat(),
        )["items"]
        skipped = [
            e
            for e in events
            if e.get("colorId") == SKIPPED_COLOR
            and "dateTime" in e.get("end", {})
            and _parse(e["end"], self.tz) <= now
        ]
        owned = [c["id"] for c in calendars if c.get("accessRole") in ("owner", "writer")]
        busy = self._busy(owned, now, now + timedelta(days=SEARCH_DAYS + 1))

        for event in sorted(skipped, key=lambda e: e["start"]["dateTime"]):
            start, end = _parse(event["start"], self.tz), _parse(event["end"], self.tz)
            title = event.get("summary", "")
            slot = self._find_slot(end - start, _band(start), now, busy)
            if slot is None:
                report.unplaced.append((title, start))
                continue
            new_end = slot + (end - start)
            busy.append([slot, new_end])
            report.moved.append((title, start, slot))
            if apply:
                note = f"↻ Rescheduled from {start:%a %d %b %H:%M} (skipped)."
                description = event.get("description", "")
                self.calendar.update_event(
                    plan_id,
                    event["id"],
                    {
                        "start": {"dateTime": slot.isoformat(), "timeZone": str(self.tz)},
                        "end": {"dateTime": new_end.isoformat(), "timeZone": str(self.tz)},
                        # back to the calendar's own color so it is not moved again
                        "colorId": None,
                        "description": f"{note}\n\n{description}".strip(),
                    },
                )

        day_start = datetime.combine(now.date(), time(0), self.tz)
        for cal in calendars:
            if cal.get("accessRole") not in ("owner", "writer"):
                continue
            items = self.calendar.list_events(
                cal["id"],
                time_min=day_start.isoformat(),
                time_max=(day_start + timedelta(days=1)).isoformat(),
            )["items"]
            for item in items:
                if item.get("status") == "cancelled":
                    continue
                when = (
                    _parse(item["start"], self.tz).strftime("%H:%M")
                    if "dateTime" in item["start"]
                    else "all day"
                )
                report.agenda.append((when, item.get("summary", ""), cal.get("summary", "")))
        report.agenda.sort()
        if apply:
            self._email(primary_id, now, report)
        return report

    def _email(self, to: str, now: datetime, report: StewardReport) -> None:
        lines = [f"Today, {now:%A %d %B}", ""]
        if self.open_data:
            from ascend.infrastructure.open_data import format_brief

            lines += [format_brief(self.open_data.brief()), ""]
        lines += [f"  {when:>7}  {title}  [{cal}]" for when, title, cal in report.agenda] or [
            "  Nothing scheduled."
        ]
        if report.moved:
            lines += ["", "Rescheduled (skipped sessions):"]
            lines += [f"  {t}: {a:%a %d %H:%M} → {b:%a %d %H:%M}" for t, a, b in report.moved]
        if report.unplaced:
            lines += ["", "No free slot in the next week (still red):"]
            lines += [f"  {t} (was {a:%a %d %H:%M})" for t, a in report.unplaced]
        if self.open_data:
            feeds = self.open_data.headlines().get("feeds", [])
            headlines = [f"  • {i['title']}  ({f['title']})" for f in feeds for i in f["items"][:3]]
            if headlines:
                lines += ["", "Headlines:", *headlines]
        lines += ["", "Mark a session red (Tomato) in Google Calendar to have it moved tomorrow."]
        moved = f" · {len(report.moved)} moved" if report.moved else ""
        self.gmail.send_email(
            to=to, subject=f"Ascend · {now:%a %d %b}{moved}", body="\n".join(lines)
        )
