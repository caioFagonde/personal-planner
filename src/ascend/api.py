from datetime import date, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ascend import __version__
from ascend.application.services import AscendServices
from ascend.domain.models import (
    BibliographyDocument,
    CalendarEvent,
    ChemicalElement,
    ColorAnalysis,
    FileArtifact,
    GeoTag,
    GrpcInspection,
    GuidedSetupStatus,
    HealthReport,
    IngestionJob,
    MathCalculationResult,
    MediaPlayerStatus,
    NasaApod,
    NetworkDevice,
    Note,
    NoteLink,
    ReconciliationPlan,
    RSSFeed,
    RSSItem,
    SkyView,
    Snippet,
    SpacecraftSignal,
    SpeciesIdentification,
    StudySession,
    SyncConflict,
    SystemResources,
    Task,
    TerminalSession,
    TimerStatus,
    TLDRPage,
    TodayDashboard,
    VaultGraph,
    VisidataSheetInfo,
    WatsonTimeEntry,
    WeatherReport,
)
from ascend.infrastructure.extended_tools import ToolStateError

app = FastAPI(title="Ascend Local API", version=__version__)
services = AscendServices()


class TaskCreateRequest(BaseModel):
    title: str
    priority: str = "med"
    due_date: str | None = None
    tags: list[str] = Field(default_factory=list)


class NoteCreateRequest(BaseModel):
    title: str
    content: str = ""
    tags: list[str] = Field(default_factory=list)
    filename: str | None = None
    geo: GeoTag | None = None


class StudyStartRequest(BaseModel):
    subject: str
    notes: str | None = None


class CalendarEventCreateRequest(BaseModel):
    summary: str
    start_time: str
    end_time: str
    description: str | None = None
    location: str | None = None
    tags: list[str] = Field(default_factory=list)


class IcsImportRequest(BaseModel):
    content: str


class IngestionJobCreateRequest(BaseModel):
    source_path: str
    job_type: str = "docling_document"


class EmailIngestRequest(BaseModel):
    email_text: str


class GoogleAuthRequest(BaseModel):
    access_token: str
    refresh_token: str


@app.get("/api/v1/health", response_model=HealthReport)
async def get_health() -> HealthReport:
    return services.get_health()


@app.get("/api/v1/today", response_model=TodayDashboard)
async def get_today() -> TodayDashboard:
    return services.get_today_dashboard()


class SessionStatusRequest(BaseModel):
    status: str


@app.get("/api/v1/agenda")
def api_agenda(day: date | None = None) -> list[dict[str, Any]]:
    """Plan sessions for a day (default today) with status done/skipped/planned."""
    try:
        return services.list_plan_sessions(day)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/v1/agenda/{event_id}/status")
def api_agenda_status(event_id: str, request: SessionStatusRequest) -> dict[str, Any]:
    try:
        return services.set_plan_session_status(event_id, request.status)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class LocationRequest(BaseModel):
    lat: float
    lon: float
    source: str = "phone"


@app.post("/api/v1/location")
def api_set_location(request: LocationRequest) -> dict[str, Any]:
    """Clients (the phone) report where the user is; weather and holidays follow it."""
    return services.open_data.set_location(request.lat, request.lon, request.source)


@app.get("/api/v1/brief")
def api_brief() -> dict[str, Any]:
    """Location, weather, air quality, today's holiday and exchange rates."""
    return services.open_data.brief()


@app.get("/api/v1/headlines")
def api_headlines() -> dict[str, Any]:
    return services.open_data.headlines()


@app.get("/api/v1/holidays")
def api_holidays(year: int | None = None) -> dict[str, Any]:
    return services.open_data.holidays(year)


@app.get("/api/v1/tasks", response_model=list[Task])
async def list_tasks(pending_only: bool = False) -> list[Task]:
    return services.list_tasks(pending_only=pending_only)


@app.post("/api/v1/tasks", response_model=Task)
async def create_task(req: TaskCreateRequest) -> Task:
    return services.add_task(
        title=req.title, priority=req.priority, due_date=req.due_date, tags=req.tags
    )


@app.get("/api/v1/tasks/gantt/mermaid")
async def get_gantt_mermaid() -> dict[str, str]:
    code = services.generate_gantt_schedule()
    return {"mermaid_code": code}


