"""Real public data sources (no API keys): weather, air quality, holidays, FX, RSS.

Location is whatever a client last reported (the phone sends its position on each
refresh; a machine can fall back to IP geolocation). Every source is cached on disk
with its own lifetime, and a failing source returns {"status": "error", ...} rather
than invented data.
"""

from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from ascend.config import Settings

USER_AGENT = "ascend-personal/0.1 (personal assistant; single user)"
HOUR = 3600
DAY = 24 * HOUR

# WMO weather interpretation codes (Open-Meteo `weather_code`)
WMO = {
    0: "clear",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "fog",
    48: "rime fog",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    56: "freezing drizzle",
    57: "freezing drizzle",
    61: "light rain",
    63: "rain",
    65: "heavy rain",
    66: "freezing rain",
    67: "freezing rain",
    71: "light snow",
    73: "snow",
    75: "heavy snow",
    77: "snow grains",
    80: "rain showers",
    81: "rain showers",
    82: "violent showers",
    85: "snow showers",
    86: "snow showers",
    95: "thunderstorm",
    96: "thunderstorm, hail",
    99: "thunderstorm, hail",
}

DEFAULT_FEEDS = [
    "https://www.nasa.gov/news-release/feed/",
    "https://spacenews.com/feed/",
    "https://hnrss.org/frontpage?points=200",
]


