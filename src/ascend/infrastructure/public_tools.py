"""Network-backed terminal tools: NASA DSN Now, NASA APOD, PubChem periodic table,
wttr.in ASCII weather, a plain-text page fetcher, and a skyfield sky view.

Sources reuse OpenDataService's disk cache and HTTP client, so tests inject an
``httpx.MockTransport`` the same way. A failing source yields ToolStateError (or the
cache's ``{"status": "error"}``), never invented values.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from typing import Any

import httpx

from ascend.config import Settings
from ascend.domain.models import (
    ChemicalElement,
    NasaApod,
    SkyBody,
    SkyView,
    SpacecraftSignal,
)
from ascend.infrastructure.extended_tools import ToolStateError
from ascend.infrastructure.open_data import DAY, HOUR, OpenDataService

SKY_BODIES = (
    ("Sun", "sun"),
    ("Moon", "moon"),
    ("Mercury", "mercury"),
    ("Venus", "venus"),
    ("Mars", "mars"),
    ("Jupiter", "jupiter barycenter"),
    ("Saturn", "saturn barycenter"),
    ("Uranus", "uranus barycenter"),
    ("Neptune", "neptune barycenter"),
)


def _ok(data: dict[str, Any]) -> dict[str, Any]:
    """Turn a cache result into data or a ToolStateError."""
    if data.get("status") != "ok":
        raise ToolStateError(data.get("status") or "error", data.get("error", "unavailable"))
    return data


class PublicTools:
    def __init__(self, settings: Settings, open_data: OpenDataService):
        self.settings = settings
        self.open_data = open_data

    @property
    def client(self) -> httpx.Client:
        return self.open_data.client

    def _text(self, url: str, **kwargs: Any) -> str:
        response = self.client.get(url, **kwargs)
        response.raise_for_status()
        return response.text

    # --- NASA Deep Space Network ---

    def deep_space(self) -> list[SpacecraftSignal]:
        names = self.open_data.cached("dsn-config", 7 * DAY, self._fetch_dsn_config)
        friendly = names.get("spacecraft", {}) if names.get("status") == "ok" else {}

        def fetch() -> dict[str, Any]:
            return {"status": "ok", "signals": parse_dsn(self._text(self.settings.dsn_url))}

        data = _ok(self.open_data.cached("dsn", 30, fetch))
        signals = []
        for row in data["signals"]:
            row = dict(row)
            row["spacecraft"] = friendly.get(row["spacecraft_code"].lower(), row["spacecraft"])
            signals.append(SpacecraftSignal.model_validate(row))
        return signals

    def _fetch_dsn_config(self) -> dict[str, Any]:
        root = ET.fromstring(self._text(self.settings.dsn_config_url))
        spacecraft = {
            sc.get("name", "").lower(): sc.get("friendlyName", "")
            for sc in root.iter("spacecraft")
            if sc.get("name") and sc.get("friendlyName")
        }
        return {"status": "ok", "spacecraft": spacecraft}

    # --- NASA APOD ---

    def apod(self) -> NasaApod:
        def fetch() -> dict[str, Any]:
            response = self.client.get(
                self.settings.nasa_apod_url, params={"api_key": self.settings.nasa_api_key}
            )
            if response.status_code == 429:
                raise RuntimeError("NASA API rate limit hit; set ASCEND_NASA_API_KEY")
            response.raise_for_status()
            return {"status": "ok", **response.json()}

        data = _ok(self.open_data.cached(f"apod-{date.today().isoformat()}", 6 * HOUR, fetch))
        return NasaApod(
            title=data["title"],
            date=data["date"],
            explanation=data.get("explanation", ""),
            url=data.get("url", ""),
            media_type=data.get("media_type", "image"),
            hdurl=data.get("hdurl"),
            copyright=(data.get("copyright") or "").strip() or None,
        )

    # --- PubChem periodic table ---

    def element(self, query: str) -> ChemicalElement:
        def fetch() -> dict[str, Any]:
            response = self.client.get(self.settings.periodic_table_url)
            response.raise_for_status()
            table = response.json()["Table"]
            return {
                "status": "ok",
                "columns": table["Columns"]["Column"],
                "rows": [row["Cell"] for row in table["Row"]],
            }

        data = _ok(self.open_data.cached("periodic-table", 30 * DAY, fetch))
        return find_element(data["columns"], data["rows"], query)

    # --- wttr.in ---

    def ascii_weather(self) -> str:
        loc = self.open_data.location()
        if not loc:
            raise ToolStateError("unconfigured", "no location reported yet")
        lat, lon = loc["lat"], loc["lon"]

        def fetch() -> dict[str, Any]:
            # wttr.in only serves plain text to known CLI clients; httpx is one of them.
            response = self.client.get(
                f"{self.settings.wttr_url.rstrip('/')}/{lat},{lon}?0QT",
                headers={"User-Agent": f"python-httpx/{httpx.__version__} ascend-personal/0.1"},
            )
            response.raise_for_status()
            if "html" in response.headers.get("content-type", ""):
                raise RuntimeError("wttr.in returned HTML instead of text")
            return {"status": "ok", "text": response.text.rstrip()}

        place = loc.get("name") or f"{lat}, {lon}"
        text = _ok(self.open_data.cached(f"wttr-{lat}-{lon}", HOUR, fetch))["text"]
        return f"{place}\n{text}"

    # --- hget: page to plain text ---

    def fetch_text(self, url: str) -> str:
        if not re.match(r"^https?://", url):
            raise ValueError("only http:// and https:// URLs are supported")
        limit = self.settings.hget_max_bytes
        try:
            with self.client.stream("GET", url) as response:
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > limit:
                        body = body[:limit]
                        break
                encoding = response.encoding or "utf-8"
        except httpx.HTTPStatusError as exc:
            raise ToolStateError("error", f"HTTP {exc.response.status_code} for {url}") from exc
        except httpx.HTTPError as exc:
            raise ToolStateError("offline", f"{type(exc).__name__}: {exc}") from exc
        text = body.decode(encoding, errors="replace")
        if "html" in content_type:
            return html_to_text(text)
        if content_type.startswith("text/") or "json" in content_type or not content_type:
            return text
        raise ToolStateError("error", f"not a text page ({content_type})")

    # --- sky (skyfield) ---

    def sky(self, when: datetime | None = None) -> SkyView:
        loc = self.open_data.location()
        if not loc:
            raise ToolStateError("unconfigured", "no location reported yet")
        from skyfield import almanac  # type: ignore[import-untyped]
        from skyfield.api import Loader, wgs84  # type: ignore[import-untyped]

        loader = Loader(str(self.settings.home / "skyfield"), verbose=False)
        try:
            eph = loader(self.settings.skyfield_ephemeris)
        except Exception as exc:
            raise ToolStateError(
                "offline", f"ephemeris {self.settings.skyfield_ephemeris} unavailable: {exc}"
            ) from exc
        ts = loader.timescale(builtin=True)
        observed = when or datetime.now(UTC)
        t = ts.from_datetime(observed)
        observer = (eph["earth"] + wgs84.latlon(loc["lat"], loc["lon"])).at(t)
        bodies = []
        for label, key in SKY_BODIES:
            alt, az, distance = observer.observe(eph[key]).apparent().altaz()
            bodies.append(
                SkyBody(
                    name=label,
                    altitude_deg=round(alt.degrees, 2),
                    azimuth_deg=round(az.degrees, 2),
                    distance_au=round(distance.au, 6),
                    above_horizon=alt.degrees > 0,
                )
            )
        phase = float(almanac.moon_phase(eph, t).degrees)
        lit = float(almanac.fraction_illuminated(eph, "moon", t)) * 100
        return SkyView(
            place=loc.get("name") or "",
            latitude=loc["lat"],
            longitude=loc["lon"],
            observed_at=observed,
            bodies=bodies,
            moon_phase_deg=round(phase, 1),
            moon_illumination_pct=round(lit, 1),
            moon_phase_name=moon_phase_name(phase),
        )


def moon_phase_name(degrees: float) -> str:
    """Name for the Moon's ecliptic elongation from the Sun (0 new, 180 full)."""
    d = degrees % 360
    for centre, name in ((0, "new"), (90, "first quarter"), (180, "full"), (270, "last quarter")):
        if min(abs(d - centre), 360 - abs(d - centre)) <= 7:
            return name
    if d < 90:
        return "waxing crescent"
    if d < 180:
        return "waxing gibbous"
    if d < 270:
        return "waning gibbous"
    return "waning crescent"


