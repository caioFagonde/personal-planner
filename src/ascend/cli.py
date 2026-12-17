from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from ascend.application.services import AscendServices
from ascend.config import Settings

app = typer.Typer(no_args_is_help=True, help="Ascend personal operations microlith")
task_app = typer.Typer(help="Manage tasks")
note_app = typer.Typer(help="Manage notes & vault link graph")
study_app = typer.Typer(help="Manage study sessions")
calendar_app = typer.Typer(help="Manage calendar events & ICS import/export")
files_app = typer.Typer(help="Manage indexed filesystem artifacts")
ingest_app = typer.Typer(help="Manage Docling document & FFmpeg media ingestion jobs")
sync_app = typer.Typer(help="Manage sync adapters & reconciliation")
ai_app = typer.Typer(help="Use the configured local llama.cpp assistant")
aws_app = typer.Typer(help="AWS inventory diagram and cost snapshot")

app.add_typer(task_app, name="task")
app.add_typer(note_app, name="note")
app.add_typer(study_app, name="study")
app.add_typer(calendar_app, name="calendar")
app.add_typer(files_app, name="files")
app.add_typer(ingest_app, name="ingest")
app.add_typer(sync_app, name="sync")
app.add_typer(ai_app, name="ai")
app.add_typer(aws_app, name="aws")

console = Console()


@app.command()
def init() -> None:
    """Create safe local directories and database tables."""
    services = AscendServices()
    console.print(f"[bold green]ASCEND INITIALIZED[/bold green] :: {services.settings.home}")
    console.print(f"  Database : {services.settings.database_path}")
    console.print(f"  Vault    : {services.settings.vault_path}")


@app.command(name="seed-demo")
def seed_demo() -> None:
    """Seed deterministic demo data."""
    services = AscendServices()
    res = services.seed_demo_data()
    console.print("[bold green]DEMO SEED COMPLETE[/bold green]")
    t_cnt = res["tasks"]
    n_cnt = res["notes"]
    s_cnt = res["study_sessions"]
    console.print(f"  Created {t_cnt} tasks, {n_cnt} notes, {s_cnt} study session.")


# --- Task Subcommands ---
@task_app.command(name="add")
def task_add(
    title: str = typer.Argument(..., help="Task title"),
    priority: str = typer.Option("med", help="Priority (low, med, high)"),
    due: str | None = typer.Option(None, help="Due date (YYYY-MM-DD)"),
    tags: str = typer.Option("", "--tags", "-t", help="Comma-separated tags"),
    secretary: bool = typer.Option(
        False, "--secretary", help="Delegate to secretary (notify + email/sms)"
    ),
    notify_secretary: bool = typer.Option(
        False, "--notify-secretary", help="Notify secretary (FYI only)"
    ),
    delegate: str | None = typer.Option(None, "--delegate", help="Delegate to a named contact"),
) -> None:
    """Add a new task."""
    services = AscendServices()
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []

    intent = "none"
    delegate_to = None
    if secretary or delegate == "secretary":
        intent = "delegate"
        delegate_to = "secretary"
    elif notify_secretary:
        intent = "notify"
        delegate_to = "secretary"
    elif delegate:
        intent = "delegate"
        delegate_to = delegate

    task = services.add_task(
        title=title,
        priority=priority,
        due_date=due,
        tags=tag_list,
        communication_intent=intent,
        delegate_to=delegate_to,
    )
    console.print(
        f"[green]TASK ADDED[/green] [{task.id[:8]}] {task.title} (priority: {task.priority.value})"
    )
    if delegate_to:
        console.print(f"  [cyan]→ {intent.upper()} queued for contact '{delegate_to}'[/cyan]")


