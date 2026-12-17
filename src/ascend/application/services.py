import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from ascend import __version__
from ascend.config import Settings
from ascend.domain.models import (
    GeoTag,
    BibliographyDocument,
    CalendarAccount,
    CalendarEvent,
    CalendarProvider,
    ChemicalElement,
    ColorAnalysis,
    ContactProfile,
    FileArtifact,
    GuidedSetupStatus,
    HealthReport,
    IngestionJob,
    MathCalculationResult,
    MediaPlayerStatus,
    NasaApod,
    NetworkDevice,
    Note,
    NoteLink,
    OutboxMessage,
    ParallelAgent,
    ReconciliationPlan,
    RSSFeed,
    RSSItem,
    SkyConstellation,
    Snippet,
    SpacecraftSignal,
    SpeciesIdentification,
    StudySession,
    SyncConflict,
    SyncState,
    SystemResources,
    Task,
    TaskCommunicationIntent,
    TaskPriority,
    TerminalSession,
    TLDRPage,
    TodayDashboard,
    VaultGraph,
    VaultGraphEdge,
    VaultGraphNode,
    VisidataSheetInfo,
    WatsonTimeEntry,
    WeatherReport,
)
from ascend.domain.ports import ExternalAdapterPort
from ascend.infrastructure.adapters import (
    EmailIngestionWorker,
    ExecutableAdapter,
    GmailSendingAdapter,
    GoogleCalendarAdapter,
    GoogleDriveCatalogAdapter,
    GoogleOAuthAdapter,
    GoogleTasksAdapter,
    LlamaCppAdapter,
    SyncthingAdapter,
    open_note_in_obsidian,
    open_note_in_vim,
)
from ascend.infrastructure.calendar_sync import (
    CalendarAccountRepository,
    CalendarEventLinkRepository,
    CalendarSyncCursorRepository,
    GoogleCalendarSyncEngine,
)
from ascend.infrastructure.communications import (
    ContactManager,
    OutboxDispatcher,
    OutboxRepository,
    TemplateRenderer,
)
from ascend.infrastructure.database import DatabaseManager, NoteLinkModel
from ascend.infrastructure.extended_tools import (
    ArtTimerAdapter,
    AsciiWeatherAnimator,
    AstrotermPlanetarium,
    BirdaAudioIdentifier,
    DeepSpaceAdapter,
    DeezerPlayerAdapter,
    GoogleCalendarCLIAdapter,
    GrpcClientAdapter,
    HgetTextRenderer,
    LowchartsRenderer,
    MandelbrotGenerator,
    MapsciiViewer,
    MarkdownTerminalViewer,
    NasaApodFetcher,
    NetworkScannerAdapter,
    ObsidianVaultCLIAdapter,
    PapisBibliographyManager,
    ParallelAgentPool,
    PastelColorManipulator,
    PeriodicTableExplorer,
    QalculateMathAdapter,
    SparklineGenerator,
    VisidataInspector,
    WatsonTimeTracker,
)
from ascend.infrastructure.files import FilesystemManager
from ascend.infrastructure.gantt import MermaidGanttGenerator
from ascend.infrastructure.ics import generate_ics_content, parse_ics_content
from ascend.infrastructure.ingestion import IngestionJobManager
from ascend.infrastructure.kanbn import KanbnBoard
from ascend.infrastructure.repositories import (
    SQLiteCalendarRepository,
    SQLiteFileRepository,
    SQLiteIngestionRepository,
    SQLiteNoteRepository,
    SQLiteSnippetRepository,
    SQLiteStudyRepository,
    SQLiteTaskRepository,
)
from ascend.infrastructure.sync import SyncReconciler
from ascend.infrastructure.system import (
    SystemResourceMonitor,
    TerminalSessionManager,
    TLDRManager,
)
from ascend.infrastructure.vault import VaultManager, extract_wikilinks


