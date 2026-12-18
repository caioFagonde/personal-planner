"""Road-trip engine: route sampling, ETA model, forecasts at passing time, live progress.

A trip is stops + legs. Each leg's route (from OSRM) is resampled every SAMPLE_M metres
along its geodesic length; every sample carries its cumulative distance, the modelled
driving offset from the leg start, and (after enrichment) elevation and the forecast for
the hour the car is expected there. During the trip, reported positions are matched to
the route to recompute ETAs from the actual pace, and the forecasts follow the new times.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from pyproj import Geod

GEOD = Geod(ellps="WGS84")
SAMPLE_M = 5_000
TZ = ZoneInfo("America/Sao_Paulo")  # Uruguay is also UTC-3 with no DST

# --- ETA model ------------------------------------------------------------------------
# OSRM's car profile assumes free flow. Brazilian/Uruguayan highways with trucks, toll
# plazas, towns and serra curves run slower; these factors were chosen conservatively.
TRAFFIC_FACTOR = 1.15
BREAK_EVERY_S = 2.5 * 3600
BREAK_S = 20 * 60


@dataclass
class Stop:
    id: str
    name: str
    lat: float
    lon: float
    address: str = ""
    precision_m: float = 50
    note: str = ""


def resample(
    coords: list[list[float]], durations: list[float], step_m: float = SAMPLE_M
) -> list[dict[str, float]]:
    """Points every step_m along a lon/lat polyline with interpolated free-flow time."""
    seg_len = [GEOD.inv(a[0], a[1], b[0], b[1])[2] for a, b in zip(coords, coords[1:])]
    if len(durations) != len(
        seg_len
    ):  # OSRM annotations align with segments; fall back to uniform speed
        total_t = sum(durations) if durations else sum(seg_len) / 22.0
        durations = [total_t * s / max(sum(seg_len), 1) for s in seg_len]
    out: list[dict[str, float]] = []
    dist = t = 0.0
    next_mark = 0.0
    for (a, b), length, dur in zip(zip(coords, coords[1:]), seg_len, durations):
        while length > 0 and next_mark <= dist + length:
            f = (next_mark - dist) / length
            lon, lat, _ = GEOD.fwd(a[0], a[1], GEOD.inv(a[0], a[1], b[0], b[1])[0], f * length)
            out.append({"km": next_mark / 1000, "lat": lat, "lon": lon, "free_s": t + f * dur})
            next_mark += step_m
        dist += length
        t += dur
    last = coords[-1]
    out.append({"km": dist / 1000, "lat": last[1], "lon": last[0], "free_s": t})
    return out


def model_offset(free_s: float, extra_delays: list[tuple[float, float]] | None = None) -> float:
    """Planned elapsed seconds since departure for a free-flow offset (traffic + breaks)."""
    driving = free_s * TRAFFIC_FACTOR
    breaks = math.floor(driving / BREAK_EVERY_S) * BREAK_S
    extra = sum(d for at, d in (extra_delays or []) if free_s >= at)
    return driving + breaks + extra


# --- Enrichment -----------------------------------------------------------------------

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
ELEVATION = "https://api.open-meteo.com/v1/elevation"
HOURLY = (
    "temperature_2m,precipitation_probability,precipitation,weather_code,"
    "wind_speed_10m,wind_gusts_10m,visibility,cape,is_day"
)


def elevations(client: httpx.Client, points: list[dict[str, float]]) -> None:
    """Copernicus GLO-90 elevation (Open-Meteo) for each sample, in place."""
    for i in range(0, len(points), 100):
        chunk = points[i : i + 100]
        r = _get_with_backoff(
            client,
            ELEVATION,
            {
                "latitude": ",".join(f"{p['lat']:.5f}" for p in chunk),
                "longitude": ",".join(f"{p['lon']:.5f}" for p in chunk),
            },
        )
        for p, e in zip(chunk, r.json()["elevation"]):
            p["elev_m"] = e


def forecast_at(client: httpx.Client, points: list[dict[str, Any]], when_key: str = "eta") -> None:
    """Hourly forecast at each point for its ETA hour (interpolated), in place."""
    for i in range(0, len(points), 50):
        chunk = points[i : i + 50]
        days = sorted({p[when_key][:10] for p in chunk})
        # only the travel day(s) of this chunk: keeps the free-tier request weight small
        start = (date.fromisoformat(days[0]) - timedelta(days=0)).isoformat()
        end = (date.fromisoformat(days[-1]) + timedelta(days=1)).isoformat()
        r = _get_with_backoff(
            client,
            OPEN_METEO,
            {
                "latitude": ",".join(f"{p['lat']:.4f}" for p in chunk),
                "longitude": ",".join(f"{p['lon']:.4f}" for p in chunk),
                "hourly": HOURLY,
                "timezone": "America/Sao_Paulo",
                "start_date": start,
                "end_date": end,
            },
        )
        data = r.json()
        data = data if isinstance(data, list) else [data]
        for p, d in zip(chunk, data):
            hourly = d["hourly"]
            when = datetime.fromisoformat(p[when_key]).astimezone(TZ).replace(tzinfo=None)
            times = [datetime.fromisoformat(t) for t in hourly["time"]]
            idx = next((k for k, t in enumerate(times) if t > when), None)
            if idx is None or idx == 0:
                p["wx"] = None
                continue
            f = (when - times[idx - 1]).total_seconds() / 3600
            wx: dict[str, Any] = {}
            for key, values in hourly.items():
                if key == "time":
                    continue
                a, b = values[idx - 1], values[idx]
                if a is None or b is None:
                    wx[key] = a if b is None else b
                elif key in ("weather_code", "is_day"):
                    wx[key] = a if f < 0.5 else b
                else:
                    wx[key] = round(a + f * (b - a), 2)
            p["wx"] = wx


def _get_with_backoff(
    client: httpx.Client, url: str, params: dict[str, Any], tries: int = 6
) -> httpx.Response:
    import time

    for attempt in range(tries):
        r = client.get(url, params=params)
        if r.status_code != 429:
            r.raise_for_status()
            return r
        time.sleep(min(60, 5 * 2**attempt))
    r.raise_for_status()
    return r


def sun_times(client: httpx.Client, lat: float, lon: float, day: str) -> dict[str, str]:
    r = _get_with_backoff(
        client,
        OPEN_METEO,
        {
            "latitude": lat,
            "longitude": lon,
            "daily": "sunrise,sunset",
            "timezone": "America/Sao_Paulo",
            "start_date": day,
            "end_date": day,
        },
    )
    d = r.json()["daily"]
    return {"sunrise": d["sunrise"][0], "sunset": d["sunset"][0]}


# --- Hazard rules ---------------------------------------------------------------------

WMO_THUNDER = {95, 96, 99}


def grade_sections(
    samples: list[dict[str, Any]], window_km: float = 5.0, min_grade: float = 0.045
) -> list[dict[str, Any]]:
    """Sustained climbs/descents (mean grade over window_km) worth a warning."""
    out: list[dict[str, Any]] = []
    for a, b in zip(samples, samples[1:]):
        if "elev_m" not in a or "elev_m" not in b:
            continue
        run = (b["km"] - a["km"]) * 1000
        if run <= 0:
            continue
        g = (b["elev_m"] - a["elev_m"]) / run
        if abs(g) >= min_grade:
            kind = "climb" if g > 0 else "descent"
            if out and out[-1]["kind"] == kind and abs(out[-1]["end_km"] - a["km"]) < 0.1:
                out[-1]["end_km"] = b["km"]
                out[-1]["delta_m"] += b["elev_m"] - a["elev_m"]
            else:
                out.append(
                    {
                        "kind": kind,
                        "start_km": a["km"],
                        "end_km": b["km"],
                        "delta_m": b["elev_m"] - a["elev_m"],
                        "lat": a["lat"],
                        "lon": a["lon"],
                    }
                )
    for s in out:
        length = (s["end_km"] - s["start_km"]) * 1000
        s["mean_grade_pct"] = round(100 * s["delta_m"] / length, 1) if length else 0
    return [
        s
        for s in out
        if (s["end_km"] - s["start_km"]) >= window_km * 0.8 or abs(s["delta_m"]) > 250
    ]


def weather_flags(samples: list[dict[str, Any]], sunset: str | None) -> list[dict[str, Any]]:
    flags: list[dict[str, Any]] = []

    def add(kind: str, p: dict[str, Any], text: str) -> None:
        # extend the latest flag of the same kind if it ended within 15 km (kinds interleave)
        last = next((f for f in reversed(flags) if f["kind"] == kind), None)
        if last and p["km"] - last["end_km"] <= 15:
            last["end_km"] = p["km"]
            last["end_eta"] = p["eta"]
            if kind == "thunderstorm" and p.get("wx", {}).get("weather_code") == 96:
                last["text"] = "Thunderstorm risk, possible hail"
            return
        flags.append(
            {
                "kind": kind,
                "start_km": p["km"],
                "end_km": p["km"],
                "eta": p["eta"],
                "end_eta": p["eta"],
                "lat": p["lat"],
                "lon": p["lon"],
                "text": text,
            }
        )

    for p in samples:
        wx = p.get("wx")
        if not wx:
            continue
        # CAPE is high almost everywhere in a southern-Brazil summer, so only the model's own
        # thunderstorm codes count (96/99 = with hail)
        if wx.get("weather_code") in WMO_THUNDER:
            add(
                "thunderstorm",
                p,
                "Thunderstorm risk, possible hail"
                if wx["weather_code"] in (96, 99)
                else "Thunderstorm risk",
            )
        elif (wx.get("precipitation_probability") or 0) >= 60 and (
            wx.get("precipitation") or 0
        ) >= 1:
            add(
                "rain",
                p,
                "Rain likely ({}% · {:.1f} mm/h)".format(
                    wx["precipitation_probability"], wx["precipitation"]
                ),
            )
        if (wx.get("wind_gusts_10m") or 0) >= 55:
            add("wind", p, "Strong gusts {:.0f} km/h".format(wx["wind_gusts_10m"]))
        vis = wx.get("visibility")
        if vis is not None and vis < 1000:
            add("fog", p, f"Low visibility ~{vis:.0f} m (fog)")
        if (wx.get("temperature_2m") or 0) >= 34:
            add("heat", p, "Heat {:.0f} °C".format(wx["temperature_2m"]))
    if sunset:
        dark = [p for p in samples if p["eta"] > sunset]
        if dark:
            add(
                "dark",
                dark[0],
                f"Driving after sunset ({sunset[11:16]}) for the last {samples[-1]['km'] - dark[0]['km']:.0f} km",
            )
    return flags


# --- Trip assembly ---------------------------------------------------------------------


def plan_leg(
    leg: dict[str, Any], depart: datetime, extra_delays: list[tuple[float, float]] | None = None
) -> None:
    """Fill ETAs for a leg's samples from a departure time, in place."""
    for p in leg["samples"]:
        p["offset_s"] = model_offset(p["free_s"], extra_delays)
        p["eta"] = (depart + timedelta(seconds=p["offset_s"])).isoformat(timespec="minutes")
    leg["depart"] = depart.isoformat(timespec="minutes")
    leg["arrive"] = leg["samples"][-1]["eta"]


