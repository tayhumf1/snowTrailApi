# SnowTrail API · Snoqualmie

FastAPI extension for Android clients. Python 3.11 recommended. From the project directory, in a virtual environment:

```sh
python -m pip install -r requirements-dev.txt
python -m unittest -v
python fetch_terrain.py
python -m uvicorn app:app --port 8000
```

Open http://127.0.0.1:8000/docs. An Android emulator can reach the host at 10.0.2.2. Use HTTPS for a deployed client. The Render blueprint fetches terrain during builds. For an existing manually configured Render service use the build command in render.yaml. No deployment is required for local testing.

## Android contract

- GET /v1/trails returns the full catalog in a JSON array. Cache this for offline use. IDs are stable across CSV reordering and elevation refreshes, but change when the name or sampled geometry changes.
- GET /v1/trails/{trail_id} returns one object or 404.
- GET /v1/endpoints/nearby?lat=47.4104251&lon=-121.4223307&radius_m=40&role=top returns matches in increasing horizontal distance. Omit role for both ends, or specify top or bottom. Radius defaults to 40 meters, above 0 and at most 2000. Invalid parameters return 422. No candidates returns [].
- GET /closest_trail retains the original midpoint search and string coordinates.

Example without the terrain file:

```json
[
  {
    "trail_id": "f5036bb5d63a528b",
    "name": "Triple 60",
    "role": "top",
    "point": {
      "lat": 47.4104251,
      "lon": -121.4223307,
      "elevation_m": null
    },
    "distance_m": 0.0,
    "direction_source": "map_estimate"
  }
]
```

Coordinates are decimal degrees. Samples follow source order and are sparse reference points, not complete paths. Top and bottom are both null for unknown or closed geometry. A match means proximity only. The app should check movement and GPS accuracy separately. A segment can end partway down a ski run. Never interpret a single match as a recording command.

## Data quality

162 CSV rows become 156 distinct segments after removing six duplicates. Triple 60's two connected segments are combined, preserving both difficulty levels. The resulting 155 entries include five closed geometries. Other identically named segments are kept separate. Names are not IDs.

Without terrain, three directions (Triple 60, Holiday and Gallery) are estimates from the [Summit Central map](https://cdn.sanity.io/files/8ts88bij/summit/15c89dd9f99809c4402546e0e88e97b96e65c4e5.jpg) and the CSV endpoint layout. These are not GPS-verified. The remainder are unknown or closed. Verify sample locations against recorded tracks before automating a camera.

The optional local terrain file N47W122.hgt is a 3601 × 3601 big-endian height grid. Keep it out of Git. The downloader retrieves one public tile, never device positions. Restart after refreshing. A failed download leaves an existing tile intact. If unavailable, skip the download to run in map-only mode. Render builds require a successful download.

Terrain estimates use the nearest grid sample. The higher endpoint is labeled top only with at least 20 m of relief, no conflicting map direction and no interior sample more than 20 m outside the endpoint elevation range. This provisional threshold trades coverage for fewer false matches. Elevations in meters can be null. Unresolved entries do not appear in nearby results. No field verification has been performed.

Elevation data from [Mapzen Terrain Tiles](https://www.mapzen.com/blog/terrain-tile-service/), via AWS Open Data. See [source attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) for downstream display. Trail samples come from the existing repository.

Run the dependency-free checks with `python -m unittest -v test_catalog`. HTTP tests use a fixed map-only catalog. After fetching terrain, inspect the printed source counts and confirm results against known runs.


## Washington expansion

See [WASHINGTON.md](WASHINGTON.md) for the separate /v2 offline maps, lift data, nearby lookup, source credits, import instructions and Snoqualmie comparison.
