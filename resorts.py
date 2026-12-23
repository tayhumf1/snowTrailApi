"""Read-only access to the independently generated Washington snapshot."""
import json
from catalog import ROOT, Point, distance_m

SNAPSHOT = json.loads((ROOT / "washington.json").read_text(encoding="utf-8"))
RESORTS = SNAPSHOT["resorts"]
INFO = {k: SNAPSHOT[k] for k in ("source_updated", "source", "license", "attribution")}


def summaries():
    return [dict(id=r["id"], name=r["name"], segments=len(r["runs"]),
                 lifts=len(r["lifts"]), stations=len(r["stations"]),
                 classified_segments=sum(bool(run["top"]) for run in r["runs"]))
            for r in RESORTS.values()]


def candidates(resort, lat, lon, radius_m, role=None):
    """Line endpoints are candidates only, including mid-mountain junctions."""
    hits = []
    for layer in ("routes", "runs"):
        for run in resort[layer]:
            if run.get("route_id"):
                continue
            for end in ("top", "bottom"):
                if not run[end] or (role and role != end):
                    continue
                x, y, z = run[end]
                d = distance_m(lat, lon, Point(y, x, z))
                if d <= radius_m:
                    hits.append(dict(id=run["id"], name=run["name"], role=end,
                                     kind="route" if layer == "routes" else "segment",
                                     point=dict(lat=y, lon=x, elevation_m=z),
                                     direction_source=run["direction_source"], distance_m=round(d, 2)))
    return sorted(hits, key=lambda h: (h["distance_m"], h["id"], h["role"]))
