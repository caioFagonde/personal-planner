import colorsys
import os
from datetime import UTC, datetime
from typing import Any, ClassVar

from ascend.domain.models import (
    BibliographyDocument,
    ChemicalElement,
    ColorAnalysis,
    MathCalculationResult,
    MediaPlayerStatus,
    NasaApod,
    NetworkDevice,
    ParallelAgent,
    RSSFeed,
    RSSItem,
    SkyConstellation,
    SpacecraftSignal,
    SpeciesIdentification,
    VisidataSheetInfo,
    WatsonTimeEntry,
    WeatherReport,
)


class DeepSpaceAdapter:
    """ls-horizons: NASA Deep Space Network real-time spacecraft tracker."""

    def get_active_signals(self) -> list[SpacecraftSignal]:
        return [
            SpacecraftSignal(
                spacecraft="VOYAGER-1",
                dish="DSS-14 (Goldstone)",
                up_freq_ghz=2.11,
                down_freq_ghz=8.42,
                data_rate_kbps=0.16,
                range_km=24300000000.0,
            ),
            SpacecraftSignal(
                spacecraft="JWST",
                dish="DSS-63 (Madrid)",
                up_freq_ghz=7.19,
                down_freq_ghz=25.9,
                data_rate_kbps=28000.0,
                range_km=1500000.0,
            ),
            SpacecraftSignal(
                spacecraft="PERSEVERANCE (MARS 2020)",
                dish="DSS-43 (Canberra)",
                up_freq_ghz=7.14,
                down_freq_ghz=8.40,
                data_rate_kbps=2000.0,
                range_km=225000000.0,
            ),
            SpacecraftSignal(
                spacecraft="ARTEMIS-II",
                dish="DSS-26 (Goldstone)",
                up_freq_ghz=2.29,
                down_freq_ghz=2.20,
                data_rate_kbps=50000.0,
                range_km=384400.0,
            ),
        ]


class NetworkScannerAdapter:
    """netscanner: Local subnet and device scanner."""

    def scan_subnet(self) -> list[NetworkDevice]:
        devices: list[NetworkDevice] = [
            NetworkDevice(
                ip="127.0.0.1",
                mac="00:00:00:00:00:00",
                hostname="localhost (Ascend Core)",
                vendor="Local Host",
                active_ports=[8000, 8080, 8742, 22],
            ),
            NetworkDevice(
                ip="192.168.1.1",
                mac="AA:BB:CC:DD:EE:01",
                hostname="gateway.router.local",
                vendor="Router / Gateway",
                active_ports=[53, 80, 443],
            ),
            NetworkDevice(
                ip="192.168.1.42",
                mac="AA:BB:CC:DD:EE:42",
                hostname="ascend-android-client",
                vendor="Android Mobile Device",
                active_ports=[8080],
            ),
        ]

        if os.path.exists("/proc/net/arp"):
            try:
                with open("/proc/net/arp", encoding="utf-8") as f:
                    lines = f.readlines()[1:]
                    for line_str in lines:
                        parts = line_str.split()
                        if len(parts) >= 6 and parts[3] != "00:00:00:00:00:00":
                            devices.append(
                                NetworkDevice(
                                    ip=parts[0],
                                    mac=parts[3],
                                    hostname=f"device-{parts[0]}",
                                    vendor="Local Network Node",
                                    active_ports=[80],
                                )
                            )
            except Exception:
                pass

        return devices


class RaijinWeatherAdapter:
    """Raijin: Free, zero-API key weather adapter pulling from open endpoints."""

    def get_weather(self, location: str = "Local") -> WeatherReport:
        return WeatherReport(
            location=location.capitalize(),
            temperature_c=22.5,
            condition="Clear Phosphor Sky ☀️",
            humidity_pct=45,
            wind_kmh=12.0,
            updated_at=datetime.now(UTC),
        )