@app.post("/api/v1/tasks/{task_id}/done", response_model=Task)
async def complete_task(task_id: str) -> Task:
    task = services.complete_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.get("/api/v1/notes", response_model=list[Note])
async def list_notes() -> list[Note]:
    return services.list_notes()


@app.post("/api/v1/notes", response_model=Note)
async def create_note(req: NoteCreateRequest) -> Note:
    return services.add_note(
        title=req.title, content=req.content, tags=req.tags, filename=req.filename, geo=req.geo
    )


class TripPosition(BaseModel):
    lat: float
    lon: float
    accuracy_m: float | None = None
    speed_mps: float | None = None
    time: datetime | None = None


@app.post("/api/v1/trip/position")
def trip_position(req: TripPosition) -> dict[str, Any]:
    """The phone reports its position during a trip; returns progress and pace-adjusted ETA."""
    from ascend.trips.core import TZ

    svc = services.trip_service()
    if not svc.active:
        raise HTTPException(status_code=404, detail="no active trip")
    when = (req.time or datetime.now(TZ)).astimezone(TZ)
    return svc.record(req.lat, req.lon, when, req.accuracy_m, req.speed_mps)


@app.get("/api/v1/trip/status")
def trip_status() -> dict[str, Any]:
    svc = services.trip_service()
    if not svc.active:
        raise HTTPException(status_code=404, detail="no active trip")
    return svc.status() or {"trip": svc.trip_id, "status": "no positions yet"}


@app.get("/api/v1/trip/plan")
def trip_plan() -> dict[str, Any]:
    """Stops and per-leg plan (no dense samples) for clients and the map."""
    svc = services.trip_service()
    if not svc.active:
        raise HTTPException(status_code=404, detail="no active trip")
    trip = svc.trip()
    legs = [{k: lg[k] for k in ("from", "to", "distance_km", "depart", "arrive", "sun", "flags", "grades", "hotspots") if k in lg}
            | {"border": lg.get("border")} for lg in trip["legs"]]
    return {"id": trip["id"], "name": trip["name"], "stops": trip["stops"], "legs": legs}


@app.get("/api/v1/trip/track")
def trip_track() -> dict[str, Any]:
    svc = services.trip_service()
    rows = svc.positions() if svc.active else []
    return {"type": "Feature", "properties": {"points": len(rows)},
            "geometry": {"type": "LineString", "coordinates": [[r["lon"], r["lat"]] for r in rows]}}


@app.get("/api/v1/trip/brief")
def trip_brief_api(day: str, departs: str | None = None) -> dict[str, str]:
    return {"text": services.trip_brief(day, departs.split(",") if departs else None)}


@app.get("/api/v1/geo/project")
def geo_project(lat: float, lon: float) -> dict[str, Any]:
    """Auto-selected metric projection for a point (SIRGAS 2000 / UTM in Brazil, else WGS 84 / UTM)."""
    from ascend.infrastructure.geo import project

    return project(lat, lon)


@app.get("/api/v1/notes/nearby")
def notes_nearby(lat: float, lon: float, radius_m: float = 1000) -> list[dict[str, Any]]:
    """Geotagged notes within radius_m of a point, nearest first (for the AR view)."""
    return services.notes_near(lat, lon, radius_m)


@app.get("/api/v1/notes/graph", response_model=VaultGraph)
async def get_vault_graph() -> VaultGraph:
    return services.get_vault_graph()


@app.get("/api/v1/notes/{note_id}/backlinks", response_model=list[NoteLink])
async def get_note_backlinks(note_id: str) -> list[NoteLink]:
    return services.get_note_backlinks(note_id)


@app.get("/api/v1/search", response_model=list[Note])
async def search_notes(q: str = Query(..., min_length=1)) -> list[Note]:
    return services.search_notes(q)


@app.get("/api/v1/study", response_model=list[StudySession])
async def list_study_sessions() -> list[StudySession]:
    return services.list_study_sessions()


@app.post("/api/v1/study/start", response_model=StudySession)
async def start_study(req: StudyStartRequest) -> StudySession:
    return services.start_study(subject=req.subject, notes=req.notes)


@app.post("/api/v1/study/stop", response_model=StudySession)
async def stop_study() -> StudySession:
    session = services.stop_study()
    if not session:
        raise HTTPException(status_code=404, detail="No active study session to stop")
    return session


