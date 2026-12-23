"""Build a separate Washington snapshot from the official OpenSkiData GeoPackage."""
import argparse
import hashlib
import json
import math
import sqlite3
import struct
from collections import Counter
from contextlib import closing
from pathlib import Path

from catalog import Point, ROOT, build_catalog, direction, distance_m, read_rows

# OSM IDs are used for joins across builds. OpenSkiData feature hashes can change.
AREAS = {
    "snoqualmie": ("The Summit at Snoqualmie", ["relation/6855067", "way/1361868120", "way/1499174311"]),
    "crystal-mountain": ("Crystal Mountain", ["relation/11518092"]),
    "stevens-pass": ("Stevens Pass", ["way/1564558952"]),
    "mount-baker": ("Mt. Baker", ["relation/19108017"]),
    "white-pass": ("White Pass", ["way/1254864194"]),
    "mission-ridge": ("Mission Ridge", ["relation/15657511"]),
    "49-north": ("49 Degrees North", ["way/884007908"]),
    "mount-spokane": ("Mt. Spokane", ["way/1263733813"]),
}
CREDIT = {
    "attribution": "Data from OpenSkiData / OpenSkiMap.org, c OpenStreetMap contributors (ODbL), Skimap.org, Who's On First, c Mapterhorn",
    "license": "https://opendatacommons.org/licenses/odbl/1-0/",
    "source": "https://openskidata.org/",
}
TABLES = {"runs": "runs_linestring", "lifts": "lifts_linestring", "stations": "spots_point"}


def decode(blob, point=False):
    """Read WGS84 GeoPackage Point/LineString with optional Z, ISO or EWKB."""
    if blob[:3] != b"GP\x00" or blob[3] & 16:
        raise ValueError("Invalid or empty GeoPackage geometry")
    flags = blob[3]
    srid, = struct.unpack_from("<i" if flags & 1 else ">i", blob, 4)
    if srid != 4326:
        raise ValueError("Expected EPSG:4326")
    offset = 8 + (0, 32, 48, 48, 64)[(flags >> 1) & 7]
    order = "<" if blob[offset] else ">"
    kind, = struct.unpack_from(order + "I", blob, offset + 1)
    expected = 1 if point else 2
    if kind not in (expected, expected + 1000, expected | 0x80000000):
        raise ValueError(f"Unsupported geometry {kind}")
    offset += 5
    if not point:
        count, = struct.unpack_from(order + "I", blob, offset)
        offset += 4
    else:
        count = 1
    fmt = order + ("dd" if kind == expected else "ddd")
    if count < expected or len(blob) != offset + count * struct.calcsize(fmt):
        raise ValueError("Unexpected geometry length")
    coords = []
    for x, y, *z in struct.iter_unpack(fmt, blob[offset:]):
        if not (-180 <= x <= 180 and -90 <= y <= 90):
            raise ValueError("Invalid coordinates")
        coords.append([round(x, 7), round(y, 7), round(z[0], 1) if z and math.isfinite(z[0]) else None])
    return coords


def metrics(coords):
    points = [Point(y, x, z) for x, y, z in coords]
    length = sum(distance_m(a.lat, a.lon, b) for a, b in zip(points, points[1:]))
    source, top, bottom = direction(points)
    if coords[0][:2] == coords[-1][:2]:
        source, top, bottom = "closed_geometry", None, None
    return dict(length_m=round(length, 1), direction_source=source,
                top=[top.lon, top.lat, top.elevation_m] if top else None,
                bottom=[bottom.lon, bottom.lat, bottom.elevation_m] if bottom else None,
                vertical_drop_m=round(top.elevation_m - bottom.elevation_m, 1) if top else None)


def identifier(layer, sources, geometry):
    keys = sorted({f"{s['type']}:{s['id']}" for s in sources})
    if not keys:
        raise ValueError("No upstream source")
    return layer + "-" + hashlib.sha256("|".join(keys).encode() + geometry).hexdigest()[:16]