class AscendServices:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.settings.ensure_directories()
        self.db = DatabaseManager(self.settings.database_path)
        self.vault = VaultManager(self.settings.resolved_vault_path)
        self.fs_manager = FilesystemManager(self.settings.resolved_vault_path)
        self.sync_reconciler = SyncReconciler(self.db, self.settings.resolved_vault_path)
        self.kanbn_board = KanbnBoard(self.settings.resolved_vault_path)
        self.gantt_generator = MermaidGanttGenerator(self.settings.resolved_vault_path)

        self.task_repo = SQLiteTaskRepository(self.db)
        self.note_repo = SQLiteNoteRepository(self.db, self.vault)
        self.study_repo = SQLiteStudyRepository(self.db)
        self.calendar_repo = SQLiteCalendarRepository(self.db)
        self.file_repo = SQLiteFileRepository(self.db)
        self.ingestion_repo = SQLiteIngestionRepository(self.db)
        self.snippet_repo = SQLiteSnippetRepository(self.db)
        self.ingestion_manager = IngestionJobManager(
            self.ingestion_repo, self.settings.resolved_vault_path
        )
        self.reindex_vault_notes()

        self.resource_monitor = SystemResourceMonitor()
        self.session_manager = TerminalSessionManager()
        self.tldr_manager = TLDRManager()

        self.space_adapter = DeepSpaceAdapter()
        self.network_adapter = NetworkScannerAdapter()
        from ascend.infrastructure.open_data import OpenDataService

        self.open_data = OpenDataService(self.settings)
        self.agent_pool = ParallelAgentPool()
        self.grpc_adapter = GrpcClientAdapter()
        self.media_player = DeezerPlayerAdapter()

        self.art_timer = ArtTimerAdapter()
        self.watson_tracker = WatsonTimeTracker()
        self.vault_cli = ObsidianVaultCLIAdapter()
        self.gcal_cli = GoogleCalendarCLIAdapter()
        self.md_viewer = MarkdownTerminalViewer()
        self.math_calc = QalculateMathAdapter()
        self.papis_bib = PapisBibliographyManager()
        self.ascii_weather = AsciiWeatherAnimator()
        self.hget_reader = HgetTextRenderer()
        self.mapscii_viewer = MapsciiViewer()
        self.nasa_apod = NasaApodFetcher()
        self.periodic_table = PeriodicTableExplorer()
        self.astro_planetarium = AstrotermPlanetarium()
        self.birda_identifier = BirdaAudioIdentifier()
        self.visidata_inspector = VisidataInspector()

        self.mandelbrot = MandelbrotGenerator()
        self.sparkline = SparklineGenerator()
        self.pastel = PastelColorManipulator()
        self.lowcharts = LowchartsRenderer()
        self.oauth_adapter = GoogleOAuthAdapter(
            token_path=self.settings.google_token_path,
            creds_path=self.settings.google_credentials_path,
            redirect_uri=self.settings.google_redirect_uri,
            client_id=self.settings.google_client_id,
            client_secret=self.settings.google_client_secret,
        )
        integration_config = self._load_integration_config()
        drive_folder = str(
            integration_config.get("google_drive_folder") or self.settings.google_drive_folder
        )
        self.google_drive_adapter = GoogleDriveCatalogAdapter(
            self.oauth_adapter,
            repository_folder=drive_folder,
            downloads_path=self.settings.downloads_path,
        )
        self.google_tasks_adapter = GoogleTasksAdapter(self.oauth_adapter)
        self.google_calendar_adapter = GoogleCalendarAdapter(self.oauth_adapter)
        self.gmail_adapter = GmailSendingAdapter(self.oauth_adapter)
        self.email_worker = EmailIngestionWorker()

        self.account_repo = CalendarAccountRepository(self.db)
        self.link_repo = CalendarEventLinkRepository(self.db)
        self.cursor_repo = CalendarSyncCursorRepository(self.db)
        self.gcal_sync_engine = GoogleCalendarSyncEngine(
            adapter=self.google_calendar_adapter,
            db=self.db,
            account_repo=self.account_repo,
            link_repo=self.link_repo,
            cursor_repo=self.cursor_repo,
        )

        project_root = Path(__file__).resolve().parent.parent.parent.parent
        templates_dir = project_root / "templates"
        self.contact_manager = ContactManager(self.settings.config_home / "contacts.json")
        self.template_renderer = TemplateRenderer(templates_dir)
        self.outbox_repo = OutboxRepository(self.db)
        self.outbox_dispatcher = OutboxDispatcher(
            outbox_repo=self.outbox_repo,
            template_renderer=self.template_renderer,
            contact_manager=self.contact_manager,
            gmail_adapter=self.gmail_adapter,
        )

        self.llama_adapter = LlamaCppAdapter(
            self.settings.llama_base_url, self.settings.llama_model
        )
        self.adapters: list[ExternalAdapterPort] = [
            self.google_drive_adapter,
            self.google_calendar_adapter,
            self.google_tasks_adapter,
            self.llama_adapter,
            ExecutableAdapter("docling", "docling"),
            ExecutableAdapter("ffmpeg", "ffmpeg"),
            SyncthingAdapter(self.settings.syncthing_url),
        ]

    @property
    def _integration_config_path(self):
        return self.settings.config_home / "integrations.json"

    def _load_integration_config(self) -> dict[str, Any]:
        path = self._integration_config_path
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_integration_config(self, **updates: Any) -> None:
        path = self._integration_config_path
        data = self._load_integration_config()
        data.update(updates)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        path.chmod(0o600)

    def reindex_vault_notes(self) -> int:
        """Discover externally-created/edited Markdown files (Obsidian/Syncthing)."""
        indexed = 0
        for path in self.vault.list_note_files():
            rel = str(path.relative_to(self.settings.resolved_vault_path))
            try:
                note = self.note_repo.index_existing_file(rel)
                self._index_note_links(note)
                indexed += 1
            except Exception:
                continue
        return indexed

    # --- Tasks ---
    def add_task(
        self,
        title: str,
        priority: str = "med",
        due_date: str | None = None,
        tags: list[str] | None = None,
        communication_intent: str = "none",
        delegate_to: str | None = None,
    ) -> Task:
        clean_tags = tags or []
        task = Task(
            title=title,
            priority=TaskPriority(priority),
            due_date=due_date,
            tags=clean_tags,
            communication_intent=communication_intent,
            delegate_to=delegate_to,
        )
        saved = self.task_repo.add(task)

        if communication_intent != "none" and delegate_to:
            try:
                intent = TaskCommunicationIntent(communication_intent)
                self.outbox_dispatcher.enqueue_for_task(saved, intent, delegate_to)
            except Exception:
                pass
        return saved

    def list_tasks(self, pending_only: bool = False) -> list[Task]:
        if pending_only:
            return self.task_repo.list_pending()
        return self.task_repo.list_all()

    def complete_task(self, task_id: str) -> Task | None:
        return self.task_repo.mark_done(task_id)

    # --- Notes & Vault Graph ---
    def add_note(
        self,
        title: str,
        content: str = "",
        tags: list[str] | None = None,
        filename: str | None = None,
        geo: GeoTag | None = None,
    ) -> Note:
        clean_tags = tags or []
        if not filename:
            safe_name = title.lower().replace(" ", "_").replace("/", "_")
            filename = f"{safe_name}.md"
        if not filename.endswith(".md"):
            filename += ".md"

        note = Note(title=title, path=filename, tags=clean_tags, content=content, geo=geo)
        saved = self.note_repo.save(note)
        self._index_note_links(saved)
        return saved

    def notes_near(self, lat: float, lon: float, radius_m: float = 1000) -> list[dict[str, Any]]:
        """Geotagged notes within radius_m, nearest first, with distance and bearing."""
        from ascend.infrastructure.geo import bearing_deg, haversine_m

        rows = []
        for note in self.note_repo.list_geotagged():
            assert note.geo is not None
            distance = haversine_m(lat, lon, note.geo.lat, note.geo.lon)
            if distance <= radius_m:
                rows.append(
                    {
                        **note.model_dump(mode="json"),
                        "distance_m": round(distance, 1),
                        "bearing_deg": round(bearing_deg(lat, lon, note.geo.lat, note.geo.lon), 1),
                    }
                )
        return sorted(rows, key=lambda r: r["distance_m"])

    def list_notes(self) -> list[Note]:
        self.reindex_vault_notes()
        return self.note_repo.list_all()

    def get_note(self, note_id: str) -> Note | None:
        return self.note_repo.get(note_id)

    def search_notes(self, query: str) -> list[Note]:
        self.reindex_vault_notes()
        return self.note_repo.search(query)

    def sync_kanbn_board(self) -> list[Task]:
        board_tasks = self.kanbn_board.parse_board()
        for t in board_tasks:
            self.task_repo.add(t)
        all_tasks = self.task_repo.list_all()
        self.kanbn_board.write_board(all_tasks)
        return all_tasks

    def edit_note_in_vim(self, note_id: str) -> bool:
        note = self.note_repo.get(note_id)
        if not note:
            return False
        full_path = self.settings.resolved_vault_path / note.path
        return open_note_in_vim(full_path)

    def open_note_in_obsidian(self, note_id: str) -> str:
        note = self.note_repo.get(note_id)
        if not note:
            return ""
        vault_name = self.settings.resolved_vault_path.name
        return open_note_in_obsidian(vault_name, note.path)

    def generate_gantt_schedule(self) -> str:
        tasks = self.task_repo.list_all()
        events = self.calendar_repo.list_all()
        self.gantt_generator.write_gantt_file(tasks, events)
        return self.gantt_generator.generate_mermaid_code(tasks, events)

    def set_google_drive_folder(self, folder_name: str) -> str:
        folder = self.google_drive_adapter.set_repository_folder(folder_name)
        self._save_integration_config(google_drive_folder=folder)
        return folder

    def _index_note_links(self, note: Note) -> None:
        wikilinks = extract_wikilinks(note.content)
        all_notes = self.note_repo.list_all()
        title_map = {n.title.lower(): n.id for n in all_notes}

        with self.db.get_session() as session:
            session.query(NoteLinkModel).filter(NoteLinkModel.source_note_id == note.id).delete()

            for link_title in wikilinks:
                target_id = title_map.get(link_title.lower())
                model = NoteLinkModel(
                    source_note_id=note.id,
                    target_note_title=link_title,
                    target_note_id=target_id,
                    link_type="wikilink",
                )
                session.add(model)
            session.commit()

    def get_note_backlinks(self, note_id: str) -> list[NoteLink]:
        note = self.note_repo.get(note_id)
        if not note:
            return []

        with self.db.get_session() as session:
            models = (
                session.query(NoteLinkModel)
                .filter(
                    (NoteLinkModel.target_note_id == note_id)
                    | (NoteLinkModel.target_note_title.ilike(note.title))
                )
                .all()
            )
            return [
                NoteLink(
                    source_note_id=str(m.source_note_id),
                    target_note_title=str(m.target_note_title),
                    target_note_id=m.target_note_id,
                    link_type=str(m.link_type),
                )
                for m in models
            ]

    def get_vault_graph(self) -> VaultGraph:
        all_notes = self.note_repo.list_all()
        nodes = [VaultGraphNode(id=n.id, title=n.title, tags=n.tags) for n in all_notes]
        edges: list[VaultGraphEdge] = []

        with self.db.get_session() as session:
            models = session.query(NoteLinkModel).all()
            for m in models:
                target_id = m.target_note_id or m.target_note_title
                edges.append(
                    VaultGraphEdge(
                        source=str(m.source_note_id),
                        target=str(target_id),
                        label="wikilink",
                    )
                )

        return VaultGraph(nodes=nodes, edges=edges)

    # --- Study ---
    def start_study(self, subject: str, notes: str | None = None) -> StudySession:
        active = self.study_repo.get_active()
        if active:
            self.stop_study()
        session = StudySession(subject=subject, notes=notes)
        return self.study_repo.save(session)

    def stop_study(self) -> StudySession | None:
        active = self.study_repo.get_active()
        if not active:
            return None
        now = datetime.now(UTC)
        active.ended_at = now
        duration = int((now - active.started_at).total_seconds() / 60)
        active.duration_minutes = max(1, duration)
        return self.study_repo.save(active)

    def get_active_study(self) -> StudySession | None:
        return self.study_repo.get_active()

    def list_study_sessions(self) -> list[StudySession]:
        return self.study_repo.list_all()

    # --- Calendar ---
    def add_calendar_event(
        self,
        summary: str,
        start_time: datetime,
        end_time: datetime,
        description: str | None = None,
        location: str | None = None,
        tags: list[str] | None = None,
    ) -> CalendarEvent:
        clean_tags = tags or []
        evt = CalendarEvent(
            summary=summary,
            start_time=start_time,
            end_time=end_time,
            description=description,
            location=location,
            tags=clean_tags,
        )
        return self.calendar_repo.add(evt)

    def list_calendar_events(self) -> list[CalendarEvent]:
        return self.calendar_repo.list_all()

    def import_ics_content(self, content: str) -> list[CalendarEvent]:
        parsed = parse_ics_content(content)
        saved: list[CalendarEvent] = []
        for evt in parsed:
            saved.append(self.calendar_repo.add(evt))
        return saved

    def export_ics_content(self) -> str:
        events = self.calendar_repo.list_all()
        return generate_ics_content(events)

    # --- Calendar Accounts & Sync ---
    def list_calendar_accounts(self) -> list[CalendarAccount]:
        return self.account_repo.list_all()

    def add_calendar_account(
        self,
        provider: str,
        email: str,
        display_name: str = "",
    ) -> CalendarAccount:
        return self.account_repo.upsert(
            CalendarAccount(
                provider=CalendarProvider(provider),
                email=email,
                display_name=display_name or email,
            )
        )

    def sync_google_calendar(
        self,
        calendar_id: str = "primary",
        full_sync: bool = False,
    ) -> dict[str, Any]:
        if not self.oauth_adapter.is_authenticated():
            raise RuntimeError(
                "Google account is not connected; run `ascend sync auth --guided` first"
            )
        email = self.gcal_sync_engine.discover_account_email()
        if not email:
            raise RuntimeError("Could not determine Google account email")
        account = self.gcal_sync_engine.ensure_account(email)
        result = self.gcal_sync_engine.sync_pull(account, calendar_id, full_sync=full_sync)
        return {"account": email, "calendar_id": calendar_id, **result}

    def push_calendar_event_to_google(
        self,
        event_id: str,
        calendar_id: str = "primary",
    ) -> dict[str, str]:
        if not self.oauth_adapter.is_authenticated():
            raise RuntimeError("Google account is not connected")
        email = self.gcal_sync_engine.discover_account_email()
        account = self.gcal_sync_engine.ensure_account(email)
        link = self.gcal_sync_engine.push_event(event_id, account, calendar_id)
        return {
            "local_event_id": link.local_event_id,
            "remote_event_id": link.remote_event_id,
            "status": "pushed",
        }

    # --- Files ---
    def index_files(self) -> list[FileArtifact]:
        scanned = self.fs_manager.index_directory()
        saved: list[FileArtifact] = []
        for art in scanned:
            saved.append(self.file_repo.save(art))
        return saved

    def list_files(self) -> list[FileArtifact]:
        return self.file_repo.list_all()

    def search_files(self, query: str) -> list[FileArtifact]:
        return self.file_repo.search(query)

    def reveal_file(self, file_id_or_path: str) -> tuple[FileArtifact | None, str]:
        all_files = self.file_repo.list_all()
        target: FileArtifact | None = None
        for f in all_files:
            if (
                f.id == file_id_or_path
                or f.path == file_id_or_path
                or f.id.startswith(file_id_or_path)
            ):
                target = f
                break

        if not target:
            return None, ""

        preview = self.fs_manager.read_file_text(target.path)
        return target, preview

    # --- Ingestion & Auto Email Digestion ---
    def create_ingestion_job(self, source_path: str, job_type: str) -> IngestionJob:
        job = IngestionJob(source_path=source_path, job_type=job_type)
        return self.ingestion_repo.save(job)

    def list_ingestion_jobs(self) -> list[IngestionJob]:
        return self.ingestion_repo.list_all()

    def get_ingestion_job(self, job_id: str) -> IngestionJob | None:
        return self.ingestion_repo.get(job_id)

    def run_ingestion_job(self, job_id: str) -> IngestionJob | None:
        job = self.ingestion_repo.get(job_id)
        if not job:
            return None
        return self.ingestion_manager.execute_job(job)

    def resume_pending_jobs(self) -> list[IngestionJob]:
        pending = self.ingestion_repo.list_pending()
        executed: list[IngestionJob] = []
        for job in pending:
            executed.append(self.ingestion_manager.execute_job(job))
        return executed

    def ingest_email_text(self, email_text: str) -> tuple[list[Task], list[CalendarEvent]]:
        tasks, events = self.email_worker.process_email(email_text)
        saved_tasks: list[Task] = []
        saved_events: list[CalendarEvent] = []

        for t in tasks:
            saved_tasks.append(self.task_repo.add(t))
        for e in events:
            saved_events.append(self.calendar_repo.add(e))

        return saved_tasks, saved_events

    # --- Google Sync & OAuth ---
    def configure_google_client_credentials(self, client_id: str, client_secret: str = "") -> None:
        self.oauth_adapter.save_client_credentials(client_id, client_secret)

    def start_guided_google_oauth(self) -> str:
        return self.oauth_adapter.open_browser_for_auth()

    def authenticate_google(self, access_token: str, refresh_token: str) -> None:
        self.oauth_adapter.save_tokens(access_token, refresh_token)

    def exchange_google_oauth_code(self, code: str, state: str | None = None) -> dict[str, Any]:
        return self.oauth_adapter.exchange_code(code, state=state)

    def sync_google_tasks(self) -> list[dict[str, Any]]:
        tasks = self.task_repo.list_all()
        return self.google_tasks_adapter.sync_tasks(tasks)

    def list_remote_google_drive_catalog(self) -> list[dict[str, Any]]:
        return self.google_drive_adapter.list_remote_catalog()

    def fetch_remote_google_drive_file(self, file_id: str) -> dict[str, Any]:
        return self.google_drive_adapter.fetch_file_content(file_id)

    def sync_google_drive(self, dry_run: bool = True) -> ReconciliationPlan:
        if not self.oauth_adapter.is_authenticated():
            raise RuntimeError(
                "Google account is not connected; run `ascend sync auth --guided` first"
            )
        catalog = self.google_drive_adapter.list_remote_catalog()
        remote_states: list[dict[str, str]] = []
        for item in catalog:
            name = str(item.get("name", ""))
            if name.lower().endswith(".md"):
                remote_states.append(
                    self.google_drive_adapter.read_markdown_for_sync(str(item["id"]))
                )

        plan = self.sync_reconciler.plan_reconciliation(remote_states, dry_run=dry_run)
        if dry_run:
            return plan

        for action in plan.actions:
            if action.action_type != "PUSH":
                continue
            local_path = self.settings.resolved_vault_path / action.entity_path
            uploaded = self.google_drive_adapter.upload_markdown(local_path, action.remote_id)
            digest = self.sync_reconciler.hash_path(local_path)
            self.sync_reconciler.record_mapping(
                action.entity_path, str(uploaded["id"]), digest, digest
            )
        self.reindex_vault_notes()
        return plan

    # --- System Tools (bpytop, tmux, tldr, pet, taskwarrior) ---
    # --- Calendar steward ---
    def _steward(self) -> Any:
        from ascend.infrastructure.calendar_steward import CalendarSteward

        return CalendarSteward(
            self.google_calendar_adapter, self.gmail_adapter, open_data=self.open_data
        )

    def run_calendar_steward(self, apply: bool = False, now: datetime | None = None) -> Any:
        return self._steward().run(apply=apply, now=now)

    def list_plan_sessions(self, day: date | None = None) -> list[dict[str, Any]]:
        return self._steward().sessions(day or date.today())

    def set_plan_session_status(self, event_id: str, status: str) -> dict[str, Any]:
        return self._steward().set_status(event_id, status)

    # --- AWS inventory ---
    def take_aws_snapshot(self, with_costs: bool = True) -> dict[str, Any]:
        from ascend.infrastructure.aws_inventory import AwsInventoryCollector

        collector = AwsInventoryCollector(
            self.settings.aws_snapshot_path,
            profile=self.settings.aws_profile,
            credit_total=self.settings.aws_credit_total,
        )
        snapshot = collector.collect(with_costs=with_costs)
        collector.save(snapshot)
        return snapshot

    def get_aws_snapshot(self) -> dict[str, Any] | None:
        from ascend.infrastructure.aws_inventory import load_latest_snapshot

        return load_latest_snapshot(self.settings.aws_snapshot_path)

    def get_system_resources(self) -> SystemResources:
        return self.resource_monitor.collect_stats()

    def list_terminal_sessions(self) -> list[TerminalSession]:
        return self.session_manager.list_sessions()

    def create_terminal_session(self, name: str) -> TerminalSession:
        return self.session_manager.create_session(name)

    def attach_terminal_session(self, name: str) -> TerminalSession | None:
        return self.session_manager.attach_session(name)

    def get_tldr(self, command: str) -> TLDRPage:
        return self.tldr_manager.get_page(command)

    def add_snippet(
        self, title: str, command: str, description: str = "", tags: list[str] | None = None
    ) -> Snippet:
        clean_tags = tags or []
        snip = Snippet(title=title, command=command, description=description, tags=clean_tags)
        return self.snippet_repo.save(snip)

    def list_snippets(self) -> list[Snippet]:
        return self.snippet_repo.list_all()

    # --- Extended Tools (ls-horizons, netscanner, Raijin, amux, chiko, newsboat, dzr) ---
    def get_deep_space_telemetry(self) -> list[SpacecraftSignal]:
        return self.space_adapter.get_active_signals()

    def scan_network(self) -> list[NetworkDevice]:
        return self.network_adapter.scan_subnet()

    def get_weather(self, location: str = "Local") -> WeatherReport:
        """Current weather at the last reported location (the location argument is ignored)."""
        data = self.open_data.weather()
        if data.get("status") != "ok":
            raise RuntimeError(data.get("error", "weather unavailable"))
        now = data["now"]
        return WeatherReport(
            location=data["place"],
            temperature_c=now["temp_c"],
            condition=now["condition"],
            humidity_pct=int(now["humidity"]),
            wind_kmh=now["wind_kmh"],
        )

    def list_parallel_agents(self) -> list[ParallelAgent]:
        return self.agent_pool.list_agents()

    def spawn_parallel_agent(self, task_description: str) -> ParallelAgent:
        return self.agent_pool.spawn_agent(task_description)

    def inspect_grpc_endpoint(self, endpoint: str) -> dict[str, Any]:
        return self.grpc_adapter.inspect_endpoint(endpoint)

    def list_rss_feeds(self) -> list[RSSFeed]:
        feeds = self.open_data.headlines().get("feeds", [])
        return [RSSFeed(title=f["title"], url=f["url"], unread_count=len(f["items"])) for f in feeds]

    def get_rss_feed_items(self, feed_title: str) -> list[RSSItem]:
        for feed in self.open_data.headlines().get("feeds", []):
            if feed["title"].lower() == feed_title.lower():
                return [
                    RSSItem(title=i["title"], link=i["link"], published="", summary="")
                    for i in feed["items"]
                ]
        return []

    def get_media_status(self) -> MediaPlayerStatus:
        return self.media_player.get_status()

    def play_media_track(self, query: str) -> MediaPlayerStatus:
        return self.media_player.play_track(query)

    # --- 15 Tool Adapters ---
    def start_art_timer(self, minutes: int = 25) -> str:
        return self.art_timer.start_timer(minutes)

    def log_watson_time(self, project: str, minutes: int, tags: list[str]) -> WatsonTimeEntry:
        return self.watson_tracker.log_time(project, minutes, tags)

    def list_watson_entries(self) -> list[WatsonTimeEntry]:
        return self.watson_tracker.list_entries()

    def query_vault_cli(self, query: str) -> list[dict[str, str]]:
        return self.vault_cli.query_vault(query)

    def list_gcal_agenda(self) -> list[dict[str, str]]:
        return self.gcal_cli.list_agenda()

    def render_markdown_file(self, file_path: str) -> str:
        return self.md_viewer.render_markdown(file_path)

    def calculate_math(self, expression: str) -> MathCalculationResult:
        return self.math_calc.calculate(expression)

    def list_papis_bibliography(self) -> list[BibliographyDocument]:
        return self.papis_bib.list_papers()

    def get_ascii_weather(self, location: str = "Local") -> str:
        return self.ascii_weather.get_ascii_art(location)

    def fetch_hget_text(self, url: str) -> str:
        return self.hget_reader.fetch_text(url)

    def render_mapscii(self, lat: float = 37.77, lon: float = -122.41) -> str:
        return self.mapscii_viewer.render_map(lat, lon)

    def get_nasa_apod(self) -> NasaApod:
        return self.nasa_apod.get_apod()

    def get_periodic_element(self, query: str) -> ChemicalElement:
        return self.periodic_table.get_element(query)

    def get_astro_sky(self) -> SkyConstellation:
        return self.astro_planetarium.get_sky_view()

    def identify_bird_audio(self, audio_path: str) -> SpeciesIdentification:
        return self.birda_identifier.identify_audio(audio_path)

    def inspect_visidata_sheet(self, source_path: str) -> VisidataSheetInfo:
        return self.visidata_inspector.inspect_dataset(source_path)

    def render_mandelbrot(self, width: int = 40, height: int = 15) -> str:
        return self.mandelbrot.render_mandelbrot(width, height)

    def generate_sparkline(self, numbers: list[float]) -> str:
        return self.sparkline.generate(numbers)

    def analyze_color_hex(self, hex_code: str) -> ColorAnalysis:
        return self.pastel.analyze_hex(hex_code)

    def render_lowchart(self, values: list[float]) -> str:
        return self.lowcharts.render_barchart(values)

    def get_guided_setup_status(self) -> GuidedSetupStatus:
        return GuidedSetupStatus(
            google_oauth=self.oauth_adapter.is_authenticated(),
            drive_folder=self.google_drive_adapter.repository_folder,
            obsidian_vault=str(self.settings.resolved_vault_path),
            llama_cpp_online=any(
                a.name == "llama_cpp" and a.check_health().status == "online" for a in self.adapters
            ),
        )

    # --- Local AI ---
    def chat_local_ai(self, prompt: str, include_note_context: bool = False) -> str:
        system = (
            "You are the local Ascend assistant. Be concise, preserve user privacy, and never claim "
            "to have changed tasks/notes unless an explicit tool operation was performed."
        )
        if include_note_context:
            matches = self.search_notes(prompt)[:5]
            if matches:
                context = "\n\n".join(f"# {note.title}\n{note.content[:4000]}" for note in matches)
                system += f"\nRelevant local note excerpts:\n{context}"
        return self.llama_adapter.chat(prompt, system=system)

    # --- Sync Reconciliation ---
    def reconcile_sync(
        self, remote_states: list[dict[str, str]] | None = None, dry_run: bool = True
    ) -> ReconciliationPlan:
        return self.sync_reconciler.plan_reconciliation(remote_states or [], dry_run=dry_run)

    def get_sync_conflicts(self) -> list[SyncConflict]:
        return self.sync_reconciler.get_conflicts()

    # --- Today & Health ---
    def get_today_dashboard(self) -> TodayDashboard:
        now = datetime.now(UTC)
        open_tasks = self.task_repo.list_pending()
        recent_notes = self.note_repo.list_all()[:5]
        study_mins = self.study_repo.get_today_minutes()
        active_study = self.study_repo.get_active()
        conflicts = self.get_sync_conflicts()

        sync_st = f"CONFLICTS ({len(conflicts)})" if conflicts else "IDLE"

        return TodayDashboard(
            date=now.strftime("%Y-%m-%d"),
            openTaskCount=len(open_tasks),
            recentNotes=[n.title for n in recent_notes],
            studyMinutes=study_mins,
            syncStatus=sync_st,
            healthStatus="OK",
            activeStudySubject=active_study.subject if active_study else None,
        )

    def get_health(self) -> HealthReport:
        adapter_states: dict[str, SyncState] = {}
        for adapter in self.adapters:
            adapter_states[adapter.name] = adapter.check_health()

        capabilities = [
            "tasks",
            "notes",
            "study",
            "calendar_local",
            "files_local",
            "vault_graph",
            "sync_reconciliation",
            "email_ingestion",
            "kanban_view",
            "gantt_view",
            "sqlite_wal",
            "markdown_vault",
            "openapi_v1",
        ]
        for name, state in adapter_states.items():
            if state.status in {"online", "available"}:
                capabilities.append(name)

        return HealthReport(
            status="ok",
            version=__version__,
            capabilities=capabilities,
            adapters={k: v.model_dump(mode="json") for k, v in adapter_states.items()},
        )

    # --- Contacts ---
    def list_contacts(self) -> list[ContactProfile]:
        return self.contact_manager.list_all()

    def get_contact(self, key: str) -> ContactProfile | None:
        return self.contact_manager.get(key)

    def save_contact(self, key: str, name: str, email: str = "", phone: str = "") -> ContactProfile:
        return self.contact_manager.save_contact(key, name, email, phone)

    # --- Outbox ---
    def list_outbox(self) -> list[OutboxMessage]:
        return self.outbox_repo.list_all()

    def dispatch_outbox(self) -> list[OutboxMessage]:
        return self.outbox_dispatcher.dispatch_pending()

    def send_test_email(self, to: str, subject: str, body: str) -> dict[str, Any]:
        if not self.oauth_adapter.is_authenticated():
            raise RuntimeError(
                "Google account is not connected; run `ascend sync auth --guided` first"
            )
        return self.gmail_adapter.send_email(to=to, subject=subject, body=body)

    # --- Seed Demo ---
    def seed_demo_data(self) -> dict[str, int]:
        self.add_task("Review Q3 Operations Roadmap", priority="high", tags=["roadmap", "q3"])
        self.add_task("Calibrate study timer defaults", priority="med", tags=["settings"])
        self.add_task(
            "Verify Android API contract compatibility", priority="high", tags=["android"]
        )

        n1 = self.add_note(
            title="Ascend Architecture Directives",
            content="# Ascend Microlith\nLocal-first, SQLite WAL. See [[Daily Operations Log]].",
            tags=["architecture", "docs"],
            filename="ascend_architecture_directives.md",
        )
        self.add_note(
            title="Daily Operations Log",
            content="# Operational Log\n- System ready. Links to [[Architecture Directives]].",
            tags=["log", "today"],
            filename="daily_operations_log.md",
        )
        self._index_note_links(n1)

        s1 = StudySession(
            subject="System Architecture & Rust/Python FFI",
            duration_minutes=45,
            started_at=datetime.now(UTC),
            ended_at=datetime.now(UTC),
            notes="Focused session on local-first data integrity.",
        )
        self.study_repo.save(s1)

        e1 = CalendarEvent(
            summary="Ascend Microlith Architecture Review",
            description="Weekly alignment on local-first data integrity.",
            start_time=datetime.now(UTC),
            end_time=datetime.now(UTC),
            location="Operations Command",
            tags=["review", "architecture"],
        )
        self.calendar_repo.add(e1)

        self.index_files()

        j1 = self.create_ingestion_job(
            source_path="ascend_architecture_directives.md",
            job_type="docling_document",
        )
        self.run_ingestion_job(j1.id)

        # Auto email digestion demo
        sample_email = "Subject: Q3 Planning on 2026-08-15\nMeeting call.\nTODO: Prepare slides"
        self.ingest_email_text(sample_email)

        return {"tasks": 4, "notes": 2, "study_sessions": 1}