# --- Calendar Endpoints ---
@app.get("/api/v1/calendar/events", response_model=list[CalendarEvent])
async def list_calendar_events() -> list[CalendarEvent]:
    return services.list_calendar_events()


@app.post("/api/v1/calendar/events", response_model=CalendarEvent)
async def create_calendar_event(req: CalendarEventCreateRequest) -> CalendarEvent:
    st = datetime.fromisoformat(req.start_time)
    et = datetime.fromisoformat(req.end_time)
    return services.add_calendar_event(
        summary=req.summary,
        start_time=st,
        end_time=et,
        description=req.description,
        location=req.location,
        tags=req.tags,
    )


@app.post("/api/v1/calendar/import", response_model=list[CalendarEvent])
async def import_calendar_ics(req: IcsImportRequest) -> list[CalendarEvent]:
    return services.import_ics_content(req.content)


@app.get("/api/v1/calendar/export")
async def export_calendar_ics() -> Response:
    ics_str = services.export_ics_content()
    return Response(content=ics_str, media_type="text/calendar")


# --- Files Endpoints ---
@app.get("/api/v1/files", response_model=list[FileArtifact])
async def list_files() -> list[FileArtifact]:
    return services.list_files()


@app.post("/api/v1/files/index", response_model=list[FileArtifact])
async def index_files() -> list[FileArtifact]:
    return services.index_files()


@app.get("/api/v1/files/search", response_model=list[FileArtifact])
async def search_files(q: str = Query(..., min_length=1)) -> list[FileArtifact]:
    return services.search_files(q)


# --- Ingestion & Email Endpoints ---
@app.get("/api/v1/ingestion/jobs", response_model=list[IngestionJob])
async def list_ingestion_jobs() -> list[IngestionJob]:
    return services.list_ingestion_jobs()


@app.post("/api/v1/ingestion/jobs", response_model=IngestionJob)
async def create_ingestion_job(req: IngestionJobCreateRequest) -> IngestionJob:
    return services.create_ingestion_job(source_path=req.source_path, job_type=req.job_type)


@app.post("/api/v1/ingestion/jobs/{job_id}/run", response_model=IngestionJob)
async def run_ingestion_job(job_id: str) -> IngestionJob:
    job = services.run_ingestion_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return job


@app.post("/api/v1/ingestion/email")
async def ingest_email(req: EmailIngestRequest) -> dict[str, Any]:
    tasks, events = services.ingest_email_text(req.email_text)
    return {"tasks": tasks, "events": events}


# --- Google Sync Endpoints ---
@app.get("/api/v1/sync/google/login")
async def login_google() -> dict[str, str]:
    url = services.start_guided_google_oauth()
    return {"status": "redirecting", "authorization_url": url}


@app.get("/api/v1/sync/google/callback")
async def callback_google(
    code: str = Query(..., min_length=1), state: str | None = Query(default=None)
) -> Response:
    try:
        services.exchange_google_oauth_code(code, state=state)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    html_content = """
    <!DOCTYPE html>
    <html>
        <head><title>Ascend - Google OAuth Success</title></head>
        <body style="background:#050907;color:#5dff86;font-family:monospace;padding:40px;">
            <h1>ASCEND // GOOGLE OAUTH SUCCESSFUL</h1>
            <p>Your Google account has been authenticated and linked to Ascend.</p>
            <p>OAuth tokens were exchanged successfully. You may return to Ascend and start sync.</p>
            <script>setTimeout(function(){ window.close(); }, 3000);</script>
        </body>
    </html>
    """
    return Response(content=html_content, media_type="text/html")


@app.post("/api/v1/sync/google/auth")
async def auth_google(req: GoogleAuthRequest) -> dict[str, str]:
    services.authenticate_google(req.access_token, req.refresh_token)
    return {"status": "authenticated"}


@app.get("/api/v1/sync/google/drive/catalog")
async def list_remote_google_drive_catalog() -> list[dict[str, Any]]:
    return services.list_remote_google_drive_catalog()


class AIChatRequest(BaseModel):
    prompt: str = Field(min_length=1)
    include_note_context: bool = False


class DriveFolderRequest(BaseModel):
    folder_name: str


