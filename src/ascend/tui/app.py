import calendar as calendar_lib
import math
import os
import subprocess
from datetime import UTC, datetime
from typing import Any, ClassVar

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.reactive import reactive
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import (
    Button,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
    TextArea,
)

from ascend.application.services import AscendServices
from ascend.domain.models import CalendarEvent, Task

ASCEND_MASCOT_ASCII = """  /\\___/\\   ASCEND LYNX
 (  o o  )  [SYS OPERATOR]
  (  ^  )   <MODE: ONLINE>
   (____)   #5dff86"""


NAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("1", "TODAY", "daily overview"),
    ("2", "TASKS", "work queue"),
    ("3", "NOTES", "vault + search"),
    ("4", "STUDY", "sessions + focus"),
    ("5", "SYSTEM", "runtime status"),
    ("6", "CALENDAR", "events + schedule"),
    ("7", "FILES", "indexed storage"),
    ("8", "SYNC", "integrations + conflicts"),
    ("9", "TOOLS", "local utilities"),
    ("0", "AWS", "cloud diagram + cost"),
)
NAV_SECTIONS: tuple[str, ...] = tuple(name for _, name, _ in NAV_ITEMS)


class TaskCreateModalScreen(ModalScreen[None]):
    """Modal dialog for creating a task directly from the TUI."""

    def __init__(self) -> None:
        super().__init__()
        self.priority = "med"

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("CREATE NEW TASK // DIRECT TUI ENTRY", classes="eyebrow")
            yield Label("Task Title:")
            yield Input(placeholder="Enter task title...", id="task-title-input")
            yield Label("Priority:")
            with Horizontal():
                yield Button("LOW", id="prio-low", classes="button-chip")
                yield Button("MED", id="prio-med", classes="button-primary")
                yield Button("HIGH", id="prio-high", classes="button-chip")
            yield Label("Tags (comma separated):")
            yield Input(placeholder="e.g. architecture, urgent", id="task-tags-input")
            with Horizontal():
                yield Button("CREATE TASK", id="btn-save-task", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-task")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-cancel-task":
            self.dismiss()
        elif btn_id in {"prio-low", "prio-med", "prio-high"}:
            self.priority = btn_id.removeprefix("prio-")
            self.app.notify(f"Priority: {self.priority.upper()}", title="TASK")
        elif btn_id == "btn-save-task":
            title_input = self.query_one("#task-title-input", Input).value.strip()
            tags_input = self.query_one("#task-tags-input", Input).value.strip()
            if title_input:
                tags = [t.strip() for t in tags_input.split(",") if t.strip()]
                app = self.app
                if isinstance(app, AscendApp):
                    app.services.add_task(title=title_input, priority=self.priority, tags=tags)
                    app.notify(f"Task created: {title_input}", title="TASKS")
                    app._update_content()
            self.dismiss()


class NoteCreateModalScreen(ModalScreen[None]):
    """Modal dialog for creating a vault note directly from the TUI."""

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("CREATE NEW VAULT NOTE // DIRECT TUI ENTRY", classes="eyebrow")
            yield Label("Note Title:")
            yield Input(placeholder="Enter note title...", id="note-title-input")
            yield Label("Tags (comma separated):")
            yield Input(placeholder="e.g. docs, log", id="note-tags-input")
            yield Label("Note Content:")
            yield Input(placeholder="Enter note body content...", id="note-content-input")
            with Horizontal():
                yield Button("CREATE NOTE", id="btn-save-note", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-note")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-cancel-note":
            self.dismiss()
        elif btn_id == "btn-save-note":
            title_input = self.query_one("#note-title-input", Input).value.strip()
            tags_input = self.query_one("#note-tags-input", Input).value.strip()
            content_input = self.query_one("#note-content-input", Input).value.strip()
            if title_input:
                tags = [t.strip() for t in tags_input.split(",") if t.strip()]
                app = self.app
                if isinstance(app, AscendApp):
                    app.services.add_note(title=title_input, content=content_input, tags=tags)
                    app.notify(f"Note created: {title_input}", title="VAULT")
                    app._update_content()
            self.dismiss()


class GuidedTipsModalScreen(ModalScreen[None]):
    """Modal dialog displaying clear guided setup how-tos and shortcut keys."""

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("ASCEND OPERATIONAL GUIDED TIPS & HOW-TOS", classes="eyebrow")
            yield Static("1. GOOGLE OAUTH & DRIVE SETUP:", classes="eyebrow")
            yield Static(" • Run 'ascend sync auth --guided' or click 'CONNECT GOOGLE'.")
            yield Static(" • Authorize in browser to link Drive, Tasks, and Calendar.")
            yield Static(" • Select custom Drive folder via 'ascend sync drive-folder <folder>'.\n")
            yield Static("2. OBSIDIAN & KANBN INTEGRATION:", classes="eyebrow")
            yield Static(" • Tasks sync bidirectionally with '.ascend/vault/kanbn.md'.")
            yield Static(" • Press 'e' to edit note in Vim / $EDITOR.")
            yield Static(" • Press 'o' to open note in Obsidian desktop app.\n")
            yield Static("3. MULTI-VIEW NAVIGATION & SHORTCUTS:", classes="eyebrow")
            yield Static(
                " • Keys 1-9: TODAY, TASKS, NOTES, STUDY, SYSTEM, CALENDAR, FILES, SYNC, TOOLS"
            )
            yield Static(
                " • ← focuses navigation; → enters workspace; [ and ] move through section history"
            )
            yield Static(" • Key 'v': cycle the current section view/filter")
            yield Static(" • Key 'n': New Task | Key 'm': New Note | Key '?': Help Tips\n")
            yield Button("CLOSE TIPS", id="btn-close-tips", classes="button-primary")


class SessionMarkModalScreen(ModalScreen[None]):
    """Mark today's plan sessions by number: '2 done', '3 skip', '1 undo' (several: '2 4 done')."""

    STATUS_WORDS: ClassVar[dict[str, str]] = {
        "d": "done",
        "done": "done",
        "s": "skipped",
        "skip": "skipped",
        "u": "planned",
        "undo": "planned",
    }

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("MARK PLAN SESSIONS // TODAY", classes="eyebrow")
            yield Label("Numbers then done / skip / undo (e.g. '2 4 done', '3 s'):")
            yield Input(placeholder="2 done", id="session-mark-input")
            with Horizontal():
                yield Button("APPLY", id="btn-apply-mark", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-mark")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self._apply()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-apply-mark":
            self._apply()
        else:
            self.dismiss()

    def _apply(self) -> None:
        words = self.query_one("#session-mark-input", Input).value.lower().split()
        status = self.STATUS_WORDS.get(words[-1]) if words else None
        app = self.app
        if not status or not isinstance(app, AscendApp):
            self.app.notify("Use: <numbers> done|skip|undo", title="MARK", severity="warning")
            return
        sessions = app.services.list_plan_sessions()
        for word in words[:-1]:
            if word.isdigit() and 1 <= int(word) <= len(sessions):
                result = app.services.set_plan_session_status(sessions[int(word) - 1]["id"], status)
                app.notify(f"{status.upper()}: {result['title']}", title="PLAN")
        app._update_content()
        self.dismiss()


class QuickCaptureModalScreen(ModalScreen[None]):
    """Quick Capture dialog allowing fast entry of raw text, title, tags, and classification."""

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("QUICK CAPTURE // OPERATIONAL FAST ENTRY", classes="eyebrow")
            yield Label("Captured Text / Body:")
            yield Input(placeholder="Type or paste text content...", id="capture-body-input")
            yield Label("Title (Optional - auto-extracted if empty):")
            yield Input(placeholder="e.g. System Architecture Refactor", id="capture-title-input")
            yield Label("Tags (Optional - comma separated):")
            yield Input(placeholder="e.g. work, urgent, idea", id="capture-tags-input")
            yield Label("Classification Target:")
            yield Input(placeholder="task or note (default: task)", id="capture-target-input")
            with Horizontal():
                yield Button("SAVE CAPTURE", id="btn-save-capture", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-capture")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-cancel-capture":
            self.dismiss()
        elif btn_id == "btn-save-capture":
            body = self.query_one("#capture-body-input", Input).value.strip()
            title = self.query_one("#capture-title-input", Input).value.strip()
            tags_raw = self.query_one("#capture-tags-input", Input).value.strip()
            target = self.query_one("#capture-target-input", Input).value.strip().lower()

            if body:
                if not title:
                    title = body.split("\n")[0][:40] or "Quick Capture Entry"
                tags = [t.strip() for t in tags_raw.split(",") if t.strip()]

                app = self.app
                if isinstance(app, AscendApp):
                    if target == "note":
                        app.services.add_note(title=title, content=body, tags=tags)
                        app.notify(f"Note Captured: {title}", title="QUICK CAPTURE")
                    else:
                        app.services.add_task(title=title, priority="med", tags=tags)
                        app.notify(f"Task Captured: {title}", title="QUICK CAPTURE")
                    app._update_content()
            self.dismiss()


class EmailIngestModalScreen(ModalScreen[None]):
    """Paste an email/message and explicitly extract marked tasks and dated meetings."""

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("INGEST EMAIL / MESSAGE", classes="eyebrow")
            yield Label("Paste message text. Tasks require TODO:, ACTION:, or - [ ].")
            yield TextArea(id="email-ingest-body")
            with Horizontal():
                yield Button("INGEST", id="btn-save-email-ingest", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-email-ingest")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-cancel-email-ingest":
            self.dismiss()
            return
        if event.button.id != "btn-save-email-ingest":
            return
        body = self.query_one("#email-ingest-body", TextArea).text.strip()
        if not body:
            self.app.notify("Paste message text first", title="INGEST", severity="warning")
            return
        app = self.app
        if isinstance(app, AscendApp):
            tasks, events = app.services.ingest_email_text(body)
            app.notify(f"Created {len(tasks)} task(s), {len(events)} event(s)", title="INGEST")
            app._update_content()
        self.dismiss()


class CardPreviewModalScreen(ModalScreen[None]):
    """Interactive preview inspector modal for reading notes, tasks, and files."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "dismiss", "Close")]

    def __init__(self, title: str, subtitle: str, content: str, note_id: str | None = None) -> None:
        super().__init__()
        self.item_title = title
        self.item_subtitle = subtitle
        self.item_content = content
        self.note_id = note_id

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static(f"INSPECTOR // PREVIEW :: {self.item_title.upper()}", classes="eyebrow")
            yield Static(f"Metadata: [bold green]{self.item_subtitle}[/bold green]\n")
            yield Static("CONTENT PREVIEW:", classes="eyebrow")
            yield Static(self.item_content, classes="panel")
            with Horizontal():
                if self.note_id:
                    yield Button(
                        "EDIT (VIM)", id=f"btn-modal-vim-{self.note_id}", classes="button-primary"
                    )
                    yield Button("OPEN OBSIDIAN", id=f"btn-modal-obsidian-{self.note_id}")
                yield Button("CLOSE PREVIEW", id="btn-close-preview")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id or ""
        app = self.app
        if btn_id == "btn-close-preview":
            self.dismiss()
        elif btn_id.startswith("btn-modal-vim-") and isinstance(app, AscendApp):
            note_id = btn_id.replace("btn-modal-vim-", "")
            self.dismiss()
            app._open_vim_for_note(note_id)
        elif btn_id.startswith("btn-modal-obsidian-") and isinstance(app, AscendApp):
            note_id = btn_id.replace("btn-modal-obsidian-", "")
            uri = app.services.open_note_in_obsidian(note_id)
            app.notify(f"Launching Obsidian: {uri}", title="OBSIDIAN")
            self.dismiss()


class CalendarEventCreateModalScreen(ModalScreen[None]):
    """Modal dialog for creating a calendar event directly from the TUI."""

    def compose(self) -> ComposeResult:
        with Container(id="modal-dialog"):
            yield Static("CREATE NEW CALENDAR EVENT // OPERATIONAL SCHEDULE", classes="eyebrow")
            yield Label("Event Summary / Title:")
            yield Input(placeholder="e.g. Microlith Architecture Standup", id="event-summary-input")
            yield Label("Start Time (YYYY-MM-DD HH:MM):")
            yield Input(placeholder="2026-08-07 09:00", id="event-start-input")
            yield Label("End Time (YYYY-MM-DD HH:MM):")
            yield Input(placeholder="2026-08-07 10:00", id="event-end-input")
            yield Label("Location (Optional):")
            yield Input(placeholder="e.g. Google Meet / Room 4B", id="event-location-input")
            yield Label("Description (Optional):")
            yield Input(
                placeholder="e.g. Review sync reconciliation and WAL database",
                id="event-desc-input",
            )
            with Horizontal():
                yield Button("SAVE EVENT", id="btn-save-event", classes="button-primary")
                yield Button("CANCEL", id="btn-cancel-event")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id
        if btn_id == "btn-cancel-event":
            self.dismiss()
        elif btn_id == "btn-save-event":
            summary = self.query_one("#event-summary-input", Input).value.strip()
            start_str = self.query_one("#event-start-input", Input).value.strip()
            end_str = self.query_one("#event-end-input", Input).value.strip()
            location = self.query_one("#event-location-input", Input).value.strip()
            desc = self.query_one("#event-desc-input", Input).value.strip()

            if summary and start_str:
                try:
                    st_dt = datetime.strptime(start_str, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                    end_dt = datetime.strptime(end_str, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
                except ValueError:
                    self.app.notify(
                        "Use YYYY-MM-DD HH:MM for start and end",
                        title="INVALID EVENT",
                        severity="error",
                    )
                    return
                if end_dt <= st_dt:
                    self.app.notify(
                        "End time must be after start time", title="INVALID EVENT", severity="error"
                    )
                    return

                app = self.app
                if isinstance(app, AscendApp):
                    ev = app.services.add_calendar_event(
                        summary=summary,
                        start_time=st_dt,
                        end_time=end_dt,
                        description=desc,
                        location=location,
                    )
                    app.notify(f"Calendar Event Created: {ev.summary}", title="CALENDAR")
                    app._update_content()
            self.dismiss()


class TaskCard(Widget):
    """Focusable card widget representing a task with 2D arrow key navigation."""

    can_focus = True

    def __init__(
        self,
        task: Task,
        col_index: int = 0,
        card_index: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.task_item = task
        self.col_index = col_index
        self.card_index = card_index

    def compose(self) -> ComposeResult:
        p_str = self.task_item.priority.value.upper()
        tag_fmt = f" #{' #'.join(self.task_item.tags)}" if self.task_item.tags else ""
        yield Static(f"[bold]{self.task_item.title}[/bold]")
        yield Static(f"Priority: {p_str}{tag_fmt}", classes="eyebrow")
        with Horizontal():
            btn_prev = Button(
                "PREVIEW", id=f"btn-preview-task-{self.task_item.id}", classes="button-chip"
            )
            btn_prev.can_focus = False
            yield btn_prev
            if self.task_item.status.value != "done":
                btn_done = Button(
                    "MARK DONE", id=f"btn-move-done-{self.task_item.id}", classes="button-chip"
                )
                btn_done.can_focus = False
                yield btn_done
            else:
                yield Static("[DONE]", classes="badge-ok")

    def _open_preview(self) -> None:
        task = self.task_item
        sub = f"Status: {task.status.value} | Priority: {task.priority.value}"
        body = f"Created: {task.created_at.strftime('%Y-%m-%d')}\nTags: {', '.join(task.tags)}"
        self.app.push_screen(
            CardPreviewModalScreen(
                title=task.title,
                subtitle=sub,
                content=body,
                note_id=None,
            )
        )

    def on_key(self, event: events.Key) -> None:
        key = event.key
        if key == "enter":
            event.stop()
            event.prevent_default()
            self._open_preview()
        elif key in ("up", "down", "left", "right"):
            event.stop()
            event.prevent_default()
            self._navigate_kanban(key)

    def _navigate_kanban(self, key: str) -> None:
        app = self.app
        all_cards = list(app.query(TaskCard))
        if not all_cards:
            return

        cols: dict[int, list[TaskCard]] = {0: [], 1: [], 2: []}
        for card in all_cards:
            cols.setdefault(card.col_index, []).append(card)

        curr_col = self.col_index
        curr_cards = cols.get(curr_col, [])
        try:
            curr_idx = curr_cards.index(self)
        except ValueError:
            curr_idx = self.card_index

        if key == "up":
            if curr_idx > 0:
                curr_cards[curr_idx - 1].focus()
        elif key == "down":
            if curr_idx < len(curr_cards) - 1:
                curr_cards[curr_idx + 1].focus()
        elif key == "right":
            target_col = curr_col + 1
            while target_col <= 2 and not cols.get(target_col):
                target_col += 1
            if target_col <= 2 and cols.get(target_col):
                target_cards = cols[target_col]
                idx_to_focus = min(curr_idx, len(target_cards) - 1)
                target_cards[idx_to_focus].focus()
        elif key == "left":
            target_col = curr_col - 1
            while target_col >= 0 and not cols.get(target_col):
                target_col -= 1
            if target_col >= 0 and cols.get(target_col):
                target_cards = cols[target_col]
                idx_to_focus = min(curr_idx, len(target_cards) - 1)
                target_cards[idx_to_focus].focus()
            else:
                try:
                    app.query_one("#nav", ListView).focus()
                except Exception:
                    pass


class NoteCard(Widget):
    """Focusable card widget representing a note with vertical arrow key navigation."""

    can_focus = True

    def __init__(
        self,
        note: Any,
        note_index: int = 0,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.note = note
        self.note_index = note_index

    def compose(self) -> ComposeResult:
        tag_fmt = f" #{' #'.join(self.note.tags)}" if self.note.tags else ""
        with Horizontal():
            yield Static(f" • [bold]{self.note.title}[/bold] ({self.note.path}){tag_fmt}  ")
            btn_prev = Button(
                "PREVIEW", id=f"btn-preview-note-{self.note.id}", classes="button-chip"
            )
            btn_prev.can_focus = False
            yield btn_prev
            btn_vim = Button("EDIT (VIM)", id=f"btn-vim-note-{self.note.id}", classes="button-chip")
            btn_vim.can_focus = False
            yield btn_vim
            btn_obs = Button(
                "OBSIDIAN", id=f"btn-obsidian-note-{self.note.id}", classes="button-chip"
            )
            btn_obs.can_focus = False
            yield btn_obs

    def _open_preview(self) -> None:
        note = self.note
        self.app.push_screen(
            CardPreviewModalScreen(
                title=note.title,
                subtitle=f"Path: {note.path} | Tags: {', '.join(note.tags)}",
                content=note.content or "(Empty note content)",
                note_id=note.id,
            )
        )

    def on_key(self, event: events.Key) -> None:
        key = event.key
        if key == "enter":
            event.stop()
            event.prevent_default()
            self._open_preview()
        elif key in ("up", "down", "left"):
            event.stop()
            event.prevent_default()
            self._navigate_notes(key)

    def _navigate_notes(self, key: str) -> None:
        app = self.app
        all_notes = list(app.query(NoteCard))
        if not all_notes:
            return

        try:
            curr_idx = all_notes.index(self)
        except ValueError:
            curr_idx = self.note_index

        if key == "up":
            if curr_idx > 0:
                all_notes[curr_idx - 1].focus()
        elif key == "down":
            if curr_idx < len(all_notes) - 1:
                all_notes[curr_idx + 1].focus()
        elif key == "left":
            try:
                app.query_one("#nav", ListView).focus()
            except Exception:
                pass


class AsciiActivityWidget(Widget):
    """Dynamic ASCII activity visualization responding to terminal dimensions."""

    ticks = reactive(0)

    def on_mount(self) -> None:
        self.set_interval(0.15, self._tick)

    def _tick(self) -> None:
        self.ticks += 1

    def render(self) -> Text:
        w = max(30, self.size.width - 4)
        h = max(3, self.size.height - 2)

        chars = [" ", "░", "▒", "▓", "█", "▓", "▒", "░"]
        text = Text()

        text.append(" [SYSTEM ACTIVITY FIELD :: RESTRAINED PHOSPHOR] ", style="bold #5f8d68")
        text.append("\n")

        t = self.ticks * 0.2
        for y in range(h - 1):
            line = []
            for x in range(w):
                val = math.sin(x * 0.15 + t + y * 0.5) + math.cos(y * 0.3 - t * 0.5)
                idx = int((val + 2) * 1.8) % len(chars)
                line.append(chars[idx])
            text.append("".join(line), style="#5dff86")
            if y < h - 2:
                text.append("\n")

        return text


class AscendApp(App[None]):
    TITLE = "ASCEND"
    SUB_TITLE = "OPERATIONAL MICROLITH"
    CSS_PATH = "ascend.tcss"

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit"),
        Binding("1", "nav_today", "Today", show=False),
        Binding("2", "nav_tasks", "Tasks", show=False),
        Binding("3", "nav_notes", "Notes", show=False),
        Binding("4", "nav_study", "Study", show=False),
        Binding("5", "nav_system", "System", show=False),
        Binding("6", "nav_calendar", "Calendar", show=False),
        Binding("7", "nav_files", "Files", show=False),
        Binding("8", "nav_sync", "Sync", show=False),
        Binding("9", "nav_tools", "Tools", show=False),
        Binding("0", "nav_aws", "AWS", show=False),
        Binding("n", "new_task", "New Task"),
        Binding("m", "new_note", "New Note"),
        Binding("a", "new_event", "New Event"),
        Binding("c", "quick_capture", "Capture"),
        Binding("x", "mark_sessions", "Mark"),
        Binding("e", "edit_vim", "Edit", show=False),
        Binding("o", "open_obsidian", "Obsidian", show=False),
        Binding("v", "toggle_view", "View"),
        Binding("left", "focus_navigation", "Navigation", show=False),
        Binding("right", "focus_content", "Content", show=False),
        Binding("[", "nav_back", "Back", show=False),
        Binding("]", "nav_forward", "Forward", show=False),
        Binding("?", "guided_tips", "Help"),
        Binding("ctrl+p", "palette", "Commands"),
    ]

    current_section = reactive("TODAY")
    task_view_mode = reactive("KANBAN")  # KANBAN, GANTT, LIST
    calendar_view_mode = reactive("GRID")  # GRID, LIST, DAY
    active_tag_filter = reactive("ALL")
    notes_page = reactive(1)

    def __init__(self) -> None:
        super().__init__()
        self.services = AscendServices()
        self._nav_history: list[str] = ["TODAY"]
        self._nav_history_index = 0
        self._syncing_nav_selection = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="body"):
            with Vertical(id="sidebar"):
                yield Container(Static(ASCEND_MASCOT_ASCII), id="mascot-box")
                yield Static("NAVIGATION", classes="eyebrow")
                yield ListView(
                    *[
                        ListItem(
                            Label(f"{key}  {name}\n   {description}"),
                            id=f"nav-{name.lower()}",
                        )
                        for key, name, description in NAV_ITEMS
                    ],
                    id="nav",
                )
                yield Static("← nav   → content   [ ] history", id="nav-hints")
            with Container(id="main-content"):
                yield VerticalScroll(id="content-scroll")
        yield Footer()

    def on_mount(self) -> None:
        self._sync_nav_selection("TODAY")
        self._update_content()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if self._syncing_nav_selection:
            return
        if event.item and event.item.id:
            sec = event.item.id.replace("nav-", "").upper()
            self._navigate_to(sec)

    def watch_current_section(self, old_val: str, new_val: str) -> None:
        self._sync_nav_selection(new_val)
        self._update_content()

    def _sync_nav_selection(self, section: str) -> None:
        if section not in NAV_SECTIONS:
            return
        try:
            nav = self.query_one("#nav", ListView)
        except Exception:
            return
        index = NAV_SECTIONS.index(section)
        self._syncing_nav_selection = True
        try:
            nav.index = index
        finally:
            self._syncing_nav_selection = False

    def _navigate_to(self, section: str, *, record_history: bool = True) -> None:
        if section not in NAV_SECTIONS:
            self.notify(f"Unknown section: {section}", title="NAVIGATION", severity="error")
            return
        if section == self.current_section:
            self._sync_nav_selection(section)
            return
        if record_history:
            self._nav_history = self._nav_history[: self._nav_history_index + 1]
            self._nav_history.append(section)
            self._nav_history_index = len(self._nav_history) - 1
        self.current_section = section

    def watch_task_view_mode(self, old_val: str, new_val: str) -> None:
        if self.current_section == "TASKS":
            self._update_content()

    def watch_calendar_view_mode(self, old_val: str, new_val: str) -> None:
        if self.current_section == "CALENDAR":
            self._update_content()

    def watch_active_tag_filter(self, old_val: str, new_val: str) -> None:
        self._update_content()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id or ""
        if btn_id == "btn-top-quick-capture":
            self.action_quick_capture()
        elif btn_id == "btn-top-new-task":
            self.action_new_task()
        elif btn_id == "btn-top-new-note":
            self.action_new_note()
        elif btn_id == "btn-top-new-event":
            self.action_new_event()
        elif btn_id == "btn-notes-prev":
            if self.notes_page > 1:
                self.notes_page -= 1
                self._update_content()
        elif btn_id == "btn-notes-next":
            self.notes_page += 1
            self._update_content()
        elif btn_id == "btn-top-guided-tips":
            self.action_guided_tips()
        elif btn_id == "btn-top-sync-kanbn":
            tasks = self.services.sync_kanbn_board()
            self.notify(f"Kanbn Markdown Board synced: {len(tasks)} tasks", title="KANBN")
            self._update_content()
        elif btn_id == "btn-top-connect-google":
            url = self.services.start_guided_google_oauth()
            self.notify(f"Opening browser for Google OAuth: {url}", title="GOOGLE OAUTH")
        elif btn_id.startswith("btn-preview-note-"):
            note_id = btn_id.replace("btn-preview-note-", "")
            note = self.services.get_note(note_id)
            if note:
                self.push_screen(
                    CardPreviewModalScreen(
                        title=note.title,
                        subtitle=f"Path: {note.path} | Tags: {', '.join(note.tags)}",
                        content=note.content or "(Empty note content)",
                        note_id=note.id,
                    )
                )
        elif btn_id.startswith("btn-preview-task-"):
            task_id = btn_id.replace("btn-preview-task-", "")
            matched = [t for t in self.services.list_tasks(pending_only=False) if t.id == task_id]
            if matched:
                task = matched[0]
                sub = f"Status: {task.status.value} | Priority: {task.priority.value}"
                body = (
                    f"Created: {task.created_at.strftime('%Y-%m-%d')}\nTags: {', '.join(task.tags)}"
                )
                self.push_screen(
                    CardPreviewModalScreen(
                        title=task.title,
                        subtitle=sub,
                        content=body,
                        note_id=None,
                    )
                )
        elif btn_id.startswith("btn-vim-note-"):
            note_id = btn_id.replace("btn-vim-note-", "")
            self._open_vim_for_note(note_id)
        elif btn_id.startswith("btn-obsidian-note-"):
            note_id = btn_id.replace("btn-obsidian-note-", "")
            uri = self.services.open_note_in_obsidian(note_id)
            self.notify(f"Launching Obsidian: {uri}", title="OBSIDIAN")
        elif btn_id == "btn-top-ingest-email":
            self.push_screen(EmailIngestModalScreen())
        elif btn_id == "btn-top-toggle-view":
            self.action_toggle_view()
        elif btn_id.startswith("btn-fetch-file-"):
            file_id = btn_id.replace("btn-fetch-file-", "")
            self.services.fetch_remote_google_drive_file(file_id)
            self.notify(f"File fetched on demand: {file_id}", title="GOOGLE DRIVE")
            self._update_content()
        elif btn_id.startswith("btn-move-done-"):
            task_id = btn_id.replace("btn-move-done-", "")
            self.services.complete_task(task_id)
            self.notify("Task marked completed", title="KANBAN")
            self._update_content()
        elif btn_id.startswith("btn-tag-filter-"):
            tag_name = btn_id.replace("btn-tag-filter-", "")
            self.active_tag_filter = tag_name.upper()

    def _build_action_bar(self, section: str) -> Horizontal:
        """Keep global actions stable while exposing only section-relevant controls."""
        buttons: list[Button] = [
            Button("CAPTURE [c]", id="btn-top-quick-capture", classes="button-primary"),
        ]
        if section in {"TODAY", "TASKS"}:
            buttons.append(Button("+ TASK [n]", id="btn-top-new-task", classes="button-primary"))
        if section in {"TODAY", "NOTES"}:
            buttons.append(Button("+ NOTE [m]", id="btn-top-new-note", classes="button-primary"))
        if section in {"TODAY", "CALENDAR"}:
            buttons.append(Button("+ EVENT [a]", id="btn-top-new-event", classes="button-primary"))
        if section == "TASKS":
            buttons.extend(
                [
                    Button("VIEW [v]", id="btn-top-toggle-view"),
                    Button("SYNC KANBN", id="btn-top-sync-kanbn"),
                ]
            )
        elif section == "NOTES":
            buttons.append(Button("FILTER [v]", id="btn-top-toggle-view"))
        elif section == "CALENDAR":
            buttons.append(Button("VIEW [v]", id="btn-top-toggle-view"))
        elif section == "SYNC":
            buttons.append(
                Button("CONNECT GOOGLE", id="btn-top-connect-google", classes="button-primary")
            )
        elif section == "SYSTEM":
            buttons.append(
                Button("SETUP HELP [?]", id="btn-top-guided-tips", classes="button-primary")
            )
        if section in {"TODAY", "TASKS", "CALENDAR"}:
            buttons.append(Button("INGEST", id="btn-top-ingest-email"))
        return Horizontal(*buttons, classes="action-bar")

    def _update_content(self) -> None:
        scroll = self.query_one("#content-scroll", VerticalScroll)
        scroll.remove_children()

        sec = self.current_section

        action_bar = self._build_action_bar(sec)
        scroll.mount(action_bar)

        scroll.mount(Static("ASCEND // OPERATIONAL SURFACE", classes="eyebrow"))
        scroll.mount(
            Static(
                f"ASCEND / {sec}   [← sidebar · → workspace · [ ] history]", classes="screen-title"
            )
        )

        if sec == "TODAY":
            self._render_today(scroll)
        elif sec == "TASKS":
            self._render_tasks(scroll)
        elif sec == "NOTES":
            self._render_notes(scroll)
        elif sec == "STUDY":
            self._render_study(scroll)
        elif sec == "CALENDAR":
            self._render_calendar(scroll)
        elif sec == "FILES":
            self._render_files(scroll)
        elif sec == "SYNC":
            self._render_sync(scroll)
        elif sec == "TOOLS":
            self._render_tools(scroll)
        elif sec == "SYSTEM":
            self._render_system(scroll)
        elif sec == "AWS":
            self._render_aws(scroll)

    def _render_today(self, container: VerticalScroll) -> None:
        dashboard = self.services.get_today_dashboard()

        stats_row = Horizontal(
            Container(
                Label(str(dashboard.openTaskCount), classes="stat-value"),
                Label("OPEN TASKS", classes="stat-label"),
                classes="stat-box",
            ),
            Container(
                Label(f"{dashboard.studyMinutes} MIN", classes="stat-value"),
                Label("STUDY TODAY", classes="stat-label"),
                classes="stat-box",
            ),
            Container(
                Label(dashboard.healthStatus, classes="stat-value badge-ok"),
                Label("HEALTH", classes="stat-label"),
                classes="stat-box",
            ),
            Container(
                Label(dashboard.syncStatus, classes="stat-value badge-idle"),
                Label("SYNC STATE", classes="stat-label"),
                classes="stat-box",
            ),
            classes="panel",
        )
        container.mount(stats_row)

        marks = {"done": "[green]✓[/green]", "skipped": "[red]✗[/red]", "planned": "[dim]·[/dim]"}
        session_widgets: list[Widget] = []
        try:
            sessions = self.services.list_plan_sessions()
            done = sum(s["status"] == "done" for s in sessions)
            session_widgets.append(
                Static(
                    f"PLAN SESSIONS :: {done}/{len(sessions)} DONE   \\[x] mark", classes="eyebrow"
                )
            )
            for i, s in enumerate(sessions, 1):
                start = datetime.fromisoformat(s["start"])
                end = datetime.fromisoformat(s["end"])
                session_widgets.append(
                    Static(f" {i:>2} {marks[s['status']]} {start:%H:%M}–{end:%H:%M}  {s['title']}")
                )
            if not sessions:
                session_widgets.append(Static(" No plan sessions today."))
        except Exception as exc:
            session_widgets = [
                Static("PLAN SESSIONS", classes="eyebrow"),
                Static(f"[yellow]Google Calendar unavailable:[/yellow] {exc}"),
            ]
        container.mount(Container(*session_widgets, classes="panel"))

        from ascend.infrastructure.open_data import format_brief

        container.mount(
            Container(
                Static("OUTSIDE :: WEATHER · AIR · HOLIDAY · FX", classes="eyebrow"),
                Static(format_brief(self.services.open_data.brief())),
                classes="panel",
            )
        )
        container.mount(AsciiActivityWidget(classes="ascii-widget"))

        if dashboard.activeStudySubject:
            container.mount(
                Static(
                    f"ACTIVE STUDY SESSION :: {dashboard.activeStudySubject}",
                    classes="panel badge-ok",
                )
            )

        task_widgets: list[Widget] = [Static("RECENT TASKS & VAULT ACTIVITY", classes="eyebrow")]
        tasks = self.services.list_tasks(pending_only=True)[:5]
        if tasks:
            for t in tasks:
                p_str = t.priority.value.upper()
                due_str = t.due_date or "N/A"
                tag_str = f" [{', '.join(t.tags)}]" if t.tags else ""
                task_widgets.append(
                    Static(f" [TODO] [{p_str}] {t.title}{tag_str} (due: {due_str})")
                )
        else:
            task_widgets.append(Static("No open tasks. System optimal."))

        task_widgets.append(Static("\nRECENT VAULT NOTES", classes="eyebrow"))
        notes = self.services.list_notes()[:3]
        if notes:
            for n in notes:
                task_widgets.append(Static(f" • {n.title} ({n.path}) [{', '.join(n.tags)}]"))
        else:
            task_widgets.append(Static("No vault notes indexed."))

        container.mount(Container(*task_widgets, classes="panel"))

    def _render_tasks(self, container: VerticalScroll) -> None:
        tasks = self.services.list_tasks()

        if self.active_tag_filter != "ALL":
            tasks = [
                t
                for t in tasks
                if self.active_tag_filter.lower() in [tag.lower() for tag in t.tags]
            ]

        controls = Horizontal(
            Static(f"VIEW:{self.task_view_mode} | TAG:{self.active_tag_filter}"),
            Button("ALL", id="btn-tag-filter-all", classes="button-chip"),
            Button("#high", id="btn-tag-filter-high", classes="button-chip"),
            Button("#android", id="btn-tag-filter-android", classes="button-chip"),
            Button("#architecture", id="btn-tag-filter-architecture", classes="button-chip"),
            classes="panel",
        )
        container.mount(controls)

        if self.task_view_mode == "KANBAN":
            self._render_tasks_kanban(container, tasks)
        elif self.task_view_mode == "GANTT":
            self._render_tasks_gantt(container, tasks)
        else:
            self._render_tasks_list(container, tasks)

    def _render_tasks_kanban(self, container: VerticalScroll, tasks: list[Task]) -> None:
        todo_tasks = [t for t in tasks if t.status.value == "todo"]
        in_prog_tasks = [t for t in tasks if t.status.value == "in_progress"]
        done_tasks = [t for t in tasks if t.status.value == "done"]

        def build_column(title: str, col_idx: int, task_list: list[Task]) -> Container:
            col_widgets: list[Widget] = [
                Static(f"[bold green]=== {title} ({len(task_list)}) ===[/bold green]")
            ]
            if not task_list:
                col_widgets.append(Static("[dim]No tasks[/dim]"))
            for card_idx, t in enumerate(task_list):
                card = TaskCard(
                    task=t,
                    col_index=col_idx,
                    card_index=card_idx,
                    classes="card-task",
                    id=f"card-task-{t.id}",
                )
                col_widgets.append(card)
            return Container(*col_widgets, classes="kanban-col")

        kanban_row = Horizontal(
            build_column("TODO", 0, todo_tasks),
            build_column("IN PROGRESS", 1, in_prog_tasks),
            build_column("DONE", 2, done_tasks),
        )
        container.mount(kanban_row)

    def _render_tasks_gantt(self, container: VerticalScroll, tasks: list[Task]) -> None:
        self.services.generate_gantt_schedule()

        gantt_widgets: list[Widget] = [
            Static("MERMAID GANTT TIMELINE SCHEDULE [SYNCED TO OBSIDIAN]", classes="eyebrow"),
            Static("Vault File: .ascend/vault/gantt_schedule.md (renders natively in Obsidian)\n"),
            Static("SCALE: [W1] ░░░░░  [W2] ▒▒▒▒▒  [W3] ▓▓▓▓▓  [W4] █████\n"),
        ]

        for t in tasks:
            p_val = t.priority.value.upper()
            st_val = t.status.value.upper()
            bar = "████████████████░░░░░░░░" if st_val == "DONE" else "▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░"
            gantt_widgets.append(Static(f"[{st_val:^8}] [{p_val:^4}] {t.title:<32} |{bar}|"))

        container.mount(Container(*gantt_widgets, classes="panel"))

    def _render_tasks_list(self, container: VerticalScroll, tasks: list[Task]) -> None:
        list_widgets: list[Widget] = [Static(f"TASKS LIST VIEW ({len(tasks)})", classes="eyebrow")]
        for t in tasks:
            p_str = t.priority.value.upper()
            tag_fmt = f" #{' #'.join(t.tags)}" if t.tags else ""
            card = Horizontal(
                Static(f" • [bold]{t.title}[/bold] [{t.status.value.upper()}] ({p_str}){tag_fmt}"),
                Button("PREVIEW", id=f"btn-preview-task-{t.id}", classes="button-chip"),
                classes="card-task",
                id=f"card-task-{t.id}",
            )
            card.can_focus = True
            list_widgets.append(card)
        container.mount(Container(*list_widgets, classes="panel"))

    def _render_notes(self, container: VerticalScroll) -> None:
        notes = self.services.list_notes()
        all_tags: set[str] = set()
        for n in notes:
            all_tags.update(n.tags)

        if self.active_tag_filter != "ALL":
            notes = [
                n for n in notes if self.active_tag_filter.lower() in [t.lower() for t in n.tags]
            ]

        tag_buttons: list[Widget] = [Button("ALL", id="btn-tag-filter-all", classes="button-chip")]
        for tag in sorted(all_tags):
            tag_buttons.append(Button(f"#{tag}", id=f"btn-tag-filter-{tag}", classes="button-chip"))

        tag_bar = Horizontal(*tag_buttons, classes="panel")
        container.mount(tag_bar)

        per_page = 5
        total_pages = max(1, math.ceil(len(notes) / per_page))
        page = min(max(1, self.notes_page), total_pages)
        self.notes_page = page

        start_idx = (page - 1) * per_page
        paged_notes = notes[start_idx : start_idx + per_page]

        note_widgets: list[Widget] = [
            Static(
                f"INDEXED VAULT NOTES ({len(notes)} total) - PAGE {page} OF {total_pages}",
                classes="eyebrow",
            )
        ]
        if not paged_notes:
            note_widgets.append(Static("No notes on this page."))
        else:
            for idx, n in enumerate(paged_notes):
                card = NoteCard(
                    note=n,
                    note_index=idx,
                    classes="card-task",
                    id=f"card-note-{n.id}",
                )
                note_widgets.append(card)

        nav_row = Horizontal(
            Button("PREV PAGE", id="btn-notes-prev", classes="button-chip"),
            Static(f" Page [bold green]{page}[/bold green] / {total_pages} ", classes="eyebrow"),
            Button("NEXT PAGE", id="btn-notes-next", classes="button-chip"),
        )
        note_widgets.append(nav_row)

        container.mount(Container(*note_widgets, classes="panel"))

    def _render_study(self, container: VerticalScroll) -> None:
        active = self.services.get_active_study()
        sessions = self.services.list_study_sessions()
        today_mins = self.services.study_repo.get_today_minutes()

        study_widgets: list[Widget] = []
        if active:
            st_time = active.started_at.strftime("%H:%M")
            study_widgets.append(
                Static(
                    f"ACTIVE SESSION: {active.subject} (Started: {st_time})",
                    classes="badge-ok",
                )
            )
        else:
            study_widgets.append(Static("STATUS: IDLE - No active study session."))

        study_widgets.append(
            Static(f"\nTOTAL STUDY TODAY: {today_mins} MINUTES", classes="eyebrow")
        )

        if sessions:
            table: DataTable[str] = DataTable()
            table.add_columns("ID", "Subject", "Duration", "Started At")
            for s in sessions:
                dur = f"{s.duration_minutes} min" if s.ended_at else "RUNNING"
                table.add_row(s.id[:8], s.subject, dur, s.started_at.strftime("%Y-%m-%d %H:%M"))
            study_widgets.append(table)

        container.mount(Container(*study_widgets, classes="panel"))

    def _render_calendar(self, container: VerticalScroll) -> None:
        events = self.services.list_calendar_events()

        controls = Static(
            f"CALENDAR VIEW: [bold green]{self.calendar_view_mode}[/bold green]\n"
            "(press 'v' to switch: GRID | DAY | LIST)",
            classes="panel eyebrow",
        )
        container.mount(controls)

        if self.calendar_view_mode == "GRID":
            self._render_calendar_grid(container, events)
        elif self.calendar_view_mode == "DAY":
            self._render_calendar_day(container, events)
        else:
            self._render_calendar_list(container, events)

    def _render_calendar_grid(self, container: VerticalScroll, events: list[CalendarEvent]) -> None:
        now = datetime.now().astimezone()
        year, month = now.year, now.month
        by_day: dict[int, int] = {}
        for event in events:
            local_start = event.start_time.astimezone()
            if local_start.year == year and local_start.month == month:
                by_day[local_start.day] = by_day.get(local_start.day, 0) + 1

        cal = calendar_lib.Calendar(firstweekday=6)
        weeks = cal.monthdayscalendar(year, month)
        lines = [
            " Sun │ Mon │ Tue │ Wed │ Thu │ Fri │ Sat ",
            "─────┼─────┼─────┼─────┼─────┼─────┼─────",
        ]
        for week in weeks:
            cells: list[str] = []
            for day in week:
                if day == 0:
                    cells.append("     ")
                elif day == now.day:
                    marker = "*" if by_day.get(day) else " "
                    cells.append(f"[{day:02d}{marker}]")
                elif by_day.get(day):
                    cells.append(f" {day:02d}* ")
                else:
                    cells.append(f" {day:02d}  ")
            lines.append("│".join(cells))

        grid_widgets: list[Widget] = [
            Static(
                f"{calendar_lib.month_name[month].upper()} {year} // * = EVENT", classes="eyebrow"
            ),
            Static("\n".join(lines)),
            Static(f"\nEVENTS THIS MONTH ({sum(by_day.values())})", classes="eyebrow"),
        ]
        month_events = sorted(
            [
                e
                for e in events
                if e.start_time.astimezone().year == year
                and e.start_time.astimezone().month == month
            ],
            key=lambda e: e.start_time,
        )
        if not month_events:
            grid_widgets.append(Static("No events scheduled this month."))
        for event in month_events:
            local_start = event.start_time.astimezone()
            grid_widgets.append(
                Static(
                    f" • {local_start:%d %H:%M}  {event.summary}"
                    + (f" @ {event.location}" if event.location else "")
                )
            )
        container.mount(Container(*grid_widgets, classes="panel"))

    def _render_calendar_day(self, container: VerticalScroll, events: list[CalendarEvent]) -> None:
        today = datetime.now().astimezone().date()
        todays_events = sorted(
            [e for e in events if e.start_time.astimezone().date() == today],
            key=lambda e: e.start_time,
        )
        day_widgets: list[Widget] = [
            Static(f"DAY AGENDA // {today.isoformat()}", classes="eyebrow"),
        ]
        if not todays_events:
            day_widgets.append(Static("No events scheduled today."))
        else:
            for event in todays_events:
                start = event.start_time.astimezone()
                end = event.end_time.astimezone()
                location = f" @ {event.location}" if event.location else ""
                day_widgets.append(
                    Static(f"{start:%H:%M}–{end:%H:%M} ── {event.summary}{location}")
                )
        container.mount(Container(*day_widgets, classes="panel"))

    def _render_calendar_list(self, container: VerticalScroll, events: list[CalendarEvent]) -> None:
        cal_widgets: list[Widget] = [
            Static(f"CALENDAR AGENDA LIST ({len(events)})", classes="eyebrow")
        ]
        if not events:
            cal_widgets.append(Static("No events scheduled."))
        else:
            table: DataTable[str] = DataTable()
            table.add_columns("ID", "Summary", "Start Time", "End Time", "Location")
            for e in events:
                table.add_row(
                    e.id[:8],
                    e.summary,
                    e.start_time.strftime("%Y-%m-%d %H:%M"),
                    e.end_time.strftime("%Y-%m-%d %H:%M"),
                    e.location or "-",
                )
            cal_widgets.append(table)
        container.mount(Container(*cal_widgets, classes="panel"))

    def _render_files(self, container: VerticalScroll) -> None:
        artifacts = self.services.list_files()
        file_widgets: list[Widget] = [
            Static(f"INDEXED FILESYSTEM ARTIFACTS ({len(artifacts)})", classes="eyebrow")
        ]
        if not artifacts:
            file_widgets.append(Static("No files cataloged. Use 'ascend files index'."))
        else:
            table: DataTable[str] = DataTable()
            table.add_columns("ID", "Filename", "Path", "Size", "MIME Type")
            for f in artifacts:
                table.add_row(f.id[:8], f.filename, f.path, f"{f.size_bytes} B", f.mime_type)
            file_widgets.append(table)
        container.mount(Container(*file_widgets, classes="panel"))

    def _render_sync(self, container: VerticalScroll) -> None:
        health = self.services.get_health()
        conflicts = self.services.get_sync_conflicts()
        plan = self.services.reconcile_sync(dry_run=True)
        drive_state = health.adapters.get("google_drive", {}).get("status")
        catalog: list[dict[str, Any]] = []
        if drive_state == "online":
            try:
                catalog = self.services.list_remote_google_drive_catalog()
            except Exception as exc:
                self.notify(str(exc), title="GOOGLE DRIVE", severity="error")

        sync_widgets: list[Widget] = [
            Static("SYNC ADAPTERS & TRANSPORT MONITOR", classes="eyebrow"),
        ]

        for adapter_name in ("google_drive", "google_tasks", "syncthing"):
            info = health.adapters.get(adapter_name, {})
            st = str(info.get("status", "unknown")).upper()
            dt = str(info.get("details", ""))
            sync_widgets.append(Static(f" • {adapter_name.upper()}: [{st}] {dt}"))

        sync_widgets.append(
            Static(
                f"\nREMOTE GOOGLE DRIVE CATALOG ({len(catalog)} files - ON-DEMAND FETCH)",
                classes="eyebrow",
            )
        )
        for item in catalog:
            is_dl = item.get("is_downloaded", False)
            st_text = "[DOWNLOADED]" if is_dl else "[REMOTE (NOT DOWNLOADED)]"
            row = Horizontal(
                Static(f" • {item['name']} ({item['size_bytes']} B) {st_text}  "),
                Button("FETCH FILE", id=f"btn-fetch-file-{item['id']}", classes="button-chip")
                if not is_dl
                else Static("FETCHED", classes="badge-ok"),
                classes="card-task",
            )
            sync_widgets.append(row)

        sync_widgets.append(Static(f"\nACTIVE CONFLICTS ({len(conflicts)})", classes="eyebrow"))
        if conflicts:
            for c in conflicts:
                sync_widgets.append(
                    Static(
                        f" • [CONFLICT] [{c.id[:8]}] {c.local_path} <-> {c.conflict_path}",
                        classes="badge-warn",
                    )
                )
        else:
            sync_widgets.append(Static("No unresolved conflicts. Vault preserved."))

        sync_widgets.append(
            Static(
                f"\nDRY-RUN RECONCILIATION PLAN ({len(plan.actions)} actions)", classes="eyebrow"
            )
        )
        if plan.actions:
            table: DataTable[str] = DataTable()
            table.add_columns("Action", "Entity Path", "Details")
            for act in plan.actions:
                table.add_row(act.action_type, act.entity_path, act.details)
            sync_widgets.append(table)

        container.mount(Container(*sync_widgets, classes="panel"))

    def _render_system(self, container: VerticalScroll) -> None:
        health = self.services.get_health()
        res = self.services.get_system_resources()
        sessions = self.services.list_terminal_sessions()
        snippets = self.services.list_snippets()
        tldr_page = self.services.get_tldr("ascend")

        sys_widgets: list[Widget] = [
            Static(
                f"CORE SYSTEM STATUS :: {health.status.upper()} (v{health.version})",
                classes="eyebrow",
            ),
            Static("REAL-TIME RESOURCE MONITOR (BPYTOP)", classes="eyebrow"),
            Static(f" • CPU LOAD : [bold green]{res.cpu_percent}%[/bold green]"),
            Static(f" • RAM USAGE: [bold green]{res.memory_used_mb} MB[/bold green]"),
            Static(f" • DISK     : [bold green]{res.disk_used_gb} GB[/bold green]"),
            Static(f" • PROCESSES: [bold green]{res.process_count} active[/bold green]\n"),
            Static(f"TERMINAL MULTIPLEXER SESSIONS (TMUX) ({len(sessions)})", classes="eyebrow"),
        ]

        for s in sessions:
            st = "ACTIVE" if s.active else "idle"
            sys_widgets.append(Static(f" • Session: [bold]{s.name}[/bold] ({st})"))

        sys_widgets.append(
            Static(f"\nCOMMAND SNIPPETS (PET) ({len(snippets)} saved)", classes="eyebrow")
        )
        if snippets:
            for snip in snippets:
                sys_widgets.append(Static(f" • [bold]{snip.title}[/bold] -> `{snip.command}`"))
        else:
            sys_widgets.append(Static("No snippets saved. Use 'ascend snippet add'."))

        sys_widgets.append(
            Static(
                f"\nQUICK COMMAND GUIDANCE (TLDR :: {tldr_page.command.upper()})", classes="eyebrow"
            )
        )
        for ex in tldr_page.examples:
            sys_widgets.append(
                Static(f" • {ex['description']}: [bold green]{ex['cmd']}[/bold green]")
            )

        container.mount(Container(*sys_widgets, classes="panel"))

    def _render_aws(self, container: VerticalScroll) -> None:
        from ascend.infrastructure.aws_inventory import render_diagram

        snapshot = self.services.get_aws_snapshot()
        if not snapshot:
            container.mount(
                Container(
                    Static("AWS :: NO SNAPSHOT", classes="eyebrow"),
                    Static("Run 'ascend aws snapshot' (the daily timer does this automatically)."),
                    classes="panel",
                )
            )
            return

        taken = datetime.fromisoformat(snapshot["taken_at"]).astimezone()
        age_h = (datetime.now(taken.tzinfo) - taken).total_seconds() / 3600
        stale = "  [bold red]STALE[/bold red]" if age_h > 36 else ""
        costs = snapshot.get("costs") or {}
        cost_widgets: list[Widget] = [
            Static(
                f"AWS {snapshot['account']} :: snapshot {taken:%Y-%m-%d %H:%M}{stale}",
                classes="eyebrow",
            ),
            Static(
                f" • THIS MONTH : [bold green]${costs.get('mtd_gross', 0):.2f}[/bold green] used"
                f" (projected ${costs.get('month_projection', 0):.2f})"
            ),
            Static(
                f" • RUN-RATE   : [bold green]~${costs.get('run_rate', 0):.2f}/mo[/bold green]"
                f"  (fixed resources ~${snapshot['estimated_monthly_fixed']:.2f}/mo)"
            ),
            Static(
                f" • CREDITS    : [bold green]${costs.get('credits_remaining', 0):.2f}[/bold green]"
                f" left of ${self.services.settings.aws_credit_total:.0f}"
                f" → ~{costs.get('credit_months_left') or '?'} months at this rate"
            ),
        ]
        for budget in snapshot.get("budgets", []):
            cost_widgets.append(
                Static(
                    f" • BUDGET     : {budget['name']} ${budget['actual']:.2f} /"
                    f" ${budget['limit']:.2f} (forecast ${budget['forecast']:.2f})"
                )
            )
        months = (costs.get("months") or [])[-1:]
        if months and months[0]["by_service"]:
            cost_widgets.append(
                Static("COST BY SERVICE (THIS MONTH, BEFORE CREDITS)", classes="eyebrow")
            )
            top = max(months[0]["by_service"].values())
            for service, amount in months[0]["by_service"].items():
                bar = "█" * max(1, round(amount / top * 24))
                cost_widgets.append(
                    Static(f" {service[:38]:<38} [green]{bar}[/green] ${amount:.2f}")
                )
        for error in snapshot.get("errors", []):
            cost_widgets.append(Static(f"[yellow]warn[/yellow] {error}"))
        container.mount(Container(*cost_widgets, classes="panel"))

        for _title, tree in render_diagram(snapshot):
            container.mount(Container(Static(tree), classes="panel"))

    def _render_tools(self, container: VerticalScroll) -> None:
        mandel = self.services.render_mandelbrot(36, 10)
        spark = self.services.generate_sparkline([10, 40, 25, 80, 50, 95, 60])
        color = self.services.analyze_color_hex("#5dff86")
        chart = self.services.render_lowchart([15, 45, 30, 85, 60])
        health = self.services.get_health()

        tool_widgets: list[Widget] = [
            Static("LOCAL VISUAL TOOLS", classes="eyebrow"),
            Static("These renderers execute locally and do not fabricate network data."),
            Static("\nMANDELBROT", classes="eyebrow"),
            Static(mandel),
            Static("\nSPARKLINE", classes="eyebrow"),
            Static(f" • Activity Stream: [bold green]{spark}[/bold green]"),
            Static("\nCOLOR ANALYSIS", classes="eyebrow"),
            Static(f" • {color.hex_code} -> RGB{color.rgb} HSL{color.hsl}"),
            Static("\nBAR GRAPH", classes="eyebrow"),
            Static(chart),
            Static("\nEXTERNAL CAPABILITIES", classes="eyebrow"),
        ]
        for name, state in sorted(health.adapters.items()):
            tool_widgets.append(Static(f" • {name}: {state['status']} — {state['details']}"))
        container.mount(Container(*tool_widgets, classes="panel"))

    # --- Actions ---
    def action_new_task(self) -> None:
        self.push_screen(TaskCreateModalScreen())

    def action_new_note(self) -> None:
        self.push_screen(NoteCreateModalScreen())

    def action_new_event(self) -> None:
        self.push_screen(CalendarEventCreateModalScreen())

    def action_quick_capture(self) -> None:
        self.push_screen(QuickCaptureModalScreen())

    def action_mark_sessions(self) -> None:
        self.push_screen(SessionMarkModalScreen())

    def action_focus_navigation(self) -> None:
        try:
            self.query_one("#nav", ListView).focus()
        except Exception:
            return

    def action_nav_back(self) -> None:
        if self._nav_history_index <= 0:
            return
        self._nav_history_index -= 1
        self._navigate_to(self._nav_history[self._nav_history_index], record_history=False)

    def action_nav_forward(self) -> None:
        if self._nav_history_index >= len(self._nav_history) - 1:
            return
        self._nav_history_index += 1
        self._navigate_to(self._nav_history[self._nav_history_index], record_history=False)

    def action_focus_content(self) -> None:
        focused = self.focused
        if isinstance(focused, (TaskCard, NoteCard)):
            return

        scroll = self.query_one("#content-scroll", VerticalScroll)

        task_cards = list(scroll.query(TaskCard))
        if task_cards:
            task_cards[0].focus()
            self.notify("Focused Kanban Task Card", title="CARD NAVIGATION")
            return

        note_cards = list(scroll.query(NoteCard))
        if note_cards:
            note_cards[0].focus()
            self.notify("Focused Vault Note Card", title="CARD NAVIGATION")
            return

        focusable = scroll.query("Button, Input, ListItem, DataTable")
        if focusable:
            first_w = focusable.first()
            first_w.focus()
            self.notify(f"Focused main panel widget: {first_w.id or first_w}", title="NAVIGATION")
        else:
            scroll.focus()
            self.notify("Focused main content scroll panel", title="NAVIGATION")

    def action_guided_tips(self) -> None:
        self.push_screen(GuidedTipsModalScreen())

    def _open_vim_for_note(self, note_id: str) -> None:
        note = self.services.get_note(note_id)
        if not note:
            self.notify("Note not found", title="VIM EDITOR")
            return
        full_path = self.services.settings.resolved_vault_path / note.path
        editor = os.getenv("EDITOR", "vim")
        with self.suspend():
            subprocess.run([editor, str(full_path)])
        self.notify(f"Finished editing in Vim: {note.title}", title="VIM EDITOR")
        self._update_content()

    def action_edit_vim(self) -> None:
        notes = self.services.list_notes()
        if notes:
            self._open_vim_for_note(notes[0].id)
        else:
            self.notify("No notes available to edit", title="VIM EDITOR")

    def action_open_obsidian(self) -> None:
        notes = self.services.list_notes()
        if notes:
            uri = self.services.open_note_in_obsidian(notes[0].id)
            self.notify(f"Opening Obsidian: {uri}", title="OBSIDIAN")
        else:
            self.notify("No notes available to open", title="OBSIDIAN")

    def action_nav_today(self) -> None:
        self._navigate_to("TODAY")

    def action_nav_tasks(self) -> None:
        self._navigate_to("TASKS")

    def action_nav_notes(self) -> None:
        self._navigate_to("NOTES")

    def action_nav_study(self) -> None:
        self._navigate_to("STUDY")

    def action_nav_calendar(self) -> None:
        self._navigate_to("CALENDAR")

    def action_nav_files(self) -> None:
        self._navigate_to("FILES")

    def action_nav_sync(self) -> None:
        self._navigate_to("SYNC")

    def action_nav_tools(self) -> None:
        self._navigate_to("TOOLS")

    def action_nav_aws(self) -> None:
        self._navigate_to("AWS")

    def action_nav_system(self) -> None:
        self._navigate_to("SYSTEM")

    def action_toggle_view(self) -> None:
        if self.current_section == "TASKS":
            modes = ["KANBAN", "GANTT", "LIST"]
            idx = (modes.index(self.task_view_mode) + 1) % len(modes)
            self.task_view_mode = modes[idx]
            self.notify(f"Task View: {self.task_view_mode}", title="TASKS")
        elif self.current_section == "CALENDAR":
            modes = ["GRID", "DAY", "LIST"]
            idx = (modes.index(self.calendar_view_mode) + 1) % len(modes)
            self.calendar_view_mode = modes[idx]
            self.notify(f"Calendar View: {self.calendar_view_mode}", title="CALENDAR")
        elif self.current_section == "NOTES":
            tags = ["ALL", "architecture", "docs", "log"]
            idx = (tags.index(self.active_tag_filter) if self.active_tag_filter in tags else 0) + 1
            self.active_tag_filter = tags[idx % len(tags)]
            self.notify(f"Note Tag Filter: {self.active_tag_filter}", title="NOTES")

    def action_palette(self) -> None:
        self.notify(
            "Command palette ready: press 'n' (new task), 'm' (new note), 'v' (views)",
            title="ASCEND LYNX",
        )


if __name__ == "__main__":
    AscendApp().run()
