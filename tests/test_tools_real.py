"""Terminal tools: network adapters with mocked HTTP, executables via the not-installed path."""

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from ascend.config import Settings
from ascend.infrastructure import extended_tools
from ascend.infrastructure.extended_tools import (
    BirdaAudioIdentifier,
    GrpcClientAdapter,
    LowchartsRenderer,
    MediaPlayerAdapter,
    NetworkScannerAdapter,
    PapisBibliographyManager,
    PastelColorManipulator,
    QalculateMathAdapter,
    TimeLogStore,
    TimerStore,
    ToolStateError,
    VisidataInspector,
    parse_arp_an,
    parse_bibtex,
    parse_ip_neigh_json,
    parse_playerctl_metadata,
    parse_proc_arp,
    safe_eval,
    summarize_birdnet_rows,
)
from ascend.infrastructure.open_data import OpenDataService
from ascend.infrastructure.public_tools import PublicTools, html_to_text, moon_phase_name

DSN_XML = """<dsn>
<station name="gdscc" friendlyName="Goldstone" timeUTC="1" timeZoneOffset="0"/>
<dish name="DSS14" activity="Engineering Upgrades">
  <target name="DSN" id="99" uplegRange="-1" downlegRange="-1" rtlt="-1"/>
</dish>
<dish name="DSS43" activity="Spacecraft Telemetry, Tracking, and Command">
  <upSignal active="true" signalType="data" dataRate="16" frequency="2114.677" band="S"
    power="18" spacecraft="VGR2" spacecraftID="-32"/>
  <downSignal active="true" signalType="data" dataRate="160" frequency="8420000000" band="X"
    power="-160" spacecraft="VGR2" spacecraftID="-32"/>
  <target name="VGR2" id="32" uplegRange="2.1e10" downlegRange="2.1e10" rtlt="140000"/>
</dish>
<station name="mdscc" friendlyName="Madrid" timeUTC="1" timeZoneOffset="0"/>
<dish name="DSS25" activity="Spacecraft Telemetry, Tracking, and Command">
  <downSignal active="false" signalType="none" dataRate="0" frequency="0" band="X"
    spacecraft="M20" spacecraftID="-168"/>
  <target name="M20" id="168" uplegRange="-1" downlegRange="-1" rtlt="-1"/>
</dish>
<timestamp>1</timestamp>
</dsn>"""
DSN_CONFIG = """<config><spacecraftMap>
<spacecraft name="vgr2" friendlyName="Voyager 2"/>
<spacecraft name="m20" friendlyName="Mars 2020"/>
</spacecraftMap></config>"""
APOD = {
    "title": "A Real Nebula",
    "date": "2026-12-17",
    "explanation": "Explanation text.",
    "url": "https://apod.nasa.gov/apod/image/x.jpg",
    "hdurl": "https://apod.nasa.gov/apod/image/x_big.jpg",
    "media_type": "image",
    "copyright": "\nSomeone\n",
}
PERIODIC = {
    "Table": {
        "Columns": {
            "Column": [
                "AtomicNumber",
                "Symbol",
                "Name",
                "AtomicWeight",
                "ElectronConfiguration",
                "StandardState",
                "GroupBlock",
                "YearDiscovered",
            ]
        },
        "Row": [
            {"Cell": ["1", "H", "Hydrogen", "1.0080", "1s1", "Gas", "Nonmetal", "1766"]},
            {
                "Cell": [
                    "26",
                    "Fe",
                    "Iron",
                    "55.84",
                    "[Ar]4s2 3d6",
                    "Solid",
                    "Transition metal",
                    "Ancient",
                ]
            },
        ],
    }
}
WTTR = "      Overcast\n .--.  +9(8) °C\n"
HTML = """<html><head><title>Example Page</title><style>p{color:red}</style>
<script>alert(1)</script></head><body><h1>Hello</h1><p>First   paragraph.</p>
<ul><li>one</li><li>two</li></ul></body></html>"""


def _handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.endswith("dsn.xml"):
        return httpx.Response(200, text=DSN_XML)
    if url.endswith("config.xml"):
        return httpx.Response(200, text=DSN_CONFIG)
    if "planetary/apod" in url:
        assert request.url.params["api_key"] == "TEST_KEY"
        return httpx.Response(200, json=APOD)
    if "periodictable" in url:
        return httpx.Response(200, json=PERIODIC)
    if "wttr.in" in url:
        assert "python-httpx" in request.headers["user-agent"]
        return httpx.Response(200, text=WTTR, headers={"content-type": "text/plain"})
    if "nominatim" in url:
        return httpx.Response(200, json={"address": {"city": "Hasselt", "country_code": "be"}})
    if url.startswith("https://page.example"):
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})
    if url.startswith("https://binary.example"):
        return httpx.Response(200, content=b"\x00", headers={"content-type": "image/png"})
    return httpx.Response(503, text="down")


