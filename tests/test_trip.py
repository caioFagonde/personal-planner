from datetime import datetime, timedelta
from pathlib import Path

from ascend.trips import core
from ascend.trips.service import TripService


def _trip(tmp: Path) -> TripService:
    # straight 100 km road due south from (-25.0, -49.0), 25 m/s free flow
    coords = [[-49.0, -25.0 - k * 0.009] for k in range(101)]
    durations = [core.GEOD.inv(a[0], a[1], b[0], b[1])[2] / 25 for a, b in zip(coords, coords[1:])]
    samples = core.resample(coords, durations)
    leg = {"from": "a", "to": "b", "distance_km": samples[-1]["km"], "geometry": {"coordinates": coords}, "samples": samples,
           "sun": {"sunset": "2026-12-19T19:05"}, "hotspots": []}
    core.plan_leg(leg, datetime(2026, 12, 19, 8, 0, tzinfo=core.TZ))
    trip = {"id": "t", "name": "t", "legs": [leg], "stops": [
        {"id": "a", "name": "A", "lat": -25.0, "lon": -49.0}, {"id": "b", "name": "B", "lat": coords[-1][1], "lon": -49.0}]}
    core.save(trip, tmp / "trips" / "t" / "trip.json")
    svc = TripService(tmp, "t")
    svc._forecast_cached = lambda points: None  # no network in tests
    return svc


def test_resample_and_plan(tmp_path: Path) -> None:
    svc = _trip(tmp_path)
    leg = svc.trip()["legs"][0]
    assert abs(leg["samples"][-1]["km"] - 100.1) < 0.5
    assert leg["samples"][1]["km"] == 5.0
    # 100 km at 25 m/s = 4000 s free flow, x1.15 traffic, plus one 20-min break? (4600 s < 2.5 h: no)
    assert abs(leg["samples"][-1]["offset_s"] - 4000 * 1.15) < 60


def test_live_progress_detects_start_and_delay(tmp_path: Path) -> None:
    svc = _trip(tmp_path)
    start = datetime(2026, 12, 19, 6, 0, tzinfo=core.TZ)  # left two hours earlier than planned
    s1 = svc.record(-25.0 - 0.09 * 0.5, -49.0, start + timedelta(minutes=4))  # ~5 km in
    assert s1["leg"] == "a->b" and 4 < s1["km_done"] < 6
    assert s1["depart"].startswith("2026-12-19T05:5") or s1["depart"].startswith("2026-12-19T06:0")
    # halfway, but slow: 50 km after 60 min (plan: ~38 min)
    s2 = svc.record(-25.0 - 0.45, -49.0, start + timedelta(minutes=60))
    assert 45 < s2["km_done"] < 55
    assert s2["delay_min"] > 10
    assert s2["eta"] > s2["planned_arrive"]
    assert len(svc.positions()) == 2


def test_arrival_event(tmp_path: Path) -> None:
    svc = _trip(tmp_path)
    end = svc.trip()["stops"][1]
    s = svc.record(end["lat"], end["lon"], datetime(2026, 12, 19, 9, 30, tzinfo=core.TZ))
    assert s["arrived"] and "chegada ao destino" in s["events"]


def test_before_departure_has_no_delay(tmp_path: Path) -> None:
    svc = _trip(tmp_path)
    s = svc.record(-25.0, -49.0, datetime(2026, 12, 18, 20, 0, tzinfo=core.TZ))  # evening before, at home
    assert s["started"] is False and s["delay_min"] == 0
    assert s["eta"].startswith("2026-12-18T21")