def extract(db):
    db.row_factory = sqlite3.Row
    resorts = {k: dict(id=k, name=v[0], areas=[], runs=[], lifts=[], stations=[],
                       polygons=[], duplicates=[]) for k, v in AREAS.items()}
    owners = {}
    found = set()
    for r in db.execute("SELECT feature_id,name,sources FROM ski_areas_point WHERE region_codes LIKE '%US-WA%'"):
        sources = json.loads(r["sources"])
        osm = {s["id"] for s in sources if s["type"] == "openstreetmap"}
        for slug, (_, ids) in AREAS.items():
            if osm.intersection(ids):
                found.update(osm)
                owners[r["feature_id"]] = slug
                resorts[slug]["areas"].append(dict(name=r["name"], sources=sources))
    missing = {i for _, ids in AREAS.values() for i in ids} - found
    if missing:
        raise ValueError(f"Review changed area IDs: {missing}")
    seen = {}
    for layer, table in {**TABLES, "polygons": "runs_multipolygon"}.items():
        # Table names are static constants. A run may belong to more than one ski area.
        for row in db.execute(f"SELECT * FROM {table} WHERE region_codes LIKE '%US-WA%' ORDER BY feature_id"):
            ids = (row["ski_area_ids"] or "").split(",")
            slugs = {owners[i] for i in ids if i in owners}
            if not slugs:
                continue
            if layer == "stations":
                if row["spot_type"] != "lift_station":
                    continue
            elif row["status"] != "operating":
                continue
            if layer in ("runs", "polygons") and "downhill" not in row["uses"].split(","):
                continue
            sources = json.loads(row["sources"])
            obj = dict(id=identifier(layer, sources, row["geometry"]), name=row["name"], sources=sources,
                       source_feature_id=row["feature_id"], areas=row["ski_area_names"].split(","))
            if layer == "polygons":
                for slug in slugs:
                    resorts[slug]["polygons"].append(obj)
                continue
            coords = decode(row["geometry"], layer == "stations")
            if layer == "stations":
                obj.update(point=coords[0], position=row["position"], entry=row["entry"], exit=row["exit"])
            else:
                obj.update(coordinates=coords, **metrics(coords))
                if layer == "runs":
                    obj.update(difficulty=row["difficulty"], uses=row["uses"].split(","))
                else:
                    obj.update(lift_type=row["lift_type"], access=row["access"])
            xy = tuple((x, y) for x, y, _ in coords)
            for slug in slugs:
                key = (slug, layer, obj["name"], min(xy, xy[::-1]))
                if key in seen:
                    resorts[slug]["duplicates"].append(dict(kept=seen[key], skipped=obj))
                    continue
                seen[key] = obj["id"]
                resorts[slug][layer].append(obj)
    for resort in resorts.values():
        if not resort["runs"] or not resort["lifts"]:
            raise ValueError(f"Incomplete import: {resort['id']}")
        for layer in TABLES:
            records = resort[layer]
            if len({r["id"] for r in records}) != len(records):
                raise ValueError(f"Source ID collision in {resort['id']} {layer}")
        resort["routes"] = []
    join_triple(resorts["snoqualmie"])
    return resorts


def join_triple(resort):
    """Preserve both named segments but suppress the internal junction in nearby."""
    parts = []
    for osm in ("way/130432048", "way/130432054"):
        part, = [r for r in resort["runs"] if any(s["id"] == osm for s in r["sources"])]
        parts.append(part)
    upper, lower = parts
    if not upper["bottom"] or upper["bottom"] != lower["top"]:
        raise ValueError("Triple 60 geometry changed. Review the junction before refreshing.")
    lines = [p["coordinates"] if p["coordinates"][0] == p["top"] else p["coordinates"][::-1]
             for p in parts]
    coords = lines[0] + lines[1][1:]
    route = dict(id="route-triple-60", name="Triple 60", segments=[p["id"] for p in parts],
                 coordinates=coords, **metrics(coords))
    resort["routes"].append(route)
    for p in parts:
        p["route_id"] = route["id"]


def sample_error(legacy, coords):
    """Worst legacy sample distance to a polyline, using a local tangent plane."""
    def nearest(p):
        scale = 111195 * math.cos(math.radians(p.lat))
        xy = [((x-p.lon)*scale, (y-p.lat)*111195) for x, y, _ in coords]
        best = math.inf
        for (x, y), (u, v) in zip(xy, xy[1:]):
            dx, dy = u-x, v-y
            t = min(1, max(0, -(x*dx+y*dy)/(dx*dx+dy*dy or 1)))
            best = min(best, math.hypot(x+t*dx, y+t*dy))
        return best
    return round(max(nearest(p) for p in legacy.samples), 1)


def compare(resort):
    legacy = build_catalog(read_rows())
    candidates = resort["runs"] + resort["routes"]
    matches, used = [], set()
    for old in legacy.values():
        distances = sorted((sample_error(old, r["coordinates"]), r["id"], r) for r in candidates)
        error, key, best = distances[0]
        close = [k for d, k, _ in distances if d <= 30]
        status = "review" if not close else "ambiguous" if len(close) > 1 else "candidate"
        matches.append(dict(legacy_id=old.id, name=old.name, nearest=best["name"],
                            nearest_id=key, max_error_m=error, within_30m=close, status=status))
        for d, k, candidate in distances:
            if d <= 30:
                used.update(candidate.get("segments", [k]))
    unmatched = [dict(id=r["id"], name=r["name"]) for r in resort["runs"] if r["id"] not in used]
    return dict(legacy_count=len(legacy), counts=dict(Counter(m["status"] for m in matches)),
                matches=matches, unmatched_segments=unmatched)


def build(path, output):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        stamp = db.execute("SELECT last_change FROM gpkg_contents WHERE table_name='runs_linestring'").fetchone()[0]
        resorts = extract(db)
    report = compare(resorts["snoqualmie"])
    snapshot = dict(**CREDIT, source_updated=stamp, resorts=resorts, comparison=report)
    # Finish validation and serialization before replacing a known good snapshot.
    data = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    temp = output.with_suffix(".tmp")
    data = data.replace('},{"id":"', '},\n{"id":"')
    temp.write_text(data+"\n", encoding="utf-8", newline="\n")
    temp.replace(output)
    for slug, resort in resorts.items():
        print(slug, {k:len(resort[k]) for k in (*TABLES, "polygons", "duplicates")},
              Counter(r["direction_source"] for r in resort["runs"]))
    print(report["counts"], "unmatched segments:", len(report["unmatched_segments"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gpkg", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "washington.json")
    args = parser.parse_args()
    build(args.gpkg, args.output)
