import os
import shutil
from datetime import UTC, datetime
from typing import ClassVar

from ascend.domain.models import SystemResources, TerminalSession, TLDRPage


class SystemResourceMonitor:
    """bpytop-style resource monitor showing CPU, Memory, Disk, and Processes."""

    def collect_stats(self) -> SystemResources:
        # Disk usage via shutil
        total, used, _free = shutil.disk_usage("/")
        disk_total_gb = round(total / (1024**3), 2)
        disk_used_gb = round(used / (1024**3), 2)
        disk_pct = round((used / total) * 100, 1)

        # Memory usage via /proc/meminfo or fallback
        mem_total_mb = 16384.0
        mem_used_mb = 4096.0
        mem_pct = 25.0

        if os.path.exists("/proc/meminfo"):
            try:
                meminfo = {}
                with open("/proc/meminfo", encoding="utf-8") as f:
                    for line in f:
                        parts = line.split(":")
                        if len(parts) == 2:
                            key = parts[0].strip()
                            val = parts[1].strip().split()[0]
                            meminfo[key] = int(val)
                total_kb = meminfo.get("MemTotal", 16777216)
                free_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 4194304))
                used_kb = total_kb - free_kb
                mem_total_mb = round(total_kb / 1024, 1)
                mem_used_mb = round(used_kb / 1024, 1)
                mem_pct = round((used_kb / total_kb) * 100, 1)
            except Exception:
                pass

        # CPU load average
        cpu_pct = 12.5
        try:
            loadavg = os.getloadavg()
            cpu_pct = round(min(100.0, loadavg[0] * 12.5), 1)
        except Exception:
            pass

        # Process count
        proc_count = 120
        try:
            pids = [p for p in os.listdir("/proc") if p.isdigit()]
            proc_count = len(pids)
        except Exception:
            pass

        return SystemResources(
            cpu_percent=cpu_pct,
            memory_used_mb=mem_used_mb,
            memory_total_mb=mem_total_mb,
            memory_percent=mem_pct,
            disk_used_gb=disk_used_gb,
            disk_total_gb=disk_total_gb,
            disk_percent=disk_pct,
            process_count=proc_count,
            timestamp=datetime.now(UTC),
        )


class TerminalSessionManager:
    """tmux-style terminal session & multiplexer manager."""

    def __init__(self) -> None:
        self.sessions: dict[str, TerminalSession] = {
            "main": TerminalSession(name="main", active=True),
            "dev": TerminalSession(name="dev", active=False),
            "ops": TerminalSession(name="ops", active=False),
        }

    def list_sessions(self) -> list[TerminalSession]:
        return list(self.sessions.values())

    def create_session(self, name: str) -> TerminalSession:
        session = TerminalSession(name=name, active=False)
        self.sessions[name] = session
        return session

    def attach_session(self, name: str) -> TerminalSession | None:
        if name not in self.sessions:
            self.create_session(name)
        for s in self.sessions.values():
            s.active = s.name == name
        return self.sessions.get(name)


class TLDRManager:
    """tldr-style simplified man pages and command example engine."""

    PAGES: ClassVar[dict[str, TLDRPage]] = {
        "ascend": TLDRPage(
            command="ascend",
            summary="Ascend personal operations microlith CLI & TUI.",
            examples=[
                {"description": "Launch green-glass TUI", "cmd": "ascend tui"},
                {"description": "List all open tasks", "cmd": "ascend task list --pending"},
                {
                    "description": "Create a new task with tags",
                    "cmd": "ascend task add 'Design FFI' -t architecture",
                },
                {"description": "Run guided Google OAuth", "cmd": "ascend sync auth --guided"},
                {
                    "description": "Digest email into tasks and events",
                    "cmd": "ascend ingest email sample.eml",
                },
            ],
        ),
        "task": TLDRPage(
            command="task",
            summary="Taskwarrior-style task management commands.",
            examples=[
                {
                    "description": "Add high priority task",
                    "cmd": "ascend task add 'Fix bug' --priority high",
                },
                {"description": "Mark task completed", "cmd": "ascend task done <task_id>"},
                {"description": "Display Mermaid Gantt timeline", "cmd": "ascend task gantt"},
            ],
        ),
        "git": TLDRPage(
            command="git",
            summary="Distributed version control system.",
            examples=[
                {"description": "Check working tree status", "cmd": "git status"},
                {
                    "description": "Commit staged changes",
                    "cmd": "git commit -m 'feat: update microlith'",
                },
                {"description": "View commit log graph", "cmd": "git log --oneline --graph"},
            ],
        ),
        "docker": TLDRPage(
            command="docker",
            summary="Container management tool.",
            examples=[
                {"description": "Start Docker Compose services", "cmd": "make compose-up"},
                {"description": "Inspect container logs", "cmd": "docker compose logs -f"},
            ],
        ),
    }

    def get_page(self, command: str) -> TLDRPage:
        cmd_key = command.lower().strip()
        if cmd_key in self.PAGES:
            return self.PAGES[cmd_key]

        return TLDRPage(
            command=command,
            summary=f"Quick operational guidance for '{command}'.",
            examples=[
                {"description": "Run command with help flag", "cmd": f"{command} --help"},
                {"description": "View manual entry", "cmd": f"man {command}"},
            ],
        )