def _positive(value: str | None) -> float | None:
    try:
        number = float(value) if value not in (None, "", "none") else None
    except ValueError:
        return None
    return number if number is not None and number > 0 else None


def _ghz(value: str | None) -> float | None:
    """DSN frequencies come in Hz (downlink) or MHz (uplink); normalise to GHz."""
    number = _positive(value)
    if number is None:
        return None
    return round(number / 1e9 if number > 1e6 else number / 1e3, 6)


def parse_dsn(xml_text: str) -> list[dict[str, Any]]:
    """One row per spacecraft per dish from DSN Now's dsn.xml."""
    root = ET.fromstring(xml_text)
    rows: list[dict[str, Any]] = []
    station = ""
    for node in root:
        if node.tag == "station":
            station = node.get("friendlyName") or node.get("name") or ""
            continue
        if node.tag == "dish":
            rows.extend(_parse_dish(node, station))
    return rows


def _parse_dish(dish: ET.Element, station: str) -> list[dict[str, Any]]:
    by_craft: dict[str, dict[str, Any]] = {}
    for signal in dish:
        code = signal.get("spacecraft") or signal.get("name") or ""
        if not code or code.upper() == "DSN":  # DSN = dish in maintenance/testing
            continue
        if signal.tag not in ("downSignal", "upSignal", "target"):
            continue
        if signal.tag != "target" and signal.get("active") != "true":
            continue
        r = by_craft.setdefault(
            code,
            {
                "spacecraft": code,
                "spacecraft_code": code,
                "dish": dish.get("name", ""),
                "station": station,
                "activity": dish.get("activity", ""),
            },
        )
        if signal.tag == "downSignal":
            r["down_freq_ghz"] = _ghz(signal.get("frequency"))
            r["down_band"] = signal.get("band") or None
            rate = _positive(signal.get("dataRate"))
            r["data_rate_kbps"] = round(rate / 1000, 3) if rate else None
        elif signal.tag == "upSignal":
            r["up_freq_ghz"] = _ghz(signal.get("frequency"))
            r["up_band"] = signal.get("band") or None
        else:
            r["range_km"] = _positive(signal.get("downlegRange")) or _positive(
                signal.get("uplegRange")
            )
            r["rtlt_s"] = _positive(signal.get("rtlt"))
    return list(by_craft.values())