def _tools(tmp_path: Path, handler: Any = _handler) -> PublicTools:
    settings = Settings(
        home=tmp_path / "data", config_home=tmp_path / "config", nasa_api_key="TEST_KEY"
    )
    settings.ensure_directories()
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return PublicTools(settings, OpenDataService(settings, client=client))


def _failing(request: httpx.Request) -> httpx.Response:
    if "nominatim" in str(request.url):
        return httpx.Response(200, json={"address": {"city": "Hasselt"}})
    return httpx.Response(503, text="down")


# --- network adapters ---


def test_deep_space_parses_live_links(tmp_path: Path) -> None:
    signals = _tools(tmp_path).deep_space()
    by_code = {s.spacecraft_code: s for s in signals}
    assert set(by_code) == {"VGR2", "M20"}  # DSN maintenance target is skipped
    vgr = by_code["VGR2"]
    assert vgr.spacecraft == "Voyager 2" and vgr.station == "Goldstone" and vgr.dish == "DSS43"
    assert vgr.down_freq_ghz == pytest.approx(8.42)
    assert vgr.up_freq_ghz == pytest.approx(2.114677)
    assert vgr.data_rate_kbps == pytest.approx(0.16)
    assert vgr.range_km == pytest.approx(2.1e10)
    m20 = by_code["M20"]
    assert m20.station == "Madrid" and m20.down_freq_ghz is None and m20.range_km is None


def test_deep_space_error_is_not_invented(tmp_path: Path) -> None:
    with pytest.raises(ToolStateError) as exc:
        _tools(tmp_path, _failing).deep_space()
    assert exc.value.status == "error"


def test_apod_uses_configured_key(tmp_path: Path) -> None:
    apod = _tools(tmp_path).apod()
    assert apod.title == "A Real Nebula"
    assert apod.hdurl and apod.copyright == "Someone"


def test_apod_failure(tmp_path: Path) -> None:
    with pytest.raises(ToolStateError):
        _tools(tmp_path, _failing).apod()


def test_periodic_lookup_by_symbol_name_number(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    assert tools.element("fe").name == "Iron"
    assert tools.element("hydrogen").number == 1
    iron = tools.element("26")
    assert iron.mass == pytest.approx(55.84) and iron.category == "Transition metal"
    with pytest.raises(LookupError):
        tools.element("Xx")


def test_wttr_needs_location_then_fetches(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    with pytest.raises(ToolStateError) as exc:
        tools.ascii_weather()
    assert exc.value.status == "unconfigured"
    tools.open_data.set_location(50.93, 5.34, "test")
    art = tools.ascii_weather()
    assert art.startswith("Hasselt") and "Overcast" in art


def test_hget_html_to_text(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    text = tools.fetch_text("https://page.example/")
    assert text.startswith("Example Page")
    assert "# Hello" in text and "First paragraph." in text and "• one" in text
    assert "alert" not in text and "color:red" not in text


def test_hget_rejects_bad_input(tmp_path: Path) -> None:
    tools = _tools(tmp_path)
    with pytest.raises(ValueError):
        tools.fetch_text("file:///etc/passwd")
    with pytest.raises(ToolStateError):
        tools.fetch_text("https://binary.example/")
    with pytest.raises(ToolStateError):
        tools.fetch_text("https://down.example/")


def test_html_to_text_without_title() -> None:
    assert html_to_text("<p>a</p><p>b</p>") == "a\n\nb"


def test_sky_requires_location(tmp_path: Path) -> None:
    with pytest.raises(ToolStateError) as exc:
        _tools(tmp_path).sky()
    assert exc.value.status == "unconfigured"


def test_moon_phase_names() -> None:
    assert moon_phase_name(2) == "new"
    assert moon_phase_name(45) == "waxing crescent"
    assert moon_phase_name(178) == "full"
    assert moon_phase_name(300) == "waning crescent"


# --- executables: not-installed path + output parsing ---


@pytest.fixture
def no_executables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: None)


def test_media_unavailable_without_playerctl(no_executables: None) -> None:
    with pytest.raises(ToolStateError) as exc:
        MediaPlayerAdapter().get_status()
    assert exc.value.status == "unavailable"


def test_playerctl_metadata_parse() -> None:
    st = parse_playerctl_metadata("deezer\tplaying\tSong\tArtist\tAlbum\t180000000\t60000000\n")
    assert st.player == "deezer" and st.status == "playing"
    assert st.duration_sec == 180 and st.position_sec == 60


def test_media_no_player(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: "/usr/bin/playerctl")
    monkeypatch.setattr(
        extended_tools.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 1, "", "No players found"),
    )
    assert MediaPlayerAdapter().get_status().status == "no_player"
    with pytest.raises(ToolStateError) as exc:
        MediaPlayerAdapter().control("next")
    assert exc.value.status == "offline"
    with pytest.raises(ValueError):
        MediaPlayerAdapter().control("rm -rf")


def test_grpc_unavailable_without_grpcurl(no_executables: None) -> None:
    with pytest.raises(ToolStateError) as exc:
        GrpcClientAdapter().inspect_endpoint("127.0.0.1:50051")
    assert exc.value.status == "unavailable"


def test_grpc_lists_services(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: "/usr/bin/grpcurl")
    monkeypatch.setattr(
        extended_tools.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "a.v1.Svc\ngrpc.reflection\n", ""),
    )
    info = GrpcClientAdapter().inspect_endpoint("host:1")
    assert info.status == "connected" and info.services == ["a.v1.Svc", "grpc.reflection"]