def save(trip: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(trip, ensure_ascii=False))
    tmp.replace(path)


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


# --- Live progress -----------------------------------------------------------------------


def locate_on_leg(leg: dict[str, Any], lat: float, lon: float) -> dict[str, float]:
    """Nearest point on the leg's sampled route: km along, off-route distance."""
    best = (float("inf"), 0.0)
    samples = leg["samples"]
    for a, b in zip(samples, samples[1:]):
        az, _, seg = GEOD.inv(a["lon"], a["lat"], b["lon"], b["lat"])
        az_p, _, d_ap = GEOD.inv(a["lon"], a["lat"], lon, lat)
        along = d_ap * math.cos(math.radians(az_p - az))
        along = min(max(along, 0.0), seg)
        plon, plat, _ = GEOD.fwd(a["lon"], a["lat"], az, along)
        off = GEOD.inv(plon, plat, lon, lat)[2]
        if off < best[0]:
            best = (off, a["km"] + along / 1000)
    return {"off_route_m": best[0], "km": best[1]}


def progress(trip: dict[str, Any], lat: float, lon: float, when: datetime) -> dict[str, Any] | None:
    """Which leg we are on, km done, delay vs plan, and a pace-adjusted ETA."""
    today = when.astimezone(TZ).date().isoformat()
    legs = [lg for lg in trip["legs"] if lg["depart"][:10] == today] or trip["legs"]
    candidates = [(locate_on_leg(lg, lat, lon), lg) for lg in legs]
    loc, leg = min(candidates, key=lambda c: c[0]["off_route_m"])
    samples = leg["samples"]
    km = loc["km"]
    # planned elapsed time at this km (interpolate)
    planned = samples[-1]["offset_s"]
    free_here = samples[-1]["free_s"]
    for a, b in zip(samples, samples[1:]):
        if a["km"] <= km <= b["km"]:
            f = (km - a["km"]) / max(b["km"] - a["km"], 1e-9)
            planned = a["offset_s"] + f * (b["offset_s"] - a["offset_s"])
            free_here = a["free_s"] + f * (b["free_s"] - a["free_s"])
            break
    depart = datetime.fromisoformat(leg["depart"]).replace(tzinfo=TZ)
    actual = (when - depart).total_seconds()
    delay = actual - planned
    remaining_planned = samples[-1]["offset_s"] - planned
    # pace so far, bounded so one traffic jam does not wreck the estimate
    pace = min(max(actual / planned, 0.85), 1.6) if planned > 600 and actual > 0 else 1.0
    eta = when + timedelta(seconds=remaining_planned * (0.5 + 0.5 * pace))
    return {
        "leg": f"{leg['from']}->{leg['to']}",
        "km_done": round(km, 1),
        "km_total": round(samples[-1]["km"], 1),
        "off_route_m": round(loc["off_route_m"]),
        "delay_min": round(delay / 60),
        "depart": leg["depart"],
        "planned_arrive": (depart + timedelta(seconds=samples[-1]["offset_s"])).isoformat(
            timespec="minutes"
        ),
        "eta": eta.isoformat(timespec="minutes"),
        "free_s_here": free_here,
    }