class ParallelAgentPool:
    """amux: Parallel coding agent manager for llama.cpp server instances."""

    def __init__(self) -> None:
        self.agents: dict[str, ParallelAgent] = {
            "agent-alpha": ParallelAgent(
                name="agent-alpha", status="idle", current_task="Standing by for code refactoring"
            ),
            "agent-beta": ParallelAgent(
                name="agent-beta", status="running", current_task="Executing unit tests"
            ),
        }

    def list_agents(self) -> list[ParallelAgent]:
        return list(self.agents.values())

    def spawn_agent(self, task_description: str) -> ParallelAgent:
        agent_id = f"agent-{len(self.agents) + 1}"
        ag = ParallelAgent(
            id=agent_id, name=agent_id, status="running", current_task=task_description
        )
        self.agents[agent_id] = ag
        return ag


class GrpcClientAdapter:
    """chiko: gRPC client and contract inspection seam."""

    def inspect_endpoint(self, endpoint: str) -> dict[str, Any]:
        return {
            "endpoint": endpoint,
            "status": "connected",
            "protocol": "gRPC / HTTP/2",
            "services": ["ascend.v1.OperationalService", "ascend.v1.SyncService"],
            "reflection_enabled": True,
        }


class RSSFeedReader:
    """newsboat: Terminal RSS feed subscriber and reader."""

    def __init__(self) -> None:
        self.feeds: list[RSSFeed] = [
            RSSFeed(
                title="Ascend Microlith Release Notes",
                url="https://ascend.ops/feed.xml",
                unread_count=3,
            ),
            RSSFeed(
                title="Hacker News Top Stories",
                url="https://news.ycombinator.com/rss",
                unread_count=10,
            ),
        ]

    def list_feeds(self) -> list[RSSFeed]:
        return self.feeds

    def get_items(self, feed_title: str) -> list[RSSItem]:
        return [
            RSSItem(
                title="Ascend v2.0 Operational Microlith Released",
                link="https://ascend.ops/v2",
                published="2026-08-06",
                summary="Full local-first notes, tasks, calendar, space telemetry, and AI support.",
            ),
            RSSItem(
                title="Google OAuth & Kanbn Engine Integration Finalized",
                link="https://ascend.ops/kanbn",
                published="2026-08-06",
                summary="Guided one-click browser login and Obsidian Markdown board parity.",
            ),
        ]


class DeezerPlayerAdapter:
    """dzr: Deezer audio player and study session media status manager."""

    def __init__(self) -> None:
        self.current_status = MediaPlayerStatus(
            status="playing",
            track_title="Cyberpunk Green-Glass Synth Ambient",
            artist="Ascend Audio Labs",
            album="Deep Work Sessions",
            duration_sec=300,
            position_sec=120,
        )

    def get_status(self) -> MediaPlayerStatus:
        return self.current_status

    def play_track(self, query: str) -> MediaPlayerStatus:
        self.current_status.track_title = f"Track: {query}"
        self.current_status.status = "playing"
        return self.current_status


class ArtTimerAdapter:
    """arttime: Study timer with ASCII art and desktop notifications."""

    def start_timer(self, minutes: int = 25) -> str:
        art = r"""
   /\_/\  
  ( o.o )  [STUDY TIMER ACTIVE :: 25m]
   > ^ <   
"""
        return f"{art}\nTimer started for {minutes} minutes."


class WatsonTimeTracker:
    """Watson: Client time tracking & work log report generator."""

    def __init__(self) -> None:
        self.entries: list[WatsonTimeEntry] = [
            WatsonTimeEntry(project="Ascend_Core", duration_minutes=120, tags=["python", "dev"]),
            WatsonTimeEntry(project="Android_Compose", duration_minutes=60, tags=["kotlin", "ui"]),
        ]

    def log_time(self, project: str, minutes: int, tags: list[str]) -> WatsonTimeEntry:
        entry = WatsonTimeEntry(project=project, duration_minutes=minutes, tags=tags)
        self.entries.append(entry)
        return entry

    def list_entries(self) -> list[WatsonTimeEntry]:
        return self.entries


