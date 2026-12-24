import math
from typing import Optional

from fastapi import FastAPI, HTTPException, Query

from detector import Detection, DetectionRequest, detect
from resorts import INFO, RESORTS, SNAPSHOT, candidates, summaries
from catalog import Match, Role, Trail, build_catalog, nearby, read_rows, read_tile

app = FastAPI(title="SnowTrail API", version="1.0.0")
trails = read_rows()
catalog = build_catalog(trails, read_tile())


@app.get("/v1/trails")
def list_trails() -> list[Trail]:
    """Offline catalog including unresolved segments. Samples follow CSV order."""
    return list(catalog.values())


@app.get("/v1/trails/{trail_id}")
def get_trail(trail_id: str) -> Trail:
    if trail_id not in catalog:
        raise HTTPException(status_code=404, detail="Trail not found")
    return catalog[trail_id]


@app.get("/v1/endpoints/nearby")
def nearby_endpoints(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_m: float = Query(40, gt=0, le=2000),
    role: Optional[Role] = None,
) -> list[Match]:
    """All candidate trail endpoints within the radius, nearest first. No motion inference."""
    return nearby(catalog.values(), lat, lon, radius_m, role)


def haversine(lat1, lon1, lat2, lon2):
    R = 6371  # Earth radius in km
    phi1, phi2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = math.radians(float(lat2) - float(lat1))
    dlambda = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return 2*R*math.atan2(math.sqrt(a), math.sqrt(1-a))

@app.get("/closest_trail")
def closest_trail(lat: float = Query(...), lon: float = Query(...)):
    closest = None
    min_dist = float("inf")

    for trail in trails:
        # Compare against midpoint (you can change to start/end)
        dist = haversine(lat, lon, trail["Mid Lat"], trail["Mid Lon"])
        if dist < min_dist:
            min_dist = dist
            closest = trail

    return {
        "Trail Name": closest["Trail Name"],
        "Difficulty": closest["Difficulty"],
        "Start": [closest["Start Lat"], closest["Start Lon"]],
        "Mid": [closest["Mid Lat"], closest["Mid Lon"]],
        "End": [closest["End Lat"], closest["End Lon"]],
        "Distance_km": round(min_dist, 3)
    }


def resort_by_id(resort_id: str):
    if resort_id not in RESORTS:
        raise HTTPException(404, detail="Resort not found")
    return RESORTS[resort_id]


@app.get("/v2/resorts")
def list_resorts():
    """Downloadable resort IDs and segment counts."""
    return {**INFO, "resorts": summaries()}


@app.get("/v2/resorts/{resort_id}/map")
def resort_map(resort_id: str):
    """Offline map. Coordinate arrays use [longitude, latitude, elevation_m]."""
    return {**INFO, **resort_by_id(resort_id)}


@app.get("/v2/resorts/{resort_id}/endpoints/nearby")
def resort_endpoints(
    resort_id: str,
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_m: float = Query(40, gt=0, le=2000),
    role: Optional[Role] = None,
):
    """Candidates only. Segment boundaries can occur during a descent."""
    hits = candidates(resort_by_id(resort_id), lat, lon, radius_m, role)
    return {**INFO, "matches": hits}


@app.get("/v2/resorts/snoqualmie/comparison")
def snoqualmie_comparison():
    """Legacy samples compared with imported line geometry."""
    return {**INFO, **SNAPSHOT["comparison"]}


@app.post("/v2/detect-run", response_model=Detection)
def detect_run(request: DetectionRequest):
    """Return a recording recommendation. Echo context on the next request.

    Send fresh, time-ordered fixes. No session or location data is saved by this handler.
    """
    return detect(request, resort_by_id(request.resort_id))