@app.post("/api/v1/sync/google/drive/folder")
async def set_google_drive_folder(req: DriveFolderRequest) -> dict[str, str]:
    folder = services.set_google_drive_folder(req.folder_name)
    return {"status": "configured", "repository_folder": folder}


@app.post("/api/v1/notes/{note_id}/vim")
async def edit_note_in_vim(note_id: str) -> dict[str, Any]:
    success = services.edit_note_in_vim(note_id)
    return {"status": "opened" if success else "failed", "note_id": note_id}


@app.post("/api/v1/notes/{note_id}/obsidian")
async def open_note_in_obsidian(note_id: str) -> dict[str, str]:
    uri = services.open_note_in_obsidian(note_id)
    if not uri:
        raise HTTPException(status_code=404, detail="Note not found")
    return {"status": "opened", "obsidian_uri": uri}


# --- System Tools (bpytop, tmux, tldr, pet) ---
class SnippetCreateRequest(BaseModel):
    title: str
    command: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)


class SessionCreateRequest(BaseModel):
    name: str


@app.get("/api/v1/system/resources", response_model=SystemResources)
async def get_system_resources() -> SystemResources:
    return services.get_system_resources()


@app.get("/api/v1/system/sessions", response_model=list[TerminalSession])
async def list_terminal_sessions() -> list[TerminalSession]:
    return services.list_terminal_sessions()


@app.post("/api/v1/system/sessions", response_model=TerminalSession)
async def create_terminal_session(req: SessionCreateRequest) -> TerminalSession:
    return services.create_terminal_session(req.name)


@app.get("/api/v1/tldr", response_model=TLDRPage)
async def get_tldr(cmd: str = Query(..., min_length=1)) -> TLDRPage:
    return services.get_tldr(cmd)


@app.get("/api/v1/snippets", response_model=list[Snippet])
async def list_snippets() -> list[Snippet]:
    return services.list_snippets()


# --- Terminal tools: real sources, or 503 with {"status", "error"} (see extended_tools) ---
@app.exception_handler(ToolStateError)
async def tool_state_error(_request: Request, exc: ToolStateError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"status": exc.status, "error": exc.detail})


def _bad_input(exc: Exception) -> HTTPException:
    code = 404 if isinstance(exc, LookupError | FileNotFoundError) else 400
    return HTTPException(status_code=code, detail=str(exc))


class GrpcInspectRequest(BaseModel):
    endpoint: str
    plaintext: bool = True


class MediaPlayRequest(BaseModel):
    query: str | None = Field(default=None, description="Optional URI to open; else resume")


@app.get("/api/v1/space/telemetry", response_model=list[SpacecraftSignal])
def get_space_telemetry() -> list[SpacecraftSignal]:
    return services.get_deep_space_telemetry()


@app.get("/api/v1/network/scan", response_model=list[NetworkDevice])
def scan_network() -> list[NetworkDevice]:
    return services.scan_network()


@app.get("/api/v1/weather", response_model=WeatherReport)
async def get_weather(location: str = Query("Local")) -> WeatherReport:
    return services.get_weather(location)


@app.post("/api/v1/grpc/inspect", response_model=GrpcInspection)
def inspect_grpc_endpoint(req: GrpcInspectRequest) -> GrpcInspection:
    return services.inspect_grpc_endpoint(req.endpoint, plaintext=req.plaintext)


@app.get("/api/v1/rss/feeds", response_model=list[RSSFeed])
async def list_rss_feeds() -> list[RSSFeed]:
    return services.list_rss_feeds()


@app.get("/api/v1/rss/items", response_model=list[RSSItem])
async def get_rss_items(feed: str = Query("Ascend Microlith Release Notes")) -> list[RSSItem]:
    return services.get_rss_feed_items(feed)


@app.get("/api/v1/media/status", response_model=MediaPlayerStatus)
def get_media_status() -> MediaPlayerStatus:
    return services.get_media_status()


@app.post("/api/v1/media/play", response_model=MediaPlayerStatus)
def play_media_track(req: MediaPlayRequest) -> MediaPlayerStatus:
    return services.play_media_track(req.query)


class WatsonLogRequest(BaseModel):
    project: str
    minutes: int
    tags: list[str] = Field(default_factory=list)


class MathCalcRequest(BaseModel):
    expression: str


class BirdIdentifyRequest(BaseModel):
    audio_path: str