class OpenDataService:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.dir = settings.home / "open_data"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.client = client or httpx.Client(
            timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )

    # --- cache ---

    def _cached(self, key: str, ttl: int, fetch: Any) -> dict[str, Any]:
        path = self.dir / f"{key}.json"
        if path.exists():
            cached = json.loads(path.read_text())
            if time.time() - cached["fetched"] < ttl:
                return cached["data"]
        try:
            data = fetch()
        except Exception as exc:
            if path.exists():  # stale but real beats nothing; mark it as such
                stale = json.loads(path.read_text())["data"]
                return {**stale, "stale": True, "error": str(exc)}
            return {"status": "error", "error": str(exc)}
        path.write_text(json.dumps({"fetched": time.time(), "data": data}))
        return data

    def cached(self, key: str, ttl: int, fetch: Any) -> dict[str, Any]:
        """Public entry to the per-source disk cache (used by public_tools)."""
        return self._cached(key, ttl, fetch)

    def _get(self, url: str, **params: Any) -> Any:
        response = self.client.get(url, params=params)
        response.raise_for_status()
        return response.json()

    # --- location ---

    @property
    def _location_path(self) -> Path:
        return self.dir / "location.json"

    def location(self) -> dict[str, Any] | None:
        if not self._location_path.exists():
            return None
        return json.loads(self._location_path.read_text())

    def set_location(self, lat: float, lon: float, source: str) -> dict[str, Any]:
        place: dict[str, Any] = {}
        try:
            geo = self._get(
                self.settings.reverse_geocode_url, lat=lat, lon=lon, format="jsonv2", zoom=10
            )
            address = geo.get("address", {})
            place = {
                "name": address.get("city")
                or address.get("town")
                or address.get("village")
                or address.get("municipality")
                or geo.get("name", ""),
                "region": address.get("state", ""),
                "country_code": address.get("country_code", "").upper(),
            }
        except Exception:
            place = {"name": f"{lat:.2f}, {lon:.2f}", "region": "", "country_code": ""}
        previous = self.location() or {}
        location = {
            "lat": round(lat, 3),
            "lon": round(lon, 3),
            "source": source,
            "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            **place,
        }
        self._location_path.write_text(json.dumps(location))
        if (previous.get("lat"), previous.get("lon")) != (location["lat"], location["lon"]):
            for key in ("weather", "air"):  # moved: old forecasts no longer apply
                (self.dir / f"{key}.json").unlink(missing_ok=True)
        return location

    def locate_by_ip(self) -> dict[str, Any]:
        data = self._get(self.settings.ip_geolocation_url)
        if not data.get("success", True):
            raise RuntimeError(data.get("message", "IP geolocation failed"))
        return self.set_location(float(data["latitude"]), float(data["longitude"]), "ip")

    # --- sources ---

    def weather(self) -> dict[str, Any]:
        loc = self.location()
        if not loc:
            return {"status": "unconfigured", "error": "no location reported yet"}

        def fetch() -> dict[str, Any]:
            data = self._get(
                self.settings.open_meteo_url,
                latitude=loc["lat"],
                longitude=loc["lon"],
                timezone="auto",
                forecast_days=2,
                current="temperature_2m,apparent_temperature,relative_humidity_2m,"
                "weather_code,wind_speed_10m,precipitation",
                hourly="temperature_2m,precipitation_probability,weather_code,uv_index",
                daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                "sunrise,sunset,uv_index_max,weather_code",
            )
            cur, daily, hourly = data["current"], data["daily"], data["hourly"]
            now_hour = cur["time"][:13]
            start = next((i for i, t in enumerate(hourly["time"]) if t[:13] >= now_hour), 0)
            return {
                "status": "ok",
                "place": loc.get("name", ""),
                "now": {
                    "temp_c": cur["temperature_2m"],
                    "feels_c": cur["apparent_temperature"],
                    "humidity": cur["relative_humidity_2m"],
                    "wind_kmh": cur["wind_speed_10m"],
                    "condition": WMO.get(cur["weather_code"], str(cur["weather_code"])),
                },
                "today": {
                    "max_c": daily["temperature_2m_max"][0],
                    "min_c": daily["temperature_2m_min"][0],
                    "rain_pct": daily["precipitation_probability_max"][0],
                    "uv_max": daily["uv_index_max"][0],
                    "sunrise": daily["sunrise"][0][11:],
                    "sunset": daily["sunset"][0][11:],
                    "condition": WMO.get(daily["weather_code"][0], ""),
                },
                "hours": [
                    {
                        "time": hourly["time"][i][11:16],
                        "temp_c": hourly["temperature_2m"][i],
                        "rain_pct": hourly["precipitation_probability"][i],
                        "condition": WMO.get(hourly["weather_code"][i], ""),
                    }
                    for i in range(start, min(start + 18, len(hourly["time"])))
                ],
            }

        return self._cached("weather", HOUR, fetch)

    def air_quality(self) -> dict[str, Any]:
        loc = self.location()
        if not loc:
            return {"status": "unconfigured", "error": "no location reported yet"}

        def fetch() -> dict[str, Any]:
            data = self._get(
                self.settings.air_quality_url,
                latitude=loc["lat"],
                longitude=loc["lon"],
                current="us_aqi,pm2_5,pm10",
            )
            aqi = data["current"]["us_aqi"]
            band = next(
                label
                for limit, label in (
                    (50, "good"),
                    (100, "moderate"),
                    (150, "sensitive"),
                    (200, "unhealthy"),
                    (300, "very unhealthy"),
                    (10**6, "hazardous"),
                )
                if aqi is None or aqi <= limit
            )
            return {"status": "ok", "us_aqi": aqi, "band": band, "pm2_5": data["current"]["pm2_5"]}

        return self._cached("air", HOUR, fetch)

    def holidays(self, year: int | None = None) -> dict[str, Any]:
        loc = self.location() or {}
        country = loc.get("country_code") or "BR"
        year = year or date.today().year

        def fetch() -> dict[str, Any]:
            rows = self._get(f"{self.settings.holidays_url}/{year}/{country}")
            return {
                "status": "ok",
                "country": country,
                "holidays": [
                    {"date": r["date"], "name": r["localName"], "national": r.get("global", True)}
                    for r in rows
                ],
            }

        return self._cached(f"holidays-{country}-{year}", 7 * DAY, fetch)

    def holiday_on(self, day: date) -> str | None:
        data = self.holidays(day.year)
        for row in data.get("holidays", []):
            if row["date"] == day.isoformat() and row["national"]:
                return str(row["name"])
        return None

    def fx(self) -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            data = self._get(
                self.settings.fx_url,
                **{"from": self.settings.fx_base, "to": self.settings.fx_symbols},
            )
            # express as "1 USD = x BRL", which is how people read it
            rates = {cur: round(1 / rate, 4) for cur, rate in data["rates"].items() if rate}
            return {"status": "ok", "base": data["base"], "date": data["date"], "per_unit": rates}

        return self._cached("fx", 6 * HOUR, fetch)

    # --- RSS ---

    @property
    def feeds_path(self) -> Path:
        return self.settings.config_home / "feeds.txt"

    def feeds(self) -> list[str]:
        if not self.feeds_path.exists():
            self.feeds_path.write_text(
                "# One RSS/Atom URL per line. Lines starting with # are ignored.\n"
                + "\n".join(DEFAULT_FEEDS)
                + "\n"
            )
        lines = self.feeds_path.read_text().splitlines()
        return [line.strip() for line in lines if line.strip() and not line.startswith("#")]

    def headlines(self, per_feed: int = 5) -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            feeds = []
            for url in self.feeds():
                try:
                    response = self.client.get(url)
                    response.raise_for_status()
                    feeds.append(_parse_feed(url, response.text, per_feed))
                except Exception as exc:
                    feeds.append(
                        {
                            "url": url,
                            "title": url,
                            "status": "error",
                            "error": str(exc),
                            "items": [],
                        }
                    )
            return {"status": "ok", "feeds": feeds}

        return self._cached("headlines", HOUR, fetch)

    def brief(self) -> dict[str, Any]:
        today = date.today()
        return {
            "location": self.location(),
            "weather": self.weather(),
            "air": self.air_quality(),
            "holiday_today": self.holiday_on(today),
            "fx": self.fx(),
        }