# --- Realistic arrival (weather slowdown + hotspots + lunch) ------------------------------
# Free-flow speed loss in rain/storms/fog, after FHWA road-weather findings (light rain
# ~2-13 %, heavy rain ~3-16 % speed loss, 10-30 % capacity loss that bites in traffic).
WX_SLOWDOWN = {
    "clear": (0.0, 0.0),
    "rain": (0.12, 0.20),
    "thunderstorm": (0.25, 0.40),
    "fog": (0.30, 0.45),
}
LUNCH_MIN = (50, 70)


def sample_risk(wx: dict[str, Any] | None) -> str:
    if not wx:
        return "clear"
    if wx.get("weather_code") in WMO_THUNDER:
        return "thunderstorm"
    if (wx.get("visibility") or 1e9) < 1000:
        return "fog"
    if (wx.get("precipitation_probability") or 0) >= 40 and (wx.get("precipitation") or 0) >= 0.3:
        return "rain"
    return "clear"


def realistic_arrival(
    leg: dict[str, Any], depart: datetime, samples: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Likely and pessimistic arrival for a leg leaving at `depart`, from the samples' forecasts."""
    samples = samples or leg["samples"]
    out = {}
    for scen, label in ((0, "likely"), (1, "pessimistic")):
        drive = wx_extra = 0.0
        for a, b in zip(samples, samples[1:]):
            seg = (b["free_s"] - a["free_s"]) * TRAFFIC_FACTOR
            f = WX_SLOWDOWN[sample_risk(b.get("wx"))][scen]
            drive += seg * (1 + f)
            wx_extra += seg * f
        breaks = math.floor(drive / BREAK_EVERY_S) * BREAK_S
        # leaving before 07:00 dodges most of the congestion these hotspots describe
        early = 0.35 if depart.hour < 7 else 1.0
        hot = sum(h[1 + scen] for h in leg.get("hotspots", [])) * 60 * early
        lunch = (
            LUNCH_MIN[scen] * 60 if (depart + timedelta(seconds=drive + breaks)).hour >= 13 else 0
        )
        arrive = depart + timedelta(seconds=drive + breaks + hot + lunch)
        out[label] = arrive.isoformat(timespec="minutes")
        out[f"{label}_weather_min"] = round(wx_extra / 60)
    out["hotspots"] = leg.get("hotspots", [])
    return out