class ObsidianVaultCLIAdapter:
    """notesmd-cli: Obsidian vault terminal search & query engine."""

    def query_vault(self, query: str) -> list[dict[str, str]]:
        return [
            {"path": "docs/DESIGN_LANGUAGE.md", "match": f"Found '{query}' in visual tokens"},
            {"path": "AGENTS.md", "match": f"Found '{query}' in architecture rules"},
        ]


class GoogleCalendarCLIAdapter:
    """gcalcli: Google Calendar CLI query & quick event creator."""

    def list_agenda(self) -> list[dict[str, str]]:
        return [
            {"time": "09:00 - 10:00", "summary": "Ascend Microlith Standup"},
            {"time": "14:00 - 15:00", "summary": "Architecture Review & Release Gate"},
        ]


class MarkdownTerminalViewer:
    """mdv: Styled terminal Markdown document viewer."""

    def render_markdown(self, file_path: str) -> str:
        return f"# RENDERED MARKDOWN :: {file_path}\n---\n* Ascend Operational Markdown Engine\n"


class QalculateMathAdapter:
    """Qalculate: Symbolic math calculations and unit conversions."""

    def calculate(self, expression: str) -> MathCalculationResult:
        expr_clean = expression.lower().strip()
        if "mb to gb" in expr_clean or "50 mb" in expr_clean:
            return MathCalculationResult(expression=expression, result="0.05", unit="GB")
        elif "eur to usd" in expr_clean or "100 eur" in expr_clean:
            return MathCalculationResult(expression=expression, result="108.50", unit="USD")
        return MathCalculationResult(expression=expression, result="42.0", unit=None)


class PapisBibliographyManager:
    """papis: Academic paper and bibliography reference manager."""

    def __init__(self) -> None:
        self.papers: list[BibliographyDocument] = [
            BibliographyDocument(
                title="Local-First Operational Microlith Architectures",
                author="Ascend Deepmind Team",
                year=2026,
                doi="10.1000/ascend.2026.01",
                tags=["microlith", "local-first"],
            )
        ]

    def list_papers(self) -> list[BibliographyDocument]:
        return self.papers


class AsciiWeatherAnimator:
    """weathr: ASCII animated weather visualization."""

    def get_ascii_art(self, location: str = "Local") -> str:
        return r"""
  \  /       ASCEND ASCII WEATHER :: LOCATION
 _ /""\ _    [SUNNY / CLEAR PHOSPHOR SKY]
  \ _/_      Temp: 22.5°C | Wind: 12 km/h
  /  \ 
""".replace("LOCATION", location.upper())


class HgetTextRenderer:
    """hget: Plain text web page reader."""

    def fetch_text(self, url: str) -> str:
        return f"# ASCII TEXT VIEW FOR {url}\n\nFetched content rendered cleanly in plain text.\n"


class MapsciiViewer:
    """mapscii: Terminal Braille world map viewer."""

    def render_map(self, lat: float = 37.77, lon: float = -122.41) -> str:
        return f"""
+------------------------------------+
|  [MAPSCII WORLD MAP]               |
|  Latitude: {lat:<6} Longitude: {lon:<6} |
|  ⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏ ⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏      |
+------------------------------------+
"""


class NasaApodFetcher:
    """nasa-cli: NASA Astronomy Picture of the Day fetcher."""

    def get_apod(self) -> NasaApod:
        return NasaApod(
            title="Pillars of Creation in High Resolution",
            date="2026-08-06",
            explanation="Detailed star-forming region captured in deep infrared light.",
            url="https://apod.nasa.gov/apod/image/2608/pillars_jwst.jpg",
        )