def _number(value: str) -> float:
    match = re.search(r"[\d.]+", value or "")
    if not match:
        raise ValueError(f"not a number: {value!r}")
    return float(match.group(0))


def find_element(columns: list[str], rows: list[list[str]], query: str) -> ChemicalElement:
    q = query.strip().lower()
    if not q:
        raise ValueError("element query is empty")
    idx = {name: i for i, name in enumerate(columns)}
    for cells in rows:

        def cell(name: str, cells: list[str] = cells) -> str:
            return cells[idx[name]] if name in idx and idx[name] < len(cells) else ""

        if q in (cell("AtomicNumber"), cell("Symbol").lower(), cell("Name").lower()):
            return ChemicalElement(
                number=int(cell("AtomicNumber")),
                symbol=cell("Symbol"),
                name=cell("Name"),
                mass=_number(cell("AtomicWeight")),
                category=cell("GroupBlock"),
                electron_configuration=cell("ElectronConfiguration") or None,
                standard_state=cell("StandardState") or None,
                year_discovered=cell("YearDiscovered") or None,
            )
    raise LookupError(f"no element matches '{query}'")


class _TextExtractor(HTMLParser):
    SKIP = frozenset({"script", "style", "noscript", "template", "svg", "head"})
    BLOCK = frozenset(
        {"p", "div", "br", "li", "tr", "section", "article", "header", "footer", "pre",
         "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "hr", "title"}
    )  # fmt: skip

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parts.append("#" * int(tag[1]) + " ")
        elif tag == "li":
            self.parts.append("• ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if not self.skip_depth:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    lines = [line.strip() for line in "".join(parser.parts).splitlines()]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    title = parser.title.strip()
    return f"{title}\n{'=' * len(title)}\n\n{body}" if title else body
