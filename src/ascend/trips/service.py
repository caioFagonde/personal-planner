"""Live trip tracking: positions in, progress and pace-adjusted ETAs out.

The phone posts its position every couple of minutes. Each fix is appended to a JSONL
log, matched to the planned route, and turned into a status (leg, km done, delay vs plan,
ETA from the actual pace). Remaining route points get new ETAs and, at most hourly, a
fresh forecast for their new passing time, so "weather where we'll be" follows delays.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ascend.trips import core

ARRIVAL_RADIUS_M = 400


class TripService:
    def __init__(self, home: Path, trip_id: str | None = None):
        self.root = home / "trips"
        self.trip_id = trip_id or self._active_id()
        self.dir = self.root / self.trip_id if self.trip_id else None

    def _active_id(self) -> str | None:
        marker = self.root / "active"
        if marker.exists():
            return marker.read_text().strip() or None
        trips = sorted(p.parent.name for p in self.root.glob("*/trip.json"))
        return trips[-1] if trips else None

    @property
    def active(self) -> bool:
        return bool(self.dir and (self.dir / "trip.json").exists())

    def trip(self) -> dict[str, Any]:
        assert self.dir
        return core.load(self.dir / "trip.json")

    # --- positions -----------------------------------------------------------------------

    def record(
        self,
        lat: float,
        lon: float,
        when: datetime,
        accuracy_m: float | None = None,
        speed_mps: float | None = None,
        source: str = "phone",
    ) -> dict[str, Any]:
        assert self.dir
        fix = {
            "lat": lat,
            "lon": lon,
            "time": when.isoformat(timespec="seconds"),
            "accuracy_m": accuracy_m,
            "speed_mps": speed_mps,
            "source": source,
        }
        with open(self.dir / "positions.jsonl", "a") as f:
            f.write(json.dumps(fix) + "\n")
        status = self._compute(lat, lon, when)
        (self.dir / "status.json").write_text(json.dumps(status, ensure_ascii=False))
        return status

    def positions(self, since: datetime | None = None) -> list[dict[str, Any]]:
        assert self.dir
        path = self.dir / "positions.jsonl"
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        if since:
            rows = [r for r in rows if datetime.fromisoformat(r["time"]) >= since]
        return rows

    def status(self) -> dict[str, Any] | None:
        if not self.dir or not (self.dir / "status.json").exists():
            return None
        return json.loads((self.dir / "status.json").read_text())

    # --- computation ----------------------------------------------------------------------

    def _legs_state(self) -> dict[str, Any]:
        assert self.dir
        path = self.dir / "legs_state.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def _compute(self, lat: float, lon: float, when: datetime) -> dict[str, Any]:
        trip = self.trip()
        state = self._legs_state()
        for lg in trip["legs"]:  # re-anchor legs on their actual start
            started = state.get(f"{lg['from']}->{lg['to']}", {}).get("depart")
            if started:
                lg["depart"] = started
        prog = core.progress(trip, lat, lon, when)
        assert prog is not None
        key = prog["leg"]
        if key not in state and prog["km_done"] > 2:
            leg0 = next(lg for lg in trip["legs"] if f"{lg['from']}->{lg['to']}" == key)
            planned_here = next(
                (p["offset_s"] for p in leg0["samples"] if p["km"] >= prog["km_done"]), 0
            )
            started_at = (when - timedelta(seconds=planned_here)).astimezone(core.TZ)
            state[key] = {
                "depart": started_at.isoformat(timespec="minutes"),
                "detected_at": when.isoformat(timespec="seconds"),
            }
            assert self.dir
            (self.dir / "legs_state.json").write_text(json.dumps(state))
            leg0["depart"] = state[key]["depart"]
            prog = core.progress(trip, lat, lon, when)
            assert prog is not None
        leg = next(lg for lg in trip["legs"] if f"{lg['from']}->{lg['to']}" == prog["leg"])
        started = prog["leg"] in state
        if not started:
            # not moving along the route yet: no delay to report; ETA = leaving right now
            prog["delay_min"] = 0
            prog["eta"] = (when + timedelta(seconds=leg["samples"][-1]["offset_s"])).isoformat(timespec="minutes")
            prog["planned_arrive"] = prog["eta"]
        dest = next(s for s in trip["stops"] if s["id"] == leg["to"])
        to_dest = core.GEOD.inv(lon, lat, dest["lon"], dest["lat"])[2]
        events = self._events(prog, to_dest, when)
        ahead = self._ahead(leg, prog, when)
        prev = self.status() or {}
        return {
            "trip": trip["id"],
            "time": when.isoformat(timespec="seconds"),
            "position": {"lat": lat, "lon": lon},
            **{k: v for k, v in prog.items() if k != "free_s_here"},
            "started": started,
            "destination": dest["name"],
            "to_destination_km": round(to_dest / 1000, 1),
            "sunset": leg["sun"]["sunset"],
            "arrived": to_dest < ARRIVAL_RADIUS_M
            or (prev.get("arrived_leg") == prog["leg"]
            and prev.get("arrived", False)),
            "arrived_leg": prog["leg"] if to_dest < ARRIVAL_RADIUS_M else prev.get("arrived_leg"),
            "ahead": ahead,
            "warnings": [a for a in ahead if a.get("warning")][:6],
            "events": events,
        }

    def _ahead(
        self, leg: dict[str, Any], prog: dict[str, Any], when: datetime
    ) -> list[dict[str, Any]]:
        """Remaining route points every ~25 km with re-timed ETAs and (cached) forecasts."""
        samples = leg["samples"]
        here = prog["km_done"]
        eta_final = datetime.fromisoformat(prog["eta"])
        remaining = [p for p in samples if p["km"] > here]
        if not remaining:
            return []
        # spread the new remaining time proportionally to the planned offsets
        start_off = next(
            (p["offset_s"] for p in samples if p["km"] >= here), samples[-1]["offset_s"]
        )
        span = max(samples[-1]["offset_s"] - start_off, 1)
        total = max((eta_final - when).total_seconds(), 0)
        picks = [p for i, p in enumerate(remaining) if i % 5 == 0] + [remaining[-1]]
        out = [
            {
                "km": round(p["km"], 1),
                "lat": p["lat"],
                "lon": p["lon"],
                "eta": (
                    when + timedelta(seconds=total * (p["offset_s"] - start_off) / span)
                ).isoformat(timespec="minutes"),
            }
            for p in picks
        ]
        self._forecast_cached(out)
        for p in out:
            wx = p.get("wx") or {}
            if wx.get("weather_code") in core.WMO_THUNDER:
                p["warning"] = "trovoada" + (
                    " com granizo" if wx["weather_code"] in (96, 99) else ""
                )
            elif (wx.get("precipitation_probability") or 0) >= 60 and (
                wx.get("precipitation") or 0
            ) >= 1:
                p["warning"] = "chuva forte"
            elif (wx.get("visibility") or 1e9) < 1000:
                p["warning"] = "neblina"
            if p["eta"] > leg["sun"]["sunset"]:
                p["after_sunset"] = True
        return out

    def _forecast_cached(self, points: list[dict[str, Any]]) -> None:
        """Forecast for each point's new ETA; the hourly grid is cached for an hour per point."""
        assert self.dir
        cache_path = self.dir / "forecast_cache.json"
        cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
        now = datetime.now(core.TZ)
        missing = [p for p in points if not _fresh(cache.get(_key(p)), now)]
        if missing:
            try:
                with httpx.Client(
                    timeout=30, headers={"User-Agent": "ascend-personal/0.1"}
                ) as client:
                    for i in range(0, len(missing), 50):
                        chunk = missing[i : i + 50]
                        r = core._get_with_backoff(
                            client,
                            core.OPEN_METEO,
                            {
                                "latitude": ",".join(f"{p['lat']:.4f}" for p in chunk),
                                "longitude": ",".join(f"{p['lon']:.4f}" for p in chunk),
                                "hourly": core.HOURLY,
                                "timezone": "America/Sao_Paulo",
                                "forecast_days": 2,
                            },
                        )
                        data = r.json()
                        data = data if isinstance(data, list) else [data]
                        for p, d in zip(chunk, data):
                            cache[_key(p)] = {"fetched": now.isoformat(), "hourly": d["hourly"]}
                cache_path.write_text(json.dumps(cache))
            except Exception:
                pass  # keep going with whatever is cached; status still has positions and ETAs
        for p in points:
            entry = cache.get(_key(p))
            if not entry:
                continue
            hourly = entry["hourly"]
            target = p["eta"][:13]
            for k, t in enumerate(hourly["time"]):
                if t[:13] == target:
                    p["wx"] = {key: vals[k] for key, vals in hourly.items() if key != "time"}
                    break

    def _events(self, prog: dict[str, Any], to_dest: float, when: datetime) -> list[str]:
        prev = self.status() or {}
        events = []
        if abs(prog["delay_min"] - prev.get("delay_min", 0)) >= 15:
            events.append(
                f"atraso agora {prog['delay_min']:+d} min (chegada ~{prog['eta'][11:16]})"
            )
        if prog["off_route_m"] > 2000 and prev.get("off_route_m", 0) <= 2000:
            events.append(f"fora da rota planejada ({prog['off_route_m'] / 1000:.1f} km)")
        if to_dest < ARRIVAL_RADIUS_M and not prev.get("arrived"):
            events.append("chegada ao destino")
        return events