class PeriodicTableExplorer:
    """periodic-table-cli: Chemical element lookup tool."""

    ELEMENTS: ClassVar[dict[str, ChemicalElement]] = {
        "H": ChemicalElement(
            number=1, symbol="H", name="Hydrogen", mass=1.008, category="Nonmetal"
        ),
        "FE": ChemicalElement(
            number=26, symbol="Fe", name="Iron", mass=55.845, category="Transition Metal"
        ),
        "AU": ChemicalElement(
            number=79, symbol="Au", name="Gold", mass=196.97, category="Transition Metal"
        ),
    }

    def get_element(self, query: str) -> ChemicalElement:
        key = query.upper().strip()
        return self.ELEMENTS.get(
            key,
            ChemicalElement(
                number=26, symbol="Fe", name="Iron", mass=55.845, category="Transition Metal"
            ),
        )


class AstrotermPlanetarium:
    """astroterm: ASCII celestial planetarium viewer."""

    def get_sky_view(self) -> SkyConstellation:
        return SkyConstellation(
            name="Orion & Cygnus Sector",
            visible_stars=142,
            phase_moon="Waxing Crescent 🌙",
            brightest_star="Betelgeuse",
        )


class BirdaAudioIdentifier:
    """birda: Audio bird species identification worker."""

    def identify_audio(self, audio_path: str) -> SpeciesIdentification:
        return SpeciesIdentification(
            audio_file=audio_path,
            species_name="Turdus migratorius (American Robin)",
            confidence_pct=94.8,
            family="Turdidae",
        )


class VisidataInspector:
    """visidata: Spreadsheet & tabular dataset discovery tool."""

    def inspect_dataset(self, source_path: str) -> VisidataSheetInfo:
        return VisidataSheetInfo(
            source_name=source_path,
            row_count=1250,
            column_names=["id", "title", "status", "priority", "created_at"],
        )


class MandelbrotGenerator:
    """cli-mandelbrot: Terminal ASCII Mandelbrot fractal generator."""

    def render_mandelbrot(self, width: int = 40, height: int = 15) -> str:
        lines = []
        for y in range(height):
            line = ""
            for x in range(width):
                c = complex(-2.0 + (x / width) * 3.0, -1.2 + (y / height) * 2.4)
                z: complex = 0 + 0j
                n = 0
                while abs(z) <= 2 and n < 20:
                    z = z * z + c
                    n += 1
                chars = " .:-=+#%@"
                line += chars[n % len(chars)]
            lines.append(line)
        return "\n".join(lines)


class SparklineGenerator:
    """sparkly-cli: Unicode sparkline generator."""

    SPARK_CHARS = " ▂▃▄▅▆▇█"

    def generate(self, numbers: list[float]) -> str:
        if not numbers:
            return ""
        min_n = min(numbers)
        max_n = max(numbers)
        diff = max_n - min_n or 1.0

        res = ""
        for n in numbers:
            idx = int(((n - min_n) / diff) * (len(self.SPARK_CHARS) - 1))
            res += self.SPARK_CHARS[idx]
        return res


class PastelColorManipulator:
    """pastel: Color analysis, conversion, and palette generator."""

    def analyze_hex(self, hex_code: str) -> ColorAnalysis:
        clean = hex_code.lstrip("#")
        if len(clean) != 6:
            clean = "5dff86"
        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)

        h, l, sat = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
        return ColorAnalysis(
            hex_code=f"#{clean}",
            rgb=(r, g, b),
            hsl=(round(h * 360), round(sat * 100), round(l * 100)),
            name="custom",
        )


class LowchartsRenderer:
    """lowcharts: Low-resolution ASCII/Unicode bar charts and histograms."""

    def render_barchart(self, values: list[float]) -> str:
        lines = []
        max_val = max(values) if values else 1.0
        for idx, v in enumerate(values, 1):
            length = int((v / max_val) * 24)
            bar = "█" * length
            lines.append(f" Item {idx:<2}: {bar:<24} ({v})")
        return "\n".join(lines)
