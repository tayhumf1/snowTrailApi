"""Offline Snoqualmie catalog. All distances and elevations are in meters."""
import csv
import hashlib
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

ROOT = Path(__file__).resolve().parent
TILE = ROOT / "N47W122.hgt"
WIDTH = 3601
MIN_DROP = 20
Role = Literal["top", "bottom"]


@dataclass(frozen=True)
class Point:
    lat: float
    lon: float
    elevation_m: Optional[int]


@dataclass(frozen=True)
class Trail:
    id: str
    name: str
    difficulties: list[str]
    samples: list[Point]
    direction_source: Literal["map_estimate", "terrain_estimate", "unknown", "closed_geometry"]
    top: Optional[Point]
    bottom: Optional[Point]


@dataclass(frozen=True)
class Match:
    trail_id: str
    name: str
    role: Role
    point: Point
    distance_m: float
    direction_source: str


def read_rows():
    with (ROOT / "snoqualmie_all_trails.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def elevation(tile, lat, lon):
    if tile is None or not (47 <= lat <= 48 and -122 <= lon <= -121):
        return None
    row = round((48 - lat) * (WIDTH - 1))
    col = round((lon + 122) * (WIDTH - 1))
    value = struct.unpack_from(">h", tile, 2 * (row * WIDTH + col))[0]
    return None if value == -32768 else value


def read_tile():
    if not TILE.exists():
        return None
    data = TILE.read_bytes()
    if len(data) != 2 * WIDTH**2:
        raise ValueError("Invalid N47W122 HGT file size")
    return data


def direction(points, map_downhill=False):
    a, b = points[0], points[-1]
    if a == b:
        return "closed_geometry", None, None
    if a.elevation_m is not None and b.elevation_m is not None:
        drop = a.elevation_m - b.elevation_m
        if abs(drop) < MIN_DROP or (map_downhill and drop < 0):
            return "unknown", None, None
        top, bottom = (a, b) if drop > 0 else (b, a)
        if any(p.elevation_m is not None and not
               bottom.elevation_m - MIN_DROP <= p.elevation_m <= top.elevation_m + MIN_DROP
               for p in points[1:-1]):
            return "unknown", None, None
        return "terrain_estimate", top, bottom
    if map_downhill:
        return "map_estimate", a, b
    return "unknown", None, None


# Summit Central map: upper Triple 60 continues into lower Triple 60.
# Match coordinates as well as names so edits cannot silently inherit a direction.
MAP_ROUTES = {
    ("Triple 60", 47.4104251, -121.4223307, 47.4094557, -121.4143163),
    ("Gallery", 47.4108498, -121.4196432, 47.409993, -121.413914),
    ("Holiday", 47.4114615, -121.4184925, 47.410759, -121.4132595),
}


def build_catalog(rows, tile=None):
    segments = {}
    for row in rows:
        coords = tuple((float(row[k + " Lat"]), float(row[k + " Lon"]))
                       for k in ("Start", "Mid", "End"))
        if any(not (-90 <= lat <= 90 and -180 <= lon <= 180) for lat, lon in coords):
            raise ValueError(f"Invalid coordinates for {row['Trail Name']}")
        segments.setdefault((row["Trail Name"], coords), set()).add(row["Difficulty"])

    triples = [key for key in segments if key[0] == "Triple 60"]
    if len(triples) == 2:
        first, second = sorted(triples, key=lambda key: key[1][0][1])
        if first[1][-1] == second[1][0]:
            joined = first[1] + second[1][1:]
            segments[("Triple 60", joined)] = segments.pop(first) | segments.pop(second)

    catalog = {}
    for (name, coords), levels in segments.items():
        points = [Point(a, b, elevation(tile, a, b)) for a, b in coords]
        source, top, bottom = direction(points, (name, *coords[0], *coords[-1]) in MAP_ROUTES)
        key = hashlib.sha256(repr((name, coords)).encode()).hexdigest()[:16]
        catalog[key] = Trail(key, name, sorted(levels), points, source, top, bottom)
    return catalog


def distance_m(lat, lon, point):
    dy = math.radians(point.lat - lat)
    dx = math.radians(point.lon - lon)
    factor = math.cos(math.radians(lat)) * math.cos(math.radians(point.lat))
    h = math.sin(dy / 2)**2 + factor * math.sin(dx / 2)**2
    return 12742000 * math.asin(math.sqrt(min(1, h)))


def nearby(trails, lat, lon, radius_m, role=None):
    hits = []
    for trail in trails:
        for kind, point in (("top", trail.top), ("bottom", trail.bottom)):
            if point is None or (role and role != kind):
                continue
            distance = distance_m(lat, lon, point)
            if distance <= radius_m:
                hits.append(Match(trail.id, trail.name, kind, point,
                                  round(distance, 2), trail.direction_source))
    return sorted(hits, key=lambda hit: (hit.distance_m, hit.trail_id, hit.role))