@task_app.command(name="list")
def task_list(
    pending_only: bool = typer.Option(False, "--pending", "-p", help="Show pending tasks only"),
) -> None:
    """List tasks."""
    services = AscendServices()
    tasks = services.list_tasks(pending_only=pending_only)
    if not tasks:
        console.print("[dim]No tasks found.[/dim]")
        return

    table = Table(title="ASCEND TASKS", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Status", width=8)
    table.add_column("Priority", width=8)
    table.add_column("Title")
    table.add_column("Tags", style="cyan")
    table.add_column("Due Date", style="dim")

    for t in tasks:
        status_fmt = "[green]DONE[/green]" if t.status.value == "done" else "[yellow]TODO[/yellow]"
        table.add_row(
            t.id[:8],
            status_fmt,
            t.priority.value.upper(),
            t.title,
            ", ".join(t.tags),
            t.due_date or "-",
        )

    console.print(table)


@task_app.command(name="gantt")
def task_gantt() -> None:
    """Generate and display native Mermaid Gantt chart schedule."""
    services = AscendServices()
    mermaid_code = services.generate_gantt_schedule()
    console.print("[bold green]ASCEND MERMAID GANTT TIMELINE SCHEDULE[/bold green]")
    console.print("[dim]Saved to vault file: .ascend/vault/gantt_schedule.md[/dim]\n")
    console.print(mermaid_code)


@task_app.command(name="done")
def task_done(task_id: str = typer.Argument(..., help="Task ID or ID prefix")) -> None:
    """Mark a task as completed."""
    services = AscendServices()
    all_tasks = services.list_tasks()
    target = None
    for t in all_tasks:
        if t.id == task_id or t.id.startswith(task_id):
            target = t
            break

    if not target:
        console.print(f"[bold red]ERROR:[/bold red] Task not found matching '{task_id}'")
        raise typer.Exit(code=1)

    completed = services.complete_task(target.id)
    if completed:
        console.print(f"[green]TASK COMPLETED[/green] [{completed.id[:8]}] {completed.title}")


# --- Note Subcommands ---
@note_app.command(name="add")
def note_add(
    title: str = typer.Argument(..., help="Note title"),
    content: str = typer.Option("", "--content", "-c", help="Note body content"),
    tags: str = typer.Option("", "--tags", "-t", help="Comma-separated tags"),
    filename: str | None = typer.Option(None, "--file", "-f", help="Custom markdown filename"),
) -> None:
    """Add a Markdown note with frontmatter."""
    services = AscendServices()
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    note = services.add_note(title=title, content=content, tags=tag_list, filename=filename)
    console.print(f"[green]NOTE CREATED[/green] [{note.id[:8]}] {note.title} -> {note.path}")


@note_app.command(name="list")
def note_list() -> None:
    """List notes."""
    services = AscendServices()
    notes = services.list_notes()
    if not notes:
        console.print("[dim]No notes found.[/dim]")
        return

    table = Table(title="ASCEND VAULT NOTES", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Title")
    table.add_column("Path", style="dim")
    table.add_column("Tags", style="cyan")

    for n in notes:
        table.add_row(n.id[:8], n.title, n.path, ", ".join(n.tags))

    console.print(table)


@note_app.command(name="links")
def note_links(note_id: str = typer.Argument(..., help="Note ID or ID prefix")) -> None:
    """View incoming backlinks for a note."""
    services = AscendServices()
    all_notes = services.list_notes()
    target = None
    for n in all_notes:
        if n.id == note_id or n.id.startswith(note_id):
            target = n
            break

    if not target:
        console.print(f"[bold red]ERROR:[/bold red] Note not found matching '{note_id}'")
        raise typer.Exit(code=1)

    links = services.get_note_backlinks(target.id)
    console.print(
        f"[bold green]BACKLINKS FOR '{target.title}':[/bold green] ({len(links)} incoming)"
    )
    for lnk in links:
        src_id = lnk.source_note_id[:8]
        tgt_t = lnk.target_note_title
        console.print(f" • Linked from Note ID: {src_id} (target title: {tgt_t})")


@note_app.command(name="graph")
def note_graph() -> None:
    """Display vault graph nodes and directed links."""
    services = AscendServices()
    graph = services.get_vault_graph()
    n_cnt = len(graph.nodes)
    e_cnt = len(graph.edges)
    console.print(f"[bold green]VAULT LINK GRAPH[/bold green] ({n_cnt} nodes, {e_cnt} edges)")
    for edge in graph.edges:
        console.print(f"  {edge.source[:8]} --[{edge.label}]--> {edge.target}")


@note_app.command(name="edit")
def note_edit(
    note_id: str = typer.Argument(..., help="Note ID or ID prefix to edit in Vim"),
) -> None:
    """Edit note directly in Vim / $EDITOR."""
    services = AscendServices()
    all_notes = services.list_notes()
    target = None
    for n in all_notes:
        if n.id == note_id or n.id.startswith(note_id):
            target = n
            break

    if not target:
        console.print(f"[bold red]ERROR:[/bold red] Note not found matching '{note_id}'")
        raise typer.Exit(code=1)

    console.print(f"[green]OPENING IN VIM / $EDITOR:[/green] {target.title}")
    services.edit_note_in_vim(target.id)


@note_app.command(name="obsidian")
def note_obsidian(
    note_id: str = typer.Argument(..., help="Note ID or ID prefix to open in Obsidian"),
) -> None:
    """Open note directly in Obsidian desktop application."""
    services = AscendServices()
    all_notes = services.list_notes()
    target = None
    for n in all_notes:
        if n.id == note_id or n.id.startswith(note_id):
            target = n
            break

    if not target:
        console.print(f"[bold red]ERROR:[/bold red] Note not found matching '{note_id}'")
        raise typer.Exit(code=1)

    uri = services.open_note_in_obsidian(target.id)
    console.print(f"[green]LAUNCHING OBSIDIAN:[/green] {uri}")


# --- Search Subcommand ---
@app.command()
def search(query: str = typer.Argument(..., help="Search term for notes")) -> None:
    """Search notes by title, tags, or content."""
    services = AscendServices()
    results = services.search_notes(query)
    if not results:
        console.print(f"[dim]No notes matching '{query}' found.[/dim]")
        return

    console.print(
        f"[bold green]SEARCH RESULTS FOR '{query}':[/bold green] ({len(results)} matches)"
    )
    for n in results:
        console.print(f" • [bold]{n.title}[/bold] ({n.path}) - tags: {', '.join(n.tags)}")


# --- Study Subcommands ---
@study_app.command(name="start")
def study_start(
    subject: str = typer.Argument(..., help="Study subject"),
    notes: str | None = typer.Option(None, "--notes", "-n", help="Initial notes"),
) -> None:
    """Start a study session."""
    services = AscendServices()
    session = services.start_study(subject=subject, notes=notes)
    subj = session.subject
    console.print(
        f"[bold green]STUDY SESSION STARTED[/bold green] [{session.id[:8]}] Subject: {subj}"
    )


@study_app.command(name="stop")
def study_stop() -> None:
    """Stop active study session."""
    services = AscendServices()
    session = services.stop_study()
    if not session:
        console.print("[yellow]No active study session.[/yellow]")
        return
    dur = session.duration_minutes
    console.print(
        f"[bold green]STUDY SESSION STOPPED[/bold green] [{session.id[:8]}] Duration: {dur} min"
    )


@study_app.command(name="list")
def study_list() -> None:
    """List study sessions."""
    services = AscendServices()
    sessions = services.list_study_sessions()
    if not sessions:
        console.print("[dim]No study sessions recorded.[/dim]")
        return

    table = Table(title="ASCEND STUDY SESSIONS", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Subject")
    table.add_column("Duration (min)")
    table.add_column("Started At", style="dim")

    for s in sessions:
        dur_str = f"{s.duration_minutes} min" if s.ended_at else "[yellow]ACTIVE[/yellow]"
        table.add_row(s.id[:8], s.subject, dur_str, s.started_at.strftime("%Y-%m-%d %H:%M"))

    console.print(table)


# --- Calendar Subcommands ---
@calendar_app.command(name="add")
def calendar_add(
    summary: str = typer.Argument(..., help="Event summary/title"),
    start: str = typer.Option(..., "--start", "-s", help="Start time (YYYY-MM-DDTHH:MM:SS)"),
    end: str = typer.Option(..., "--end", "-e", help="End time (YYYY-MM-DDTHH:MM:SS)"),
    description: str | None = typer.Option(None, "--desc", "-d", help="Description"),
    location: str | None = typer.Option(None, "--loc", "-l", help="Location"),
    tags: str = typer.Option("", "--tags", "-t", help="Comma-separated tags"),
) -> None:
    """Add a new calendar event."""
    services = AscendServices()
    st = datetime.fromisoformat(start).replace(tzinfo=UTC)
    et = datetime.fromisoformat(end).replace(tzinfo=UTC)
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    evt = services.add_calendar_event(
        summary=summary,
        start_time=st,
        end_time=et,
        description=description,
        location=location,
        tags=tag_list,
    )
    console.print(f"[green]CALENDAR EVENT CREATED[/green] [{evt.id[:8]}] {evt.summary}")


@calendar_app.command(name="list")
def calendar_list() -> None:
    """List calendar events."""
    services = AscendServices()
    events = services.list_calendar_events()
    if not events:
        console.print("[dim]No calendar events recorded.[/dim]")
        return

    table = Table(title="ASCEND CALENDAR EVENTS", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Summary")
    table.add_column("Start Time", style="dim")
    table.add_column("End Time", style="dim")
    table.add_column("Location")

    for e in events:
        table.add_row(
            e.id[:8],
            e.summary,
            e.start_time.strftime("%Y-%m-%d %H:%M"),
            e.end_time.strftime("%Y-%m-%d %H:%M"),
            e.location or "-",
        )

    console.print(table)


# --- Ingest Subcommands ---
@ingest_app.command(name="email")
def ingest_email(
    email_input: str = typer.Argument(..., help="Email text or file path to ingest"),
) -> None:
    """Automatically digest email text into tasks and calendar events."""
    services = AscendServices()
    content = email_input
    if Path(email_input).exists():
        with open(email_input, encoding="utf-8", errors="replace") as f:
            content = f.read()

    tasks, events = services.ingest_email_text(content)
    console.print(
        f"[bold green]EMAIL DIGESTED[/bold green] ({len(tasks)} tasks, {len(events)} events)"
    )


@ingest_app.command(name="add")
def ingest_add(
    source_path: str = typer.Argument(..., help="Document/media path; vault-relative or absolute"),
    kind: str = typer.Option("document", "--kind", "-k", help="document or media"),
    run_now: bool = typer.Option(
        True, "--run/--no-run", help="Run immediately after creating the job"
    ),
) -> None:
    """Create a Docling or FFmpeg ingestion job and optionally execute it."""
    services = AscendServices()
    kind_normalized = kind.strip().lower()
    if kind_normalized not in {"document", "media"}:
        console.print("[bold red]ERROR:[/bold red] --kind must be 'document' or 'media'")
        raise typer.Exit(code=2)
    job_type = "docling_document" if kind_normalized == "document" else "ffmpeg_media"
    job = services.create_ingestion_job(source_path=source_path, job_type=job_type)
    if run_now:
        job = services.run_ingestion_job(job.id) or job
    console.print(
        f"[bold green]INGESTION JOB[/bold green] [{job.id[:8]}] "
        f"{job.status.value.upper()} :: {job.source_path}"
    )
    if job.error_message:
        console.print(f"[bold red]{job.error_message}[/bold red]")
        raise typer.Exit(code=1)


@ingest_app.command(name="list")
def ingest_list() -> None:
    """List durable document/media ingestion jobs."""
    services = AscendServices()
    jobs = services.list_ingestion_jobs()
    table = Table(title="ASCEND INGESTION JOBS", border_style="green", header_style="bold green")
    table.add_column("ID", width=10)
    table.add_column("Type")
    table.add_column("Status")
    table.add_column("Progress", width=10)
    table.add_column("Source")
    table.add_column("Error")
    for job in jobs:
        table.add_row(
            job.id[:8],
            job.job_type,
            job.status.value,
            f"{job.progress_percent}%",
            job.source_path,
            job.error_message or "-",
        )
    console.print(table)


@ingest_app.command(name="run")
def ingest_run(job_id: str = typer.Argument(..., help="Job ID or ID prefix")) -> None:
    """Run a previously-created ingestion job."""
    services = AscendServices()
    jobs = services.list_ingestion_jobs()
    target = next((j for j in jobs if j.id == job_id or j.id.startswith(job_id)), None)
    if target is None:
        console.print(f"[bold red]ERROR:[/bold red] ingestion job '{job_id}' not found")
        raise typer.Exit(code=1)
    result = services.run_ingestion_job(target.id)
    if result is None:
        raise typer.Exit(code=1)
    console.print(f"[bold green]{result.status.value.upper()}[/bold green] :: {result.source_path}")
    if result.error_message:
        console.print(f"[bold red]{result.error_message}[/bold red]")
        raise typer.Exit(code=1)


@ingest_app.command(name="resume")
def ingest_resume() -> None:
    """Resume queued/processing ingestion jobs after restart."""
    services = AscendServices()
    results = services.resume_pending_jobs()
    console.print(f"[bold green]RESUMED[/bold green] {len(results)} ingestion job(s)")


# --- Sync Subcommands ---
@sync_app.command(name="client-id")
def sync_client_id(
    client_id: str = typer.Argument(..., help="Google OAuth Client ID from Google Cloud Console"),
    client_secret: str = typer.Option(
        "", "--secret", "-s", help="Optional Google OAuth Client Secret"
    ),
) -> None:
    """Save your Google OAuth Client ID and Secret."""
    services = AscendServices()
    services.configure_google_client_credentials(client_id, client_secret)
    console.print(f"[bold green]GOOGLE CLIENT ID CONFIGURED[/bold green] :: {client_id}")


@sync_app.command(name="drive-folder")
def sync_drive_folder(
    folder: str = typer.Argument(
        ..., help="Dedicated Google Drive folder name to act as repository"
    ),
) -> None:
    """Set or create dedicated Google Drive repository folder."""
    services = AscendServices()
    res = services.set_google_drive_folder(folder)
    console.print(f"[bold green]GOOGLE DRIVE REPOSITORY FOLDER CONFIGURED[/bold green] :: {res}")


@sync_app.command(name="auth")
def sync_auth(
    guided: bool = typer.Option(
        False, "--guided", "-g", help="Open default web browser for guided Google OAuth"
    ),
    access_token: str | None = typer.Option(
        None, "--access-token", "-a", help="OAuth access token"
    ),
    refresh_token: str | None = typer.Option(
        None, "--refresh-token", "-r", help="OAuth refresh token"
    ),
) -> None:
    """Configure Google OAuth credentials."""
    services = AscendServices()
    if guided or (not access_token and not refresh_token):
        url = services.start_guided_google_oauth()
        console.print("[bold green]GUIDED GOOGLE OAUTH INITIATED[/bold green]")
        console.print(f"  Browser URL: {url}")
        console.print(
            "  Waiting for OAuth callback at http://127.0.0.1:8742/api/v1/sync/google/callback ..."
        )
    elif access_token and refresh_token:
        services.authenticate_google(access_token, refresh_token)
        console.print("[bold green]GOOGLE OAUTH AUTHENTICATED[/bold green]")


@sync_app.command(name="catalog")
def sync_catalog() -> None:
    """List remote Google Drive catalog metadata (on-demand download)."""
    services = AscendServices()
    catalog = services.list_remote_google_drive_catalog()

    table = Table(
        title="REMOTE GOOGLE DRIVE CATALOG", border_style="green", header_style="bold green"
    )
    table.add_column("File ID", style="dim", width=16)
    table.add_column("Filename")
    table.add_column("Size", width=10)
    table.add_column("Status", width=16)

    for item in catalog:
        st_str = (
            "[green]DOWNLOADED[/green]"
            if item.get("is_downloaded")
            else "[yellow]REMOTE (NOT DOWNLOADED)[/yellow]"
        )
        table.add_row(item["id"], item["name"], f"{item['size_bytes']} B", st_str)

    console.print(table)


@sync_app.command(name="fetch")
def sync_fetch(file_id: str = typer.Argument(..., help="Remote file ID to download")) -> None:
    """Download/fetch a specific remote Google Drive file on-demand."""
    services = AscendServices()
    res = services.fetch_remote_google_drive_file(file_id)
    console.print(
        f"[bold green]FILE FETCHED ON-DEMAND[/bold green] [{res['id']}] status: {res['status']}"
    )


@sync_app.command(name="tasks")
def sync_tasks() -> None:
    """Trigger Google Tasks sync."""
    services = AscendServices()
    synced = services.sync_google_tasks()
    console.print(
        f"[bold green]GOOGLE TASKS SYNCED[/bold green] ({len(synced)} tasks synchronized)"
    )


@sync_app.command(name="status")
def sync_status() -> None:
    """Display adapter sync status and active conflicts."""
    services = AscendServices()
    health = services.get_health()
    conflicts = services.get_sync_conflicts()

    console.print("[bold green]ASCEND SYNC STATUS & ADAPTERS[/bold green]")
    for name, info in health.adapters.items():
        st = str(info.get("status", "unknown")).upper()
        dt = str(info.get("details", ""))
        console.print(f" • [bold]{name.upper()}[/bold] : [{st}] {dt}")

    if conflicts:
        console.print(f"\n[bold yellow]ACTIVE CONFLICTS ({len(conflicts)}):[/bold yellow]")
        for c in conflicts:
            console.print(f" • [{c.id[:8]}] {c.local_path} <-> conflict file: {c.conflict_path}")
    else:
        console.print("\n[dim]No active file conflicts.[/dim]")


@sync_app.command(name="reconcile")
def sync_reconcile(
    dry_run: bool = typer.Option(
        True, "--dry-run/--execute", help="Simulate reconciliation plan without writing"
    ),
) -> None:
    """Plan or execute sync reconciliation."""
    services = AscendServices()
    plan = services.reconcile_sync(dry_run=dry_run)

    mode_str = (
        "[yellow]DRY-RUN PLAN[/yellow]" if plan.dry_run else "[bold green]EXECUTED[/bold green]"
    )
    console.print(
        f"[bold green]RECONCILIATION PLAN ({plan.adapter_name.upper()})[/bold green] :: {mode_str}"
    )

    table = Table(title="PLANNED ACTIONS", border_style="green", header_style="bold green")
    table.add_column("Action", width=12)
    table.add_column("Entity Path")
    table.add_column("Details")

    for act in plan.actions:
        table.add_row(act.action_type, act.entity_path, act.details)

    console.print(table)


snippet_app = typer.Typer(help="Manage command snippets (pet)")
session_app = typer.Typer(help="Manage terminal multiplexer sessions (tmux)")
system_app = typer.Typer(help="Manage system status & resource monitor (bpytop)")
space_app = typer.Typer(help="Deep Space Network spacecraft telemetry (ls-horizons)")
net_app = typer.Typer(help="Local network device scanner (netscanner)")
amux_app = typer.Typer(help="Parallel llama.cpp coding agent pool (amux)")
grpc_app = typer.Typer(help="gRPC client and inspection seam (chiko)")
rss_app = typer.Typer(help="Terminal RSS feed subscriber and reader (newsboat)")
media_app = typer.Typer(help="Deezer audio player and study session media (dzr)")

app.add_typer(snippet_app, name="snippet")
app.add_typer(session_app, name="session")
app.add_typer(system_app, name="system")
app.add_typer(space_app, name="space")
app.add_typer(net_app, name="net")
app.add_typer(amux_app, name="amux")
app.add_typer(grpc_app, name="grpc")
app.add_typer(rss_app, name="rss")
app.add_typer(media_app, name="media")


# --- Space Subcommands (ls-horizons) ---
@space_app.command(name="telemetry")
def space_telemetry() -> None:
    """Display real-time NASA Deep Space Network spacecraft signals."""
    services = AscendServices()
    signals = services.get_deep_space_telemetry()
    console.print("[bold green]NASA DEEP SPACE NETWORK REAL-TIME TELEMETRY[/bold green]")
    for sig in signals:
        console.print(
            f" • [bold green]{sig.spacecraft}[/bold green] | {sig.dish} | {sig.range_km:,.0f} km"
        )


# --- Net Subcommands (netscanner) ---
@net_app.command(name="scan")
def net_scan() -> None:
    """Scan local subnet for active devices and open ports."""
    services = AscendServices()
    devices = services.scan_network()
    console.print(f"[bold green]LOCAL NETWORK SCANNER ({len(devices)} active nodes)[/bold green]")
    for dev in devices:
        ports = ", ".join(str(p) for p in dev.active_ports)
        console.print(
            f" • [cyan]{dev.ip:<15}[/cyan] ({dev.mac}) | [bold]{dev.hostname}[/bold] [{ports}]"
        )


# --- Weather & public data (Open-Meteo, Nager.Date, Frankfurter, RSS) ---
@app.command(name="weather")
def weather() -> None:
    """Weather at your last reported location (Open-Meteo)."""
    data = AscendServices().open_data.weather()
    if data.get("status") != "ok":
        console.print(f"[yellow]Weather unavailable:[/yellow] {data.get('error')}")
        raise typer.Exit(1)
    now, today = data["now"], data["today"]
    console.print(f"[bold green]WEATHER :: {data['place'].upper()}[/bold green]")
    console.print(
        f"  Now   : {now['temp_c']:.0f}°C (feels {now['feels_c']:.0f}°C), {now['condition']}, "
        f"humidity {now['humidity']}%, wind {now['wind_kmh']:.0f} km/h"
    )
    console.print(
        f"  Today : {today['min_c']:.0f}–{today['max_c']:.0f}°C, {today['condition']}, "
        f"rain {today['rain_pct']}%, UV {today['uv_max']:.0f}, "
        f"sun {today['sunrise']}–{today['sunset']}"
    )
    console.print(
        "  Next  : "
        + "  ".join(f"{h['time']} {h['temp_c']:.0f}° {h['rain_pct']}%" for h in data["hours"][:8])
    )


@app.command(name="brief")
def brief() -> None:
    """Weather, air quality, today's holiday and exchange rates in one view."""
    from ascend.infrastructure.open_data import format_brief

    console.print(format_brief(AscendServices().open_data.brief()))


@app.command(name="location")
def location(
    action: str = typer.Argument("show", help="show, or 'here' to set it from this machine's IP"),
) -> None:
    """Show or set the location used for weather and holidays."""
    open_data = AscendServices().open_data
    loc = open_data.locate_by_ip() if action == "here" else open_data.location()
    if not loc:
        console.print("No location yet. Open the phone app, or run 'ascend location here'.")
        raise typer.Exit(1)
    console.print(
        f"{loc['name']}, {loc['region']} {loc['country_code']} "
        f"({loc['lat']}, {loc['lon']}) via {loc['source']} at {loc['updated_at']}"
    )


@app.command(name="news")
def news() -> None:
    """Latest headlines from the feeds in ~/.config/ascend/feeds.txt."""
    for feed in AscendServices().open_data.headlines().get("feeds", []):
        console.print(f"\n[bold green]{feed['title']}[/bold green]")
        if feed["status"] != "ok":
            console.print(f"  [yellow]{feed.get('error')}[/yellow]")
        for item in feed["items"]:
            console.print(f"  • {item['title']}")


# --- Amux Subcommands (amux) ---
@amux_app.command(name="list")
def amux_list() -> None:
    """List active parallel coding agents."""
    services = AscendServices()
    agents = services.list_parallel_agents()
    console.print(f"[bold green]AMUX PARALLEL CODING AGENTS ({len(agents)} active)[/bold green]")
    for ag in agents:
        console.print(
            f" • [bold green]{ag.name}[/bold green] [{ag.status.upper()}] -> {ag.current_task}"
        )


@amux_app.command(name="spawn")
def amux_spawn(prompt: str = typer.Argument(..., help="Coding prompt/task")) -> None:
    """Spawn a parallel local LLM coding agent."""
    services = AscendServices()
    ag = services.spawn_parallel_agent(prompt)
    console.print(f"[bold green]SPAWNED AMUX AGENT:[/bold green] {ag.name} -> '{ag.current_task}'")


# --- gRPC Subcommand (chiko) ---
@grpc_app.command(name="inspect")
def grpc_inspect(endpoint: str = typer.Argument("127.0.0.1:50051", help="gRPC endpoint")) -> None:
    """Inspect gRPC service reflection and contract methods."""
    services = AscendServices()
    info = services.inspect_grpc_endpoint(endpoint)
    console.print(f"[bold green]CHIKO gRPC INSPECTION[/bold green] :: {endpoint}")
    console.print(f"  Status   : [green]{info['status']}[/green]")
    console.print(f"  Protocol : [green]{info['protocol']}[/green]")
    console.print(f"  Services : {', '.join(info['services'])}")


# --- RSS Subcommands (newsboat) ---
@rss_app.command(name="feeds")
def rss_feeds() -> None:
    """List RSS feed subscriptions."""
    services = AscendServices()
    feeds = services.list_rss_feeds()
    console.print(f"[bold green]NEWSBOAT RSS FEEDS ({len(feeds)})[/bold green]")
    for f in feeds:
        console.print(f" • [bold green]{f.title}[/bold green] ({f.unread_count} unread) -> {f.url}")


@rss_app.command(name="read")
def rss_read(feed: str = typer.Option("Ascend Microlith Release Notes", "--feed", "-f")) -> None:
    """Read articles from RSS feed."""
    services = AscendServices()
    items = services.get_rss_feed_items(feed)
    console.print(f"[bold green]NEWSBOAT ARTICLES :: {feed}[/bold green]")
    for it in items:
        console.print(f" • [bold]{it.title}[/bold] ({it.published})")
        console.print(f"   [dim]{it.summary}[/dim]\n")


# --- Media Subcommands (dzr) ---
@media_app.command(name="status")
def media_status() -> None:
    """View active audio player status."""
    services = AscendServices()
    st = services.get_media_status()
    console.print(f"[bold green]DZR AUDIO PLAYER STATUS[/bold green] [{st.status.upper()}]")
    console.print(f"  Track : [bold green]{st.track_title}[/bold green]")
    console.print(f"  Artist: {st.artist}")
    console.print(f"  Album : {st.album}")


timer_app = typer.Typer(help="ASCII study timer with notifications (arttime)")
watson_app = typer.Typer(help="Client time tracking & work log reports (Watson)")
papis_app = typer.Typer(help="Academic document & bibliography manager (papis)")
bird_app = typer.Typer(help="Audio bird species identification (birda)")
visidata_app = typer.Typer(help="Tabular dataset discovery tool (visidata)")

app.add_typer(timer_app, name="timer")
app.add_typer(watson_app, name="watson")
app.add_typer(papis_app, name="papis")
app.add_typer(bird_app, name="bird")
app.add_typer(visidata_app, name="visidata")


# --- Timer Subcommand (arttime) ---
@timer_app.command(name="start")
def timer_start(mins: int = typer.Argument(25, help="Timer duration in minutes")) -> None:
    """Start ASCII study timer with notifications (arttime)."""
    services = AscendServices()
    msg = services.start_art_timer(mins)
    console.print(f"[bold green]{msg}[/bold green]")


# --- Watson Subcommands (Watson) ---
@watson_app.command(name="log")
def watson_log(
    project: str = typer.Argument(..., help="Project name"),
    mins: int = typer.Argument(..., help="Duration in minutes"),
    tags: str = typer.Option("", "--tags", "-t", help="Comma-separated tags"),
) -> None:
    """Log work time for a client project (Watson)."""
    services = AscendServices()
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    entry = services.log_watson_time(project, mins, tag_list)
    console.print(
        f"[bold green]WATSON LOGGED:[/bold green] {entry.project} ({entry.duration_minutes}m)"
    )


@watson_app.command(name="report")
def watson_report() -> None:
    """Generate Watson work log report."""
    services = AscendServices()
    entries = services.list_watson_entries()
    console.print(f"[bold green]WATSON REPORT ({len(entries)})[/bold green]")
    for e in entries:
        console.print(f" • [bold green]{e.project:<20}[/bold green] | {e.duration_minutes}m")


@app.command(name="calc")
def calculate(expr: str = typer.Argument(..., help="Math or unit expression to calculate")) -> None:
    """Calculate math or unit conversion (Qalculate)."""
    services = AscendServices()
    res = services.calculate_math(expr)
    u_str = f" {res.unit}" if res.unit else ""
    console.print(f"[bold green]CALC:[/bold green] {res.expression} = {res.result}{u_str}")


# --- Papis Subcommands (papis) ---
@papis_app.command(name="list")
def papis_list() -> None:
    """List bibliography documents and academic papers (papis)."""
    services = AscendServices()
    papers = services.list_papis_bibliography()
    console.print(f"[bold green]PAPIS ({len(papers)})[/bold green]")
    for p in papers:
        console.print(f" • [bold]{p.title}[/bold] ({p.author}, {p.year}) | DOI: {p.doi}")


# --- NASA APOD Command (nasa-cli) ---
@app.command(name="apod")
def nasa_apod() -> None:
    """View NASA Astronomy Picture of the Day (nasa-cli)."""
    services = AscendServices()
    apod = services.get_nasa_apod()
    console.print(f"[bold green]APOD :: {apod.title.upper()}[/bold green] ({apod.date})")
    console.print(f"  URL: {apod.url}")
    console.print(f"  Exp: {apod.explanation}")


# --- Periodic Table Command (periodic-table-cli) ---
@app.command(name="element")
def periodic_element(query: str = typer.Argument("Fe", help="Element symbol or number")) -> None:
    """Lookup chemical element in Periodic Table (periodic-table-cli)."""
    services = AscendServices()
    el = services.get_periodic_element(query)
    console.print(f"[bold green]ELEMENT :: #{el.number} {el.name} ({el.symbol})[/bold green]")
    console.print(f"  Category: {el.category}")
    console.print(f"  Mass    : {el.mass} u")


# --- Astroterm Command (astroterm) ---
@app.command(name="astro")
def astro_sky() -> None:
    """View ASCII celestial planetarium (astroterm)."""
    services = AscendServices()
    sky = services.get_astro_sky()
    console.print(f"[bold green]ASTRO :: {sky.name.upper()}[/bold green]")
    console.print(f"  Phase : {sky.phase_moon}")
    console.print(f"  Star  : {sky.brightest_star}")
    console.print(f"  Count : {sky.visible_stars}")


# --- Birda Subcommand (birda) ---
@bird_app.command(name="identify")
def bird_identify(audio: str = typer.Argument(..., help="Path to audio recording file")) -> None:
    """Identify bird species from audio file (birda)."""
    services = AscendServices()
    id_result = services.identify_bird_audio(audio)
    console.print("[bold green]BIRDA ID[/bold green]")
    console.print(f"  File: {id_result.audio_file}")
    console.print(
        f"  Spec: [bold green]{id_result.species_name}[/bold green] ({id_result.confidence_pct}%)"
    )


# --- Visidata Subcommand (visidata) ---
color_app = typer.Typer(help="Color manipulation & analysis (pastel)")
chart_app = typer.Typer(help="Low-resolution terminal graphs (lowcharts)")
setup_app = typer.Typer(help="Guided setup wizard for operational environment")

app.add_typer(color_app, name="color")
app.add_typer(chart_app, name="chart")
app.add_typer(setup_app, name="setup")


# --- Mandelbrot Command (cli-mandelbrot) ---
@app.command(name="mandelbrot")
def mandelbrot(
    w: int = typer.Argument(40, help="Width"), h: int = typer.Argument(15, help="Height")
) -> None:
    """Traverse and render Mandelbrot fractal (cli-mandelbrot)."""
    services = AscendServices()
    art = services.render_mandelbrot(w, h)
    console.print("[bold green]ASCEND MANDELBROT FRACTAL VISUALIZER[/bold green]")
    console.print(art)


# --- Sparkline Command (sparkly-cli) ---
@app.command(name="sparkline")
def sparkline(numbers: list[float] = typer.Argument(..., help="List of numbers")) -> None:
    """Generate Unicode sparkline graph (sparkly-cli)."""
    services = AscendServices()
    spark = services.generate_sparkline(numbers)
    console.print(f"[bold green]SPARKLINE:[/bold green] {spark}")


# --- Color Subcommands (pastel) ---
@color_app.command(name="hex")
def color_hex(hex_code: str = typer.Argument("#5dff86", help="Hex color code")) -> None:
    """Analyze and convert hex color (pastel)."""
    services = AscendServices()
    an = services.analyze_color_hex(hex_code)
    console.print(f"[bold green]COLOR ANALYSIS :: {an.name.upper()}[/bold green]")
    console.print(f"  HEX: {an.hex_code}")
    console.print(f"  RGB: r={an.rgb[0]}, g={an.rgb[1]}, b={an.rgb[2]}")
    console.print(f"  HSL: h={an.hsl[0]}, s={an.hsl[1]}%, l={an.hsl[2]}%")


# --- Chart Subcommands (lowcharts) ---
@chart_app.command(name="bar")
def chart_bar(values: list[float] = typer.Argument(..., help="List of values")) -> None:
    """Draw low-resolution ASCII bar chart (lowcharts)."""
    services = AscendServices()
    chart_str = services.render_lowchart(values)
    console.print("[bold green]LOWCHARTS TERMINAL BAR CHART[/bold green]")
    console.print(chart_str)


# --- Setup Subcommands ---
@setup_app.command(name="guided")
def setup_guided() -> None:
    """Guided 1-click wizard for Google OAuth, Drive Folder, and Obsidian Setup."""
    services = AscendServices()
    st = services.get_guided_setup_status()
    oauth_str = "AUTHENTICATED" if st.google_oauth else "UNCONFIGURED"
    ai_str = "ONLINE" if st.llama_cpp_online else "OFFLINE"
    console.print("[bold green]ASCEND GUIDED SETUP WIZARD[/bold green]")
    console.print(f" • Google OAuth State: [bold green]{oauth_str}[/bold green]")
    console.print(f" • Drive Vault Folder: [bold green]{st.drive_folder}[/bold green]")
    console.print(f" • Obsidian Vault    : [bold green]{st.obsidian_vault}[/bold green]")
    console.print(f" • Llama.cpp AI      : [dim]{ai_str}[/dim]")


@visidata_app.command(name="inspect")
def visidata_inspect(
    path: str = typer.Argument("dataset.csv", help="Path to CSV or dataset file"),
) -> None:
    """Inspect spreadsheet dataset (visidata)."""
    services = AscendServices()
    info = services.inspect_visidata_sheet(path)
    console.print(f"[bold green]VISIDATA INSPECTOR :: {info.source_name}[/bold green]")
    console.print(f"  Rows   : {info.row_count}")
    console.print(f"  Columns: {', '.join(info.column_names)}")


# --- Quick Capture Command ---
@app.command(name="capture")
def quick_capture(
    text: str = typer.Argument(..., help="Captured body text or thought"),
    title: str = typer.Option("", "--title", "-t", help="Optional title"),
    tags: str = typer.Option("", "--tags", "-g", help="Comma-separated tags"),
    target: str = typer.Option("task", "--target", "-c", help="Target type: task or note"),
) -> None:
    """Quick capture raw text thought into a task or note."""
    services = AscendServices()
    entry_title = title if title else (text.split("\n")[0][:40] or "Quick Capture")
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []

    if target.lower() == "note":
        n = services.add_note(title=entry_title, content=text, tags=tag_list)
        console.print(f"[bold green]QUICK CAPTURED NOTE:[/bold green] {n.title} ({n.path})")
    else:
        t = services.add_task(title=entry_title, priority="med", tags=tag_list)
        console.print(f"[bold green]QUICK CAPTURED TASK:[/bold green] {t.title} [ID: {t.id[:8]}]")


# --- Guided Tips Subcommand ---
@app.command(name="tips")
def tips() -> None:
    """View clear guided tips, shortcuts, and operational setup how-tos."""
    console.print("[bold green]ASCEND OPERATIONAL GUIDED TIPS & HOW-TOS[/bold green]\n")

    table = Table(
        title="CORE FEATURE & SETUP WALKTHROUGH", border_style="green", header_style="bold green"
    )
    table.add_column("Feature Area", style="bold green", width=20)
    table.add_column("Guided Command / Shortcut", style="cyan")
    table.add_column("Operational Description", style="dim")

    table.add_row(
        "Guided Google OAuth",
        "ascend sync auth --guided",
        "Opens browser consent screen, saves tokens automatically",
    )
    table.add_row(
        "Google Drive Repository",
        "ascend sync drive-folder <name>",
        "Selects custom Drive folder as cloud file vault",
    )
    table.add_row(
        "Kanbn Board Sync",
        "ascend task gantt / [SYNC KANBN]",
        "Syncs plain Markdown tasks with SQLite index",
    )
    table.add_row(
        "Vim Note Editor",
        "Press 'e' in TUI / ascend note edit",
        "Opens Markdown note in Vim / $EDITOR",
    )
    table.add_row(
        "Obsidian Vault",
        "Press 'o' in TUI / ascend note obsidian",
        "Opens note directly in Obsidian desktop app",
    )
    table.add_row(
        "Mermaid Gantt Chart",
        "ascend task gantt",
        "Compiles schedule into .ascend/vault/gantt_schedule.md",
    )
    table.add_row(
        "Client Work Tracking",
        "ascend watson log <project> <mins>",
        "Logs billable hours and generates client reports",
    )
    table.add_row(
        "System Resource Monitor",
        "ascend system resources / key 5",
        "Real-time CPU, RAM, Disk, and Process stats (bpytop)",
    )
    table.add_row(
        "Terminal Sessions",
        "ascend session list / attach <name>",
        "Persistent terminal multiplexer sessions (tmux)",
    )
    table.add_row(
        "Command Guidance",
        "ascend tldr <command>",
        "Simplified usage examples for shell tools (tldr)",
    )
    table.add_row(
        "Command Snippets",
        "ascend snippet add <title> <cmd>",
        "Save and reuse shell command snippets (pet)",
    )
    table.add_row(
        "Environment Setup",
        "ascend setup guided",
        "Checks Google OAuth, Drive Vault, and Local AI status",
    )

    console.print(table)


# --- TLDR Subcommand ---
@app.command()
def tldr(
    command: str = typer.Argument(..., help="Command to look up simplified examples for"),
) -> None:
    """View simplified command guidance & operational examples (tldr)."""
    services = AscendServices()
    page = services.get_tldr(command)
    console.print(f"[bold green]ASCEND TLDR :: {page.command.upper()}[/bold green]")
    console.print(f"  {page.summary}\n")
    for ex in page.examples:
        console.print(f" • [cyan]{ex['description']}[/cyan]:")
        console.print(f"   [bold green]{ex['cmd']}[/bold green]\n")


# --- Snippet Subcommands (pet) ---
@snippet_app.command(name="add")
def snippet_add(
    title: str = typer.Argument(..., help="Snippet title"),
    command: str = typer.Argument(..., help="Command string"),
    desc: str = typer.Option("", "--desc", "-d", help="Description"),
    tags: str = typer.Option("", "--tags", "-t", help="Comma-separated tags"),
) -> None:
    """Save a command snippet."""
    services = AscendServices()
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
    snip = services.add_snippet(title=title, command=command, description=desc, tags=tag_list)
    console.print(
        f"[bold green]SNIPPET SAVED[/bold green] [{snip.id[:8]}] {snip.title} -> '{snip.command}'"
    )


@snippet_app.command(name="list")
def snippet_list() -> None:
    """List saved command snippets."""
    services = AscendServices()
    snippets = services.list_snippets()
    if not snippets:
        console.print("[dim]No snippets saved.[/dim]")
        return

    table = Table(title="ASCEND COMMAND SNIPPETS", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Title")
    table.add_column("Command", style="bold green")
    table.add_column("Tags", style="cyan")

    for s in snippets:
        table.add_row(s.id[:8], s.title, s.command, ", ".join(s.tags))

    console.print(table)


# --- Session Subcommands (tmux) ---
@session_app.command(name="list")
def session_list() -> None:
    """List active terminal sessions."""
    services = AscendServices()
    sessions = services.list_terminal_sessions()
    console.print(f"[bold green]TERMINAL SESSIONS ({len(sessions)} active)[/bold green]")
    for s in sessions:
        st = "[bold green]ACTIVE[/bold green]" if s.active else "[dim]idle[/dim]"
        console.print(f" • {s.name:<16} [{st}]")


@session_app.command(name="attach")
def session_attach(name: str = typer.Argument(..., help="Session name to attach")) -> None:
    """Attach/switch terminal session."""
    services = AscendServices()
    services.attach_terminal_session(name)
    console.print(f"[bold green]ATTACHED TO TERMINAL SESSION:[/bold green] {name}")


# --- System Subcommands (bpytop) ---
@system_app.command(name="resources")
def system_resources() -> None:
    """Display real-time CPU, Memory, Disk, and Process stats."""
    services = AscendServices()
    res = services.get_system_resources()
    console.print("[bold green]ASCEND REAL-TIME RESOURCE MONITOR (BPYTOP)[/bold green]")
    console.print(f"  CPU Load : [green]{res.cpu_percent}%[/green]")
    console.print(f"  RAM Usage: [green]{res.memory_used_mb} / {res.memory_total_mb} MB[/green]")
    console.print(f"  Disk     : [green]{res.disk_used_gb} / {res.disk_total_gb} GB[/green]")
    console.print(f"  Processes: [green]{res.process_count} active[/green]")


contact_app = typer.Typer(help="Manage contacts for task delegation and notifications")
outbox_app = typer.Typer(help="Manage notification outbox (email/sms dispatch)")
gmail_app = typer.Typer(help="Gmail integration for sending emails")
app.add_typer(contact_app, name="contact")
app.add_typer(outbox_app, name="outbox")
app.add_typer(gmail_app, name="gmail")


# --- Calendar Sync Subcommands ---
@calendar_app.command(name="sync")
def calendar_sync(
    calendar_id: str = typer.Option("primary", "--calendar", "-c", help="Remote calendar ID"),
    full: bool = typer.Option(False, "--full", help="Force full sync instead of incremental"),
) -> None:
    """Sync events from Google Calendar into Ascend."""
    services = AscendServices()
    try:
        result = services.sync_google_calendar(calendar_id=calendar_id, full_sync=full)
    except RuntimeError as exc:
        console.print(f"[bold red]ERROR:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    console.print("[bold green]GOOGLE CALENDAR SYNC COMPLETE[/bold green]")
    console.print(f"  Account : {result['account']}")
    console.print(f"  Calendar: {result['calendar_id']}")
    console.print(f"  Created : {result['created']}")
    console.print(f"  Updated : {result['updated']}")
    console.print(f"  Deleted : {result['deleted']}")


@calendar_app.command(name="push")
def calendar_push(
    event_id: str = typer.Argument(..., help="Local event ID or ID prefix to push"),
    calendar_id: str = typer.Option("primary", "--calendar", "-c", help="Target remote calendar"),
) -> None:
    """Push a local calendar event to Google Calendar."""
    services = AscendServices()
    events = services.list_calendar_events()
    target = next((e for e in events if e.id == event_id or e.id.startswith(event_id)), None)
    if not target:
        console.print(f"[bold red]ERROR:[/bold red] Event not found matching '{event_id}'")
        raise typer.Exit(code=1)
    try:
        result = services.push_calendar_event_to_google(target.id, calendar_id)
    except RuntimeError as exc:
        console.print(f"[bold red]ERROR:[/bold red] {exc}")
        raise typer.Exit(code=1) from None
    local_id = result["local_event_id"][:8]
    remote_id = result["remote_event_id"]
    console.print(f"[green]EVENT PUSHED[/green] local={local_id} remote={remote_id}")


@calendar_app.command(name="accounts")
def calendar_accounts() -> None:
    """List connected calendar accounts."""
    services = AscendServices()
    accounts = services.list_calendar_accounts()
    if not accounts:
        console.print(
            "[dim]No calendar accounts configured. Use `ascend calendar sync` to auto-detect.[/dim]"
        )
        return
    table = Table(title="ASCEND CALENDAR ACCOUNTS", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Provider", width=12)
    table.add_column("Email")
    table.add_column("Name")
    table.add_column("Active", width=8)
    for a in accounts:
        active = "[green]YES[/green]" if a.is_active else "[dim]NO[/dim]"
        badge = {"google": "[GOOG]", "microsoft": "[WORK]", "local": "[LOCAL]"}.get(
            a.provider.value, "[?]"
        )
        table.add_row(a.id[:8], badge, a.email, a.display_name, active)
    console.print(table)


# --- Contact Subcommands ---
@contact_app.command(name="add")
def contact_add(
    key: str = typer.Argument(..., help="Contact key (e.g., 'secretary')"),
    name: str = typer.Option(..., "--name", "-n", help="Contact name"),
    email: str = typer.Option("", "--email", "-e", help="Email address"),
    phone: str = typer.Option("", "--phone", "-p", help="Phone number"),
) -> None:
    """Add or update a contact profile."""
    services = AscendServices()
    contact = services.save_contact(key, name, email, phone)
    console.print(f"[green]CONTACT SAVED[/green] [{contact.key}] {contact.name}")
    if contact.email:
        console.print(f"  Email: {contact.email}")
    if contact.phone:
        console.print(f"  Phone: {contact.phone}")


@contact_app.command(name="list")
def contact_list() -> None:
    """List configured contacts."""
    services = AscendServices()
    contacts = services.list_contacts()
    if not contacts:
        console.print("[dim]No contacts configured. Use `ascend contact add` to create one.[/dim]")
        return
    table = Table(title="ASCEND CONTACTS", border_style="green", header_style="bold green")
    table.add_column("Key", style="bold green", width=16)
    table.add_column("Name")
    table.add_column("Email", style="cyan")
    table.add_column("Phone", style="dim")
    for c in contacts:
        table.add_row(c.key, c.name, c.email or "-", c.phone or "-")
    console.print(table)


# --- Outbox Subcommands ---
@outbox_app.command(name="list")
def outbox_list() -> None:
    """List outbox messages (pending, sent, failed)."""
    services = AscendServices()
    messages = services.list_outbox()
    if not messages:
        console.print("[dim]No outbox messages.[/dim]")
        return
    table = Table(title="ASCEND OUTBOX", border_style="green", header_style="bold green")
    table.add_column("ID", style="dim", width=10)
    table.add_column("Channel", width=8)
    table.add_column("Recipient")
    table.add_column("Status", width=10)
    table.add_column("Attempts", width=8)
    table.add_column("Error", style="dim")
    for m in messages:
        status_fmt = {
            "sent": "[green]SENT[/green]",
            "pending": "[yellow]PENDING[/yellow]",
            "retry": "[yellow]RETRY[/yellow]",
            "failed": "[red]FAILED[/red]",
        }.get(m.status.value, m.status.value)
        table.add_row(
            m.id[:8],
            m.channel.upper(),
            m.recipient,
            status_fmt,
            str(m.attempt_count),
            (m.last_error or "-")[:40],
        )
    console.print(table)


@outbox_app.command(name="dispatch")
def outbox_dispatch() -> None:
    """Process and send pending outbox messages."""
    services = AscendServices()
    results = services.dispatch_outbox()
    sent = sum(1 for r in results if r.status.value == "sent")
    failed = sum(1 for r in results if r.status.value == "failed")
    retry = sum(1 for r in results if r.status.value == "retry")
    console.print(f"[bold green]OUTBOX DISPATCHED[/bold green] {len(results)} processed")
    console.print(f"  Sent: {sent}  Retry: {retry}  Failed: {failed}")


# --- Gmail Subcommands ---
@gmail_app.command(name="send")
def gmail_send(
    to: str = typer.Argument(..., help="Recipient email address"),
    subject: str = typer.Option(..., "--subject", "-s", help="Email subject"),
    body: str = typer.Option(..., "--body", "-b", help="Email body text"),
) -> None:
    """Send an email via Gmail API."""
    services = AscendServices()
    try:
        result = services.send_test_email(to, subject, body)
    except RuntimeError as exc:
        console.print(f"[bold red]ERROR:[/bold red] {exc}")
        raise typer.Exit(code=1) from None
    msg_id = result.get("message_id", "unknown")
    console.print(f"[green]EMAIL SENT[/green] message_id={msg_id}")


@app.command()
def api() -> None:
    """Run the local API."""
    settings = Settings()
    settings.ensure_directories()
    uvicorn.run("ascend.api:app", host=settings.api_host, port=settings.api_port, reload=False)


@app.command()
def tui() -> None:
    """Run the Textual terminal interface."""
    from ascend.tui.app import AscendApp

    Settings().ensure_directories()
    AscendApp().run()


if __name__ == "__main__":
    app()


@aws_app.command(name="snapshot")
def aws_snapshot(
    no_costs: bool = typer.Option(
        False, "--no-costs", help="Skip Cost Explorer (each snapshot with costs bills $0.01)"
    ),
) -> None:
    """Scan every AWS region, link resources, fetch costs, and save the daily snapshot."""
    services = AscendServices()
    snapshot = services.take_aws_snapshot(with_costs=not no_costs)
    costs = snapshot.get("costs") or {}
    console.print(
        f"[bold green]AWS SNAPSHOT SAVED[/bold green] :: {len(snapshot['nodes'])} resources, "
        f"fixed ~${snapshot['estimated_monthly_fixed']:.2f}/mo, "
        f"MTD ${costs.get('mtd_gross', 0):.2f}, "
        f"credits left ${costs.get('credits_remaining', 0):.2f}"
    )
    for error in snapshot["errors"]:
        console.print(f"[yellow]warn[/yellow] {error}")


@aws_app.command(name="show")
def aws_show() -> None:
    """Print the latest AWS snapshot as a diagram."""
    from ascend.infrastructure.aws_inventory import render_diagram

    snapshot = AscendServices().get_aws_snapshot()
    if not snapshot:
        console.print("No AWS snapshot yet. Run 'ascend aws snapshot'.")
        raise typer.Exit(1)
    console.print(f"[bold]AWS {snapshot['account']}[/bold] :: taken {snapshot['taken_at']}")
    for _title, tree in render_diagram(snapshot):
        console.print()
        console.print(tree)


@calendar_app.command(name="steward")
def calendar_steward(
    apply: bool = typer.Option(
        False, "--apply", help="Move the sessions and send the summary email (default: dry run)"
    ),
) -> None:
    """Reschedule red (skipped) Ascend sessions into free slots and email today's agenda."""
    report = AscendServices().run_calendar_steward(apply=apply)
    mode = "APPLIED" if apply else "DRY RUN"
    console.print(f"[bold green]CALENDAR STEWARD :: {mode}[/bold green]")
    for title, old, new in report.moved:
        console.print(f" • {title}: {old:%a %d %H:%M} → {new:%a %d %H:%M}")
    for title, old in report.unplaced:
        console.print(f" • [yellow]no slot[/yellow] {title} (was {old:%a %d %H:%M})")
    console.print(f"Today: {len(report.agenda)} events")


_STATUS_MARK = {"done": "[green]✓[/green]", "skipped": "[red]✗[/red]", "planned": "[dim]·[/dim]"}


def _parse_day(day: str | None) -> date:
    if day in (None, "today"):
        return date.today()
    if day == "yesterday":
        return date.today() - timedelta(days=1)
    if day == "tomorrow":
        return date.today() + timedelta(days=1)
    return date.fromisoformat(day)


@app.command(name="agenda")
def agenda(
    day: str = typer.Argument("today", help="today, yesterday, tomorrow or YYYY-MM-DD"),
) -> None:
    """Numbered plan sessions for a day with their status (use the numbers with done/skip)."""
    sessions = AscendServices().list_plan_sessions(_parse_day(day))
    if not sessions:
        console.print("No plan sessions.")
    for i, s in enumerate(sessions, 1):
        start = datetime.fromisoformat(s["start"])
        end = datetime.fromisoformat(s["end"])
        console.print(f"{i:>2} {_STATUS_MARK[s['status']]} {start:%H:%M}–{end:%H:%M}  {s['title']}")


def _mark(numbers: list[int], status: str, day: str) -> None:
    services = AscendServices()
    sessions = services.list_plan_sessions(_parse_day(day))
    for n in numbers:
        if not 1 <= n <= len(sessions):
            console.print(f"[red]No session {n}[/red] (see 'ascend agenda {day}')")
            continue
        result = services.set_plan_session_status(sessions[n - 1]["id"], status)
        console.print(f"{_STATUS_MARK[status]} {result['title']}")


@app.command(name="done")
def done(
    numbers: list[int] = typer.Argument(..., help="Session numbers from 'ascend agenda'"),
    day: str = typer.Option("today", "--day", "-d"),
) -> None:
    """Mark plan sessions done (green in Google Calendar)."""
    _mark(numbers, "done", day)


@app.command(name="skip")
def skip(
    numbers: list[int] = typer.Argument(..., help="Session numbers from 'ascend agenda'"),
    day: str = typer.Option("today", "--day", "-d"),
) -> None:
    """Mark plan sessions skipped (red); the 07:00 steward reschedules them."""
    _mark(numbers, "skipped", day)


@app.command(name="undo")
def undo(
    numbers: list[int] = typer.Argument(..., help="Session numbers from 'ascend agenda'"),
    day: str = typer.Option("today", "--day", "-d"),
) -> None:
    """Reset plan sessions to planned."""
    _mark(numbers, "planned", day)
