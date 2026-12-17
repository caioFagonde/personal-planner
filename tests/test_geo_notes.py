from fastapi.testclient import TestClient

from ascend.api import app, services
from ascend.infrastructure.geo import bearing_deg, haversine_m
from ascend.infrastructure.repositories import _geo_from_frontmatter

client = TestClient(app)


def test_haversine_and_bearing() -> None:
    # 0.001 deg latitude is ~111 m due north
    assert abs(haversine_m(0, 0, 0.001, 0) - 111.2) < 0.5
    assert abs(bearing_deg(0, 0, 0.001, 0)) < 1e-6
    assert abs(bearing_deg(0, 0, 0, 0.001) - 90) < 1e-6


def test_geotagged_note_roundtrip_and_nearby() -> None:
    res = client.post(
        "/api/v1/notes",
        json={
            "title": "Bench by the lake",
            "content": "Good reading spot",
            "geo": {"lat": -23.6600, "lon": -46.5300, "alt_m": 760, "accuracy_m": 4.2},
        },
    )
    assert res.status_code == 200
    note = res.json()
    assert note["geo"]["lat"] == -23.66

    text = (services.settings.resolved_vault_path / note["path"]).read_text()
    assert "location: [-23.66, -46.53]" in text

    near = client.get("/api/v1/notes/nearby", params={"lat": -23.6605, "lon": -46.5300}).json()
    match = [n for n in near if n["id"] == note["id"]]
    assert match and 50 < match[0]["distance_m"] < 60 and abs(match[0]["bearing_deg"]) < 1

    # re-indexing the vault must not drop accuracy recorded at capture
    services.list_notes()
    again = client.get("/api/v1/notes/nearby", params={"lat": -23.6605, "lon": -46.5300}).json()
    assert [n for n in again if n["id"] == note["id"]][0]["geo"]["accuracy_m"] == 4.2

    far = client.get(
        "/api/v1/notes/nearby", params={"lat": -22.9, "lon": -43.2, "radius_m": 1000}
    ).json()
    assert all(n["id"] != note["id"] for n in far)


def test_frontmatter_location_parsing() -> None:
    assert _geo_from_frontmatter({"location": "[-23.5, -46.6]"}).lat == -23.5
    assert _geo_from_frontmatter({"location": [1, 2], "altitude_m": "12"}).alt_m == 12.0
    assert _geo_from_frontmatter({"location": "nowhere"}) is None


def test_projection_autoselect() -> None:
    from ascend.infrastructure.geo import geodesic, project, projected_crs

    assert projected_crs(-23.69, -46.52) == (31983, "SIRGAS 2000 / UTM zone 23S")
    assert projected_crs(-3.12, -60.02)[0] == 31980  # Manaus, zone 20S
    assert projected_crs(2.8, -60.7)[0] == 31974  # Boa Vista, zone 20N
    assert projected_crs(48.85, 2.35)[0] == 32631  # Paris
    assert projected_crs(60.4, 5.3)[0] == 32632  # Bergen (Norway exception)
    p = project(-23.69, -46.52)
    assert 340_000 < p["easting"] < 350_000 and 7_370_000 < p["northing"] < 7_380_000
    d, az = geodesic(-23.69, -46.52, -23.68, -46.52)
    assert abs(d - 1107.5) < 1 and abs(az) < 1e-6
