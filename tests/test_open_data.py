import json
from pathlib import Path

import httpx

from ascend.config import Settings
from ascend.infrastructure.open_data import OpenDataService, format_brief

FORECAST = {
    "current": {
        "time": "2027-01-11T09:00",
        "temperature_2m": 21.4,
        "apparent_temperature": 22.0,
        "relative_humidity_2m": 80,
        "weather_code": 61,
        "wind_speed_10m": 9.0,
        "precipitation": 0.2,
    },
    "hourly": {
        "time": ["2027-01-11T08:00", "2027-01-11T09:00", "2027-01-11T10:00"],
        "temperature_2m": [20, 21, 22],
        "precipitation_probability": [10, 70, 30],
        "weather_code": [3, 61, 2],
        "uv_index": [1, 2, 3],
    },
    "daily": {
        "temperature_2m_max": [25.0],
        "temperature_2m_min": [18.0],
        "precipitation_probability_max": [80],
        "sunrise": ["2027-01-11T05:20"],
        "sunset": ["2027-01-11T19:00"],
        "uv_index_max": [7.5],
        "weather_code": [61],
    },
}
RSS = """<rss><channel><title>Feed A</title>
<item><title>First</title><link>https://a/1</link></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><title>Feed B</title>
<entry><title>Entry</title><link href="https://b/1"/></entry></feed>"""


def _handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "nominatim" in url:
        return httpx.Response(
            200, json={"address": {"city": "Santo André", "state": "SP", "country_code": "br"}}
        )
    if "air-quality" in url:
        return httpx.Response(200, json={"current": {"us_aqi": 72, "pm2_5": 20.1, "pm10": 30}})
    if "open-meteo" in url:
        return httpx.Response(200, json=FORECAST)
    if "nager" in url:
        return httpx.Response(
            200, json=[{"date": "2027-01-01", "localName": "Ano Novo", "global": True}]
        )
    if "frankfurter" in url:
        return httpx.Response(
            200, json={"base": "BRL", "date": "2027-01-08", "rates": {"USD": 0.2, "EUR": 0.16}}
        )
    if url.startswith("https://feed-a"):
        return httpx.Response(200, text=RSS)
    if url.startswith("https://feed-b"):
        return httpx.Response(200, text=ATOM)
    return httpx.Response(500, text="boom")


def _service(tmp_path: Path) -> OpenDataService:
    settings = Settings(home=tmp_path / "data", config_home=tmp_path / "config")
    settings.ensure_directories()
    return OpenDataService(settings, client=httpx.Client(transport=httpx.MockTransport(_handler)))


def test_weather_requires_location(tmp_path: Path) -> None:
    assert _service(tmp_path).weather()["status"] == "unconfigured"


def test_location_weather_air_fx_holidays(tmp_path: Path) -> None:
    svc = _service(tmp_path)
    loc = svc.set_location(-23.66, -46.53, "phone")
    assert loc["name"] == "Santo André" and loc["country_code"] == "BR"

    weather = svc.weather()
    assert weather["status"] == "ok"
    assert weather["now"]["condition"] == "light rain"
    assert [h["time"] for h in weather["hours"]] == ["09:00", "10:00"]  # starts at current hour

    assert svc.air_quality()["band"] == "moderate"
    assert svc.fx()["per_unit"] == {"USD": 5.0, "EUR": 6.25}
    from datetime import date

    assert svc.holiday_on(date(2027, 1, 1)) == "Ano Novo"
    assert svc.holiday_on(date(2027, 1, 2)) is None

    text = format_brief(svc.brief())
    assert "Santo André" in text and "Rain likely around 09:00" in text


def test_failed_source_reports_error_not_data(tmp_path: Path) -> None:
    svc = _service(tmp_path)
    svc.settings.fx_url = "https://down.example/latest"
    result = svc.fx()
    assert result["status"] == "error"


def test_headlines_parse_rss_and_atom(tmp_path: Path) -> None:
    svc = _service(tmp_path)
    svc.feeds_path.write_text("https://feed-a/rss\n# comment\nhttps://feed-b/atom\nhttps://bad/\n")
    feeds = svc.headlines()["feeds"]
    assert [f["title"] for f in feeds[:2]] == ["Feed A", "Feed B"]
    assert feeds[1]["items"][0]["link"] == "https://b/1"
    assert feeds[2]["status"] == "error"
    json.dumps(feeds)  # serializable for the API