def test_grpc_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: "/usr/bin/grpcurl")
    monkeypatch.setattr(
        extended_tools.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 1, "", "Failed to dial target host"),
    )
    with pytest.raises(ToolStateError) as exc:
        GrpcClientAdapter().inspect_endpoint("host:1")
    assert exc.value.status == "offline"


def test_network_scan_unavailable(
    no_executables: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(extended_tools, "PROC_ARP", tmp_path / "missing")
    with pytest.raises(ToolStateError) as exc:
        NetworkScannerAdapter().scan_subnet()
    assert exc.value.status == "unavailable"


def test_network_scan_falls_back_to_proc(
    no_executables: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    arp = tmp_path / "arp"
    arp.write_text(
        "IP address  HW type  Flags  HW address  Mask  Device\n"
        "192.168.1.1  0x1  0x2  aa:bb:cc:dd:ee:01  *  wlan0\n"
        "192.168.1.9  0x1  0x0  00:00:00:00:00:00  *  wlan0\n"
    )
    monkeypatch.setattr(extended_tools, "PROC_ARP", arp)
    devices = NetworkScannerAdapter().scan_subnet()
    assert [(d.ip, d.mac, d.interface) for d in devices] == [
        ("192.168.1.1", "aa:bb:cc:dd:ee:01", "wlan0")
    ]
    assert devices[0].hostname == "unknown" and devices[0].active_ports == []


def test_neighbour_parsers() -> None:
    ip_json = json.dumps(
        [
            {"dst": "10.0.0.1", "dev": "eth0", "lladdr": "aa:aa:aa:aa:aa:aa", "state": ["STALE"]},
            {"dst": "10.0.0.2", "dev": "eth0", "state": ["FAILED"]},
        ]
    )
    assert [d.ip for d in parse_ip_neigh_json(ip_json)] == ["10.0.0.1"]
    arp = "? (10.0.0.3) at bb:bb:bb:bb:bb:bb [ether] on eth0\n? (10.0.0.4) at <incomplete> on eth0"
    assert [(d.ip, d.interface) for d in parse_arp_an(arp)] == [("10.0.0.3", "eth0")]
    assert parse_proc_arp("header\n") == []


def test_calc_builtin_without_qalc(no_executables: None) -> None:
    calc = QalculateMathAdapter()
    res = calc.calculate("2^10 + sqrt(16) * 3")
    assert res.result == "1036" and res.engine == "builtin"
    assert calc.calculate("1/3").result == "0.333333333333"
    with pytest.raises(ValueError):
        calc.calculate("50 MB to GB")
    with pytest.raises(ValueError):
        calc.calculate("__import__('os').system('true')")


def test_safe_eval_guards() -> None:
    assert safe_eval("pi * 2") == pytest.approx(6.283185307)
    for bad in ("9**9**9", "1/0", "factorial(5000)", "open('x')", "(1).real"):
        with pytest.raises(ValueError):
            safe_eval(bad)


def test_calc_uses_qalc_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: "/usr/bin/qalc")
    monkeypatch.setattr(
        extended_tools.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a[0], 0, "0.05 GB\n", ""),
    )
    res = QalculateMathAdapter().calculate("50 MB to GB")
    assert res.result == "0.05 GB" and res.engine == "qalc"


def test_bibliography_unconfigured(no_executables: None) -> None:
    with pytest.raises(ToolStateError) as exc:
        PapisBibliographyManager(None).list_papers()
    assert exc.value.status == "unconfigured"