def _key(p: dict[str, Any]) -> str:
    return f"{p['lat']:.2f},{p['lon']:.2f}"


def _fresh(entry: dict[str, Any] | None, now: datetime) -> bool:
    return bool(entry) and now - datetime.fromisoformat(entry["fetched"]) < timedelta(hours=1)


def brief(svc: TripService, day: str, departs: list[str] | None = None) -> str:
    """Portuguese plain-text brief for one travel day, with fresh forecasts at passing time."""
    import copy

    trip = svc.trip()
    idx, leg = next(
        ((i, lg) for i, lg in enumerate(trip["legs"]) if lg["depart"][:10] == day), (None, None)
    )
    if leg is None:
        return f"Sem trecho de viagem em {day}."
    stops = {s["id"]: s for s in trip["stops"]}
    a, b = stops[leg["from"]], stops[leg["to"]]
    sunset = leg["sun"]["sunset"][11:16]
    lines = [
        f"Dia {idx + 1} · {day[8:10]}/{day[5:7]} · {a['name']} → {b['name']} · {leg['distance_km']:.0f} km",
        f"Pôr do sol: {sunset}",
        "",
    ]
    departs = departs or [leg["depart"][11:16]]
    with httpx.Client(timeout=60, headers={"User-Agent": "ascend-personal/0.1"}) as client:
        for dep in departs:
            hh, mm = map(int, dep.split(":"))
            depart = datetime.fromisoformat(day).replace(hour=hh, minute=mm, tzinfo=core.TZ)
            lg = copy.deepcopy(leg)
            core.plan_leg(lg, depart)
            if leg.get("border"):
                border_free = next(
                    p["free_s"] for p in lg["samples"] if p["km"] >= leg["border"]["km"]
                )
                core.plan_leg(lg, depart, [(border_free, leg["border"]["delay_min"] * 60)])
            core.forecast_at(client, lg["samples"])
            real = core.realistic_arrival(lg, depart)
            flags = core.weather_flags(lg["samples"], leg["sun"]["sunset"])
            names = {
                "thunderstorm": "trovoada",
                "rain": "chuva",
                "fog": "neblina",
                "wind": "rajadas",
                "heat": "calor",
                "dark": "depois do pôr do sol",
            }
            lines.append(
                f"Saindo às {dep}: chegada provável {real['likely'][11:16]} (pessimista {real['pessimistic'][11:16]}; "
                f"sem chuva nem trânsito {lg['arrive'][11:16]})"
            )
            for f in flags:
                lines.append(
                    f"  · {names.get(f['kind'], f['kind'])}: km {f['start_km']:.0f}–{f['end_km']:.0f}, {f['eta'][11:16]}–{f['end_eta'][11:16]}"
                )
            if not flags:
                lines.append("  · sem alertas de tempo no horário de passagem")
            lines.append("")
    if leg.get("hotspots"):
        lines.append("Gargalos considerados: " + "; ".join(h[0] for h in leg["hotspots"]))
    lines += [
        "",
        "Previsão Open-Meteo para o horário em que vocês passam em cada ponto (a cada 5 km).",
        "Com o compartilhamento de posição ligado no app Ascend, os horários se ajustam ao ritmo real.",
    ]
    return "\n".join(lines)