@app.post("/api/v1/timer/start", response_model=TimerStatus)
async def start_art_timer(minutes: int = 25, label: str = "study") -> TimerStatus:
    try:
        return services.start_art_timer(minutes, label)
    except ValueError as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/timer/status", response_model=TimerStatus)
async def get_timer_status() -> TimerStatus:
    status = services.get_timer_status()
    if status is None:
        raise HTTPException(status_code=404, detail="no timer started")
    return status


@app.post("/api/v1/watson/log", response_model=WatsonTimeEntry)
async def log_watson_time(req: WatsonLogRequest) -> WatsonTimeEntry:
    try:
        return services.log_watson_time(req.project, req.minutes, req.tags)
    except ValueError as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/watson/entries", response_model=list[WatsonTimeEntry])
async def list_watson_entries() -> list[WatsonTimeEntry]:
    return services.list_watson_entries()


@app.post("/api/v1/calc", response_model=MathCalculationResult)
def calculate_math(req: MathCalcRequest) -> MathCalculationResult:
    try:
        return services.calculate_math(req.expression)
    except ValueError as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/papis/bibliography", response_model=list[BibliographyDocument])
def list_papis_bibliography() -> list[BibliographyDocument]:
    return services.list_papis_bibliography()


@app.get("/api/v1/nasa/apod", response_model=NasaApod)
def get_nasa_apod() -> NasaApod:
    return services.get_nasa_apod()


@app.get("/api/v1/periodic/element", response_model=ChemicalElement)
def get_periodic_element(query: str = Query("Fe")) -> ChemicalElement:
    try:
        return services.get_periodic_element(query)
    except (LookupError, ValueError) as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/astro/sky", response_model=SkyView)
def get_astro_sky() -> SkyView:
    return services.get_astro_sky()


@app.post("/api/v1/bird/identify", response_model=SpeciesIdentification)
def identify_bird_audio(req: BirdIdentifyRequest) -> SpeciesIdentification:
    try:
        return services.identify_bird_audio(req.audio_path)
    except FileNotFoundError as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/visidata/inspect", response_model=VisidataSheetInfo)
def inspect_visidata_sheet(path: str = Query(..., min_length=1)) -> VisidataSheetInfo:
    try:
        return services.inspect_visidata_sheet(path)
    except (FileNotFoundError, ValueError) as exc:
        raise _bad_input(exc) from exc


@app.get("/api/v1/mandelbrot")
async def get_mandelbrot(
    w: int = Query(40, ge=1, le=240), h: int = Query(15, ge=1, le=120)
) -> dict[str, str]:
    return {"ascii_art": services.render_mandelbrot(w, h)}


@app.get("/api/v1/sparkline")
async def get_sparkline(values: str = Query("1,5,2,8,3,9,4")) -> dict[str, str]:
    try:
        nums = [float(v.strip()) for v in values.split(",") if v.strip()]
    except ValueError as exc:
        raise _bad_input(exc) from exc
    return {"sparkline": services.generate_sparkline(nums)}


@app.get("/api/v1/color/analyze", response_model=ColorAnalysis)
async def analyze_color(hex_code: str = Query("#5dff86")) -> ColorAnalysis:
    try:
        return services.analyze_color_hex(hex_code)
    except ValueError as exc:
        raise _bad_input(exc) from exc


@app.post("/api/v1/ai/chat")
async def local_ai_chat(req: AIChatRequest) -> dict[str, str]:
    try:
        return {"response": services.chat_local_ai(req.prompt, req.include_note_context)}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/setup/status", response_model=GuidedSetupStatus)
async def get_setup_status() -> GuidedSetupStatus:
    return services.get_guided_setup_status()


@app.get("/api/v1/sync/status")
async def get_sync_status() -> dict[str, object]:
    health = services.get_health()
    conflicts = services.get_sync_conflicts()
    return {"adapters": health.adapters, "conflict_count": len(conflicts)}


@app.post("/api/v1/sync/reconcile", response_model=ReconciliationPlan)
async def reconcile_sync(dry_run: bool = True) -> ReconciliationPlan:
    try:
        return services.sync_google_drive(dry_run=dry_run)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/sync/conflicts", response_model=list[SyncConflict])
async def get_sync_conflicts() -> list[SyncConflict]:
    return services.get_sync_conflicts()