def test_bibliography_from_bib_file(tmp_path: Path) -> None:
    bib = tmp_path / "refs.bib"
    bib.write_text(
        "@comment{ignored}\n"
        "@article{knuth84,\n  title = {Literate {P}rogramming},\n"
        '  author = "Donald E. Knuth",\n  year = 1984,\n  doi = {10.1093/comjnl/27.2.97},\n'
        "  keywords = {programming, docs}\n}\n"
        "@book{nodate, title={No Year}}\n"
    )
    docs = PapisBibliographyManager(bib).list_papers()
    assert [d.key for d in docs] == ["knuth84", "nodate"]
    first = docs[0]
    assert first.title == "Literate Programming" and first.author == "Donald E. Knuth"
    assert first.year == 1984 and first.doi == "10.1093/comjnl/27.2.97"
    assert first.tags == ["programming", "docs"]
    assert docs[1].year is None
    with pytest.raises(ToolStateError):
        PapisBibliographyManager(tmp_path / "missing.bib").list_papers()
    assert parse_bibtex("") == []


def test_bird_unavailable_without_birdnet(no_executables: None, tmp_path: Path) -> None:
    with pytest.raises(ToolStateError) as exc:
        BirdaAudioIdentifier().identify_audio(str(tmp_path / "x.wav"))
    assert exc.value.status == "unavailable"


def test_birdnet_rows_summary() -> None:
    rows = [
        {"Start (s)": "0", "End (s)": "3", "Scientific name": "Turdus merula",
         "Common name": "Eurasian Blackbird", "Confidence": "0.81"},
        {"Start (s)": "3", "End (s)": "6", "Scientific name": "Parus major",
         "Common name": "Great Tit", "Confidence": "0.42"},
    ]  # fmt: skip
    best = summarize_birdnet_rows("a.wav", rows)
    assert best.species_name == "Turdus merula" and best.confidence_pct == 81.0
    assert best.detections == 2
    assert summarize_birdnet_rows("a.wav", []).species_name is None


# --- local stores and pure computations ---


def test_timer_store(tmp_path: Path) -> None:
    store = TimerStore(tmp_path / "timer.json")
    assert store.status() is None
    started = store.start(25, "deep work")
    assert not started.finished and 0 < started.remaining_sec <= 1500
    assert store.status() is not None and store.status().label == "deep work"  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        store.start(0)


def test_time_log_store_persists(tmp_path: Path) -> None:
    store = TimeLogStore(tmp_path / "log.json")
    assert store.list_entries() == []
    store.log_time("Ascend", 90, ["python"])
    again = TimeLogStore(tmp_path / "log.json").list_entries()
    assert [(e.project, e.duration_minutes, e.tags) for e in again] == [("Ascend", 90, ["python"])]
    with pytest.raises(ValueError):
        store.log_time("x", 0, [])


def test_dataset_inspector(tmp_path: Path) -> None:
    csv_file = tmp_path / "d.csv"
    csv_file.write_text("id,title\n1,a\n2,b\n\n")
    info = VisidataInspector().inspect_dataset(str(csv_file))
    assert info.row_count == 2 and info.column_names == ["id", "title"]
    js = tmp_path / "d.json"
    js.write_text(json.dumps([{"a": 1}, {"a": 2, "b": 3}]))
    info = VisidataInspector().inspect_dataset(str(js))
    assert info.row_count == 2 and info.column_names == ["a", "b"]
    with pytest.raises(FileNotFoundError):
        VisidataInspector().inspect_dataset(str(tmp_path / "nope.csv"))
    with pytest.raises(ValueError):
        (tmp_path / "x.parquet").write_bytes(b"")
        VisidataInspector().inspect_dataset(str(tmp_path / "x.parquet"))


def test_color_rejects_invalid_hex() -> None:
    assert PastelColorManipulator().analyze_hex("#0f0").rgb == (0, 255, 0)
    with pytest.raises(ValueError):
        PastelColorManipulator().analyze_hex("zzz123")


def test_lowcharts_handles_zero_and_empty() -> None:
    assert LowchartsRenderer().render_barchart([]) == ""
    assert "(0)" in LowchartsRenderer().render_barchart([0])


# --- API surface ---


def test_api_reports_tool_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from ascend import api

    monkeypatch.setattr(extended_tools.shutil, "which", lambda name: None)
    client = TestClient(api.app)
    res = client.get("/api/v1/media/status")
    assert res.status_code == 503 and res.json()["status"] == "unavailable"
    assert client.post("/api/v1/calc", json={"expression": "6*7"}).json()["result"] == "42"
    assert client.post("/api/v1/calc", json={"expression": "x+"}).status_code == 400
    assert client.get("/api/v1/color/analyze", params={"hex_code": "nope"}).status_code == 400
    assert client.get("/api/v1/amux/agents").status_code == 404