def _parse_feed(url: str, text: str, limit: int) -> dict[str, Any]:
    root = ET.fromstring(text)
    atom = "{http://www.w3.org/2005/Atom}"
    channel = root.find("channel")
    if channel is not None:  # RSS 2.0
        title = channel.findtext("title", url)
        items = [
            {"title": (i.findtext("title") or "").strip(), "link": i.findtext("link") or ""}
            for i in channel.findall("item")[:limit]
        ]
    else:  # Atom
        title = root.findtext(f"{atom}title", url)
        items = []
        for entry in root.findall(f"{atom}entry")[:limit]:
            link = entry.find(f"{atom}link")
            items.append(
                {
                    "title": (entry.findtext(f"{atom}title") or "").strip(),
                    "link": link.get("href", "") if link is not None else "",
                }
            )
    return {"url": url, "title": title.strip(), "status": "ok", "items": items}


def format_brief(brief: dict[str, Any]) -> str:
    """Plain-text brief shared by the CLI and the morning email."""
    lines: list[str] = []
    loc = brief.get("location")
    weather, air, fx = brief.get("weather", {}), brief.get("air", {}), brief.get("fx", {})
    if weather.get("status") == "ok":
        now, today = weather["now"], weather["today"]
        lines.append(
            f"{weather['place']}: {now['temp_c']:.0f}°C now, {now['condition']}; "
            f"today {today['min_c']:.0f}–{today['max_c']:.0f}°C, rain {today['rain_pct']}%, "
            f"UV {today['uv_max']:.0f}, sun {today['sunrise']}–{today['sunset']}"
        )
        rainy = [h["time"] for h in weather["hours"] if (h["rain_pct"] or 0) >= 60]
        if rainy:
            lines.append(f"Rain likely around {', '.join(rainy[:6])}")
    else:
        lines.append(f"Weather unavailable: {weather.get('error', 'unknown')}")
    if air.get("status") == "ok":
        lines.append(f"Air quality: US AQI {air['us_aqi']} ({air['band']}), PM2.5 {air['pm2_5']}")
    if brief.get("holiday_today"):
        lines.append(f"Holiday today: {brief['holiday_today']}")
    if fx.get("status") == "ok":
        rates = ", ".join(f"1 {cur} = {v:.2f} {fx['base']}" for cur, v in fx["per_unit"].items())
        lines.append(f"Exchange ({fx['date']}): {rates}")
    if loc:
        lines.append(f"(location via {loc['source']}, {loc['updated_at'][:16]} UTC)")
    return "\n".join(lines)
