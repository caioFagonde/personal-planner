from datetime import UTC, datetime
from pathlib import Path

from ascend.domain.models import CalendarEvent, Task


class MermaidGanttGenerator:
    """Generates native Mermaid Gantt Markdown diagrams synced with Kanbn & Calendar."""

    def __init__(self, vault_path: Path):
        self.vault_path = vault_path
        self.gantt_file = vault_path / "gantt_schedule.md"

    def generate_mermaid_code(self, tasks: list[Task], events: list[CalendarEvent]) -> str:
        lines = [
            "```mermaid",
            "gantt",
            "    title ASCEND OPERATIONAL TIMELINE",
            "    dateFormat  YYYY-MM-DD",
            "    axisFormat  %m-%d",
            "",
            "    section KANBAN TASKS",
        ]

        now_str = datetime.now(UTC).strftime("%Y-%m-%d")

        for idx, t in enumerate(tasks, 1):
            st_flag = "crit, " if t.priority.value == "high" else ""
            if t.status.value == "done":
                st_flag += "done, "
            elif t.status.value == "in_progress":
                st_flag += "active, "

            due_str = t.due_date if t.due_date else "7d"
            task_id = f"task_{idx}"
            lines.append(f"    {t.title:<36} :{st_flag}{task_id}, {now_str}, {due_str}")

        lines.append("")
        lines.append("    section CALENDAR EVENTS")

        for idx, e in enumerate(events, 1):
            st_date = e.start_time.strftime("%Y-%m-%d")
            evt_id = f"evt_{idx}"
            lines.append(f"    {e.summary:<36} :active, {evt_id}, {st_date}, 1d")

        lines.append("```")
        return "\n".join(lines)

    def write_gantt_file(self, tasks: list[Task], events: list[CalendarEvent]) -> Path:
        self.vault_path.mkdir(parents=True, exist_ok=True)
        mermaid_code = self.generate_mermaid_code(tasks, events)
        content = f"""# Ascend Operational Gantt Schedule

> [!NOTE]
> Synchronized from Kanbn (`kanbn.md`) and Calendar events. Renders natively in Obsidian!

{mermaid_code}
"""
        with open(self.gantt_file, "w", encoding="utf-8") as f:
            f.write(content)

        return self.gantt_file
