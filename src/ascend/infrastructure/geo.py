"""Small spherical-earth helpers shared by the API and tests."""

from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_008.8


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle bearing from point 1 to point 2, degrees clockwise from north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


# --- Projected coordinates -------------------------------------------------------------

# SIRGAS 2000 covers Brazil (and is the legal reference frame there); elsewhere WGS 84 UTM.
_SIRGAS_BBOX = (-74.0, -35.0, -28.0, 7.0)  # lon_min, lat_min, lon_max, lat_max


def utm_zone(lat: float, lon: float) -> int:
    zone = int((lon + 180) // 6) + 1
    # Norway / Svalbard exceptions of the UTM grid
    if 56 <= lat < 64 and 3 <= lon < 12:
        zone = 32
    if 72 <= lat < 84:
        if 0 <= lon < 9:
            zone = 31
        elif 9 <= lon < 21:
            zone = 33
        elif 21 <= lon < 33:
            zone = 35
        elif 33 <= lon < 42:
            zone = 37
    return min(max(zone, 1), 60)


def projected_crs(lat: float, lon: float) -> tuple[int, str]:
    """EPSG code and name of the appropriate metric projection for a point.

    SIRGAS 2000 / UTM inside Brazil (EPSG 31972-31976 north, 31978-31985 south),
    WGS 84 / UTM elsewhere (326xx north, 327xx south), UPS near the poles.
    """
    if lat >= 84:
        return 5041, "WGS 84 / UPS North"
    if lat < -80:
        return 5042, "WGS 84 / UPS South"
    zone = utm_zone(lat, lon)
    south = lat < 0
    lon_min, lat_min, lon_max, lat_max = _SIRGAS_BBOX
    if lon_min <= lon <= lon_max and lat_min <= lat <= lat_max and 18 <= zone <= 25:
        if south:
            return 31960 + zone, f"SIRGAS 2000 / UTM zone {zone}S"
        if zone <= 22:
            return 31954 + zone, f"SIRGAS 2000 / UTM zone {zone}N"
    return (32700 if south else 32600) + zone, f"WGS 84 / UTM zone {zone}{'S' if south else 'N'}"


def project(lat: float, lon: float) -> dict[str, float | int | str]:
    """Easting/northing in the auto-selected projection.

    GNSS fixes are WGS 84 (ITRF-aligned, current epoch); SIRGAS 2000 is ITRF2000 at epoch
    2000.4. They are treated as coincident here (EPSG's own transform between them is the
    identity), which is good to well under a metre; plate motion since 2000 is ~0.3 m in SE
    Brazil, so cm-level work needs an epoch-aware transformation.
    """
    from pyproj import Transformer

    epsg, name = projected_crs(lat, lon)
    transformer = Transformer.from_crs(4326, epsg, always_xy=True)
    easting, northing = transformer.transform(lon, lat)
    return {"epsg": epsg, "name": name, "easting": round(easting, 3), "northing": round(northing, 3)}


def geodesic(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """Ellipsoidal (WGS 84) distance in metres and initial azimuth in degrees."""
    from pyproj import Geod

    azimuth, _, distance = Geod(ellps="WGS84").inv(lon1, lat1, lon2, lat2)
    return distance, azimuth % 360
