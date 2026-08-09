import re
from pathlib import Path

from ascend.domain.models import Task, TaskPriority, TaskStatus


class KanbnBoard:
    """Kanbn Markdown-native task board manager."""

    def __init__(self, vault_path: Path):
        self.vault_path = vault_path
        self.kanbn_file = vault_path / "kanbn.md"

    def ensure_kanbn_file(self) -> None:
        if not self.kanbn_file.exists():
            self.vault_path.mkdir(parents=True, exist_ok=True)
            content = """# ASCEND KANBN BOARD

## TODO
- [ ] Review Q3 Operations Roadmap #roadmap #q3
- [ ] Calibrate study timer defaults #settings

## IN PROGRESS
- [ ] Verify Android API contract compatibility #android

## DONE
- [ ] Seed deterministic demo dataset #demo
"""
            with open(self.kanbn_file, "w", encoding="utf-8") as f:
                f.write(content)

    def parse_board(self) -> list[Task]:
        self.ensure_kanbn_file()
        tasks: list[Task] = []
        current_status = TaskStatus.TODO

        with open(self.kanbn_file, encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str.startswith("## TODO"):
                    current_status = TaskStatus.TODO
                elif line_str.startswith("## IN PROGRESS"):
                    current_status = TaskStatus.IN_PROGRESS
                elif line_str.startswith("## DONE"):
                    current_status = TaskStatus.DONE
                elif line_str.startswith("- [ ]") or line_str.startswith("- [x]"):
                    clean = line_str.replace("- [ ]", "").replace("- [x]", "").strip()
                    tags = re.findall(r"#(\w+)", clean)
                    clean_title = re.sub(r"#\w+", "", clean).strip()

                    task = Task(
                        title=clean_title,
                        status=current_status,
                        priority=TaskPriority.MED,
                        tags=tags,
                    )
                    tasks.append(task)
        return tasks

    def write_board(self, tasks: list[Task]) -> None:
        self.vault_path.mkdir(parents=True, exist_ok=True)
        todo_list = [t for t in tasks if t.status == TaskStatus.TODO]
        in_prog_list = [t for t in tasks if t.status == TaskStatus.IN_PROGRESS]
        done_list = [t for t in tasks if t.status == TaskStatus.DONE]

        lines = ["# ASCEND KANBN BOARD\n", "## TODO\n"]
        for t in todo_list:
            tag_fmt = f" #{' #'.join(t.tags)}" if t.tags else ""
            lines.append(f"- [ ] {t.title}{tag_fmt}\n")

        lines.append("\n## IN PROGRESS\n")
        for t in in_prog_list:
            tag_fmt = f" #{' #'.join(t.tags)}" if t.tags else ""
            lines.append(f"- [ ] {t.title}{tag_fmt}\n")

        lines.append("\n## DONE\n")
        for t in done_list:
            tag_fmt = f" #{' #'.join(t.tags)}" if t.tags else ""
            lines.append(f"- [x] {t.title}{tag_fmt}\n")

        with open(self.kanbn_file, "w", encoding="utf-8") as f:
            f.writelines(lines)
