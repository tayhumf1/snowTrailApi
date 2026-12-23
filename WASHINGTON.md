# Washington resort catalog

The December 23, 2026 UTC OpenSkiData snapshot is bundled in washington.json. There is no new service, build command, database or runtime dependency. All existing endpoints continue to use the original CSV and terrain settings. Run the tests with Python 3.11–3.13 after installing requirements-dev.txt.

## Android API

- GET /v2/resorts returns IDs and counts. Use the ID as the resort_id below.
- GET /v2/resorts/{resort_id}/map returns runs, routes, lifts, stations, polygon references and duplicate decisions for offline use. Coordinate arrays are [longitude, latitude, elevation_m]. Elevations may be null. Preserve the source order of each polyline. Use top and bottom for orientation.
- GET /v2/resorts/snoqualmie/endpoints/nearby?lat=47.4104251&lon=-121.4223307&radius_m=40&role=top returns a matches array, sorted by horizontal distance. Omit role for both ends. Radius is above zero and at most 2000 m. An unknown resort returns 404. Invalid parameters return 422.
- GET /v2/resorts/snoqualmie/comparison returns all 155 legacy comparisons and 23 unmatched imported segments in this release.

Cache a full resort map together with its source_updated timestamp. Treat feature IDs as snapshot-specific. Use sources to reconcile later versions, since multiple features may share a source. IDs for /v1 remain unchanged. No camera commands, GPS tracking, or live operating conditions are provided.

## What the data covers

| Resort ID | Downhill segments | With direction | Lifts | Station points |
|---|---:|---:|---:|---:|
| snoqualmie | 157 | 131 | 26 | 27 |
| crystal-mountain | 133 | 126 | 11 | 20 |
| stevens-pass | 107 | 83 | 14 | 9 |
| mount-baker | 64 | 57 | 10 | 17 |
| white-pass | 62 | 55 | 8 | 4 |
| mission-ridge | 66 | 62 | 7 | 3 |
| 49-north | 88 | 83 | 7 | 1 |
| mount-spokane | 61 | 58 | 8 | 2 |
| Total | 738 | 655 | 91 | 83 |

A signed run may span several segments. Station points are incomplete. The lift count includes surface lifts. No boarding or alighting permission should be inferred from a missing station or flag. Status is a mapping attribute and does not indicate current openings. Polygon-only features are recorded as references, without line metrics. Same-name features with identical horizontal geometry in either direction are collapsed within a layer and resort, with skipped records retained in duplicates.

Length is distance along the horizontal path. Vertical drop is the endpoint elevation difference, not cumulative descent. We use the existing 20 m relief and profile checks. The other 83 segments have no inferred direction and are omitted from nearby. Only Triple 60 has an explicit combined route. Its 25 vertices span Triple 60 Face and Triple 60. Nearby excludes the two internal segment endpoints. Offline clients should skip runs with route_id when testing endpoint proximity and use routes instead. Other segment boundaries can occur mid-run. Wait for motion evidence before deciding to record.

## Snoqualmie review

Alpental, Three Summits and Summit West are grouped using their upstream OSM IDs. Each legacy sample is projected onto the closest edge of each candidate line in a local metric plane. A candidate must pass within 30 m of every sample. The largest of those distances is max_error_m. The heuristic does not prove a name match, direction or one-to-one correspondence. The source data has not been field verified.

- 130 legacy records have exactly one candidate. Examples of changed labels include Schluct to Schlucht and Silver Fir to Silver Fir Face.
- 9 have several candidates. Inspect within_30m for their IDs.
- 16 have none. Review Upper Return Trail, High Traverse, Rock Face, Brownie Bowl, Sharon Bowl, Trail_388295191, Upper Snake Dance, Side hits, Central to West Upper Crossover, West to Central Upper Crossover, East Crossover, Milwaukee Ridge, Chickamin, Wildside, Beaver Lake and Wildside Cat Track.
- 23 imported segments have no qualifying legacy match. These include Vic's, unnamed paths and sections of split crossovers. Do not count all 23 as new trails.

## Refresh

1. Download the [OpenSkiData GeoPackage](https://tiles.openskimap.org/openskidata.gpkg) outside the repository. The [provider](https://openskidata.org/) permits automated downloads at most once per day. Do not use its hosted vector tiles.
2. Run `python import_ski.py /path/to/openskidata.gpkg`. The importer reads SQLite in read-only mode and replaces washington.json only after building and validating the snapshot. The optional --output flag writes a separate candidate for inspection.
3. Run `python -m unittest -v`, review the changed counts and geographic matches, update this release summary and commit the snapshot. Restart the API to load it. Refreshes are manual. A source ID change or altered Triple 60 junction requires review.

## Data license and display

The derived Washington database is provided under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Keep the attribution and license with redistributed data, offer the derived database under the same license, and show the credit in the app wherever this data is displayed.

Data from OpenSkiData / OpenSkiMap.org, © OpenStreetMap contributors (ODbL), Skimap.org, Who's On First, © Mapterhorn

[Source and attribution](https://openskidata.org/#license) · [OpenStreetMap](https://www.openstreetmap.org/copyright) · [Who's On First](https://whosonfirst.org/docs/licenses/) · [Mapterhorn](https://mapterhorn.com/attribution)
