# Run detection for Android

POST /v2/detect-run accepts JSON and returns a recommendation. The API has no connection to the camera. Existing routes and Render commands are unchanged. Use the example in /docs or send this first request.

```json
{
  "resort_id": "snoqualmie",
  "samples": [
    {"timestamp_ms":0,"lat":47.4104251,"lon":-121.4223307,"elevation_m":1124.4,"accuracy_m":5},
    {"timestamp_ms":2000,"lat":47.4102508,"lon":-121.4223415,"elevation_m":1119.4,"accuracy_m":5},
    {"timestamp_ms":4000,"lat":47.4101128,"lon":-121.4223039,"elevation_m":1115.9,"accuracy_m":5}
  ]
}
```

The response for this simulated descent includes DESCENDING, START_RECORDING, trail Triple 60, net vertical_descent_m 8.5, action_id snoqualmie:4000:START_RECORDING and a context object.

## Session protocol

1. Start a session with the selected resort ID and no context. Send 1-60 ordered samples, ideally one fresh fix per second. Use milliseconds from the same monotonic clock throughout. Report horizontal accuracy in meters and a consistent altitude reference. The detector uses altitude changes. Missing elevations, invalid ranges, duplicate times within a request and foreign resort contexts return 422. Unknown resorts return 404.
2. Send the last returned context unchanged with the next batch. Serialize requests per session. Overlapping old fixes are ignored. Preserve the context through pauses and connectivity interruptions. Start fresh after changing resorts, device reboot or an intentional session reset. Do not reuse contexts between riders. The server stores no session. Context contains recent GPS locations, so transmit over HTTPS and avoid logging request and response bodies.
3. The action describes the net change between incoming and outgoing recording intent. DESCENDING and PAUSED mean the detector wants recording. Other states are IDLE, AT_TRAILHEAD, AT_BOTTOM and ASCENDING. A batch spanning an entire run can return NO_ACTION. Use small live batches. Do not issue camera commands for historical replays.
4. Deduplicate action_id within a session. A retry with the original input can repeat an action. Reconcile with actual camera status and retry failed Bluetooth operations on the phone. Only stop recordings this app started. A manual override should take precedence. Keep a manual stop available during signal loss. This server endpoint requires connectivity and cannot provide offline control.
5. Treat trail and lift as best estimates. The selected trail can change during a run. The last matched trail can persist during a gap. Null means no identification. vertical_descent_m is net loss from the armed elevation, available during the run and on the finishing fix. reason describes the latest sample decision. ignored_samples counts replayed or rejected fixes.

## Provisional rules

- Reject horizontal accuracy worse than 25 m, intervals below 750 ms and implausible jumps. A gap over 10 seconds resets movement evidence while preserving an active recording.
- A point within 40 m of a classified start arms the detector for up to 45 seconds. A start requires at least three observations, four seconds, 8 m of elevation loss, 24 m displacement and at least 2.2 m/s average displacement speed. Position accuracy can raise the displacement threshold. Early, middle and late points must progress along a mapped downhill line. A flat approach can delay or prevent the start.
- Six seconds within 10 m indicates a pause. To finish, require at least 15 m of net descent, a stop within 45 m of the matched bottom and 12 seconds of dwell within 65 m of a lift base. For a base within 125 m require 18 seconds of dwell and no mapped start within 50 m. Dwell measures time stationary around the current fix. Confirmed uphill motion along a mapped lift also ends recording.
- A segment can end mid-mountain. Stops away from lift bases can leave recording active until the next lift ride or manual stop. Crowded junctions, GPS drift, sparse stations and short or shallow runs can cause errors. These heuristics have not been validated on real ski tracks. Run in logging-only mode first, with the rider's consent.

## Testing

Install requirements-dev.txt and run `python -m unittest -v`. Run `python replay_runs.py` for one synthetic route per resort at 8 m/s with a 20-second ending pause. These simulations use map elevations and ideal positions. They measure software behavior, not field accuracy. Before enabling automatic control, compare timestamps against rider-labeled starts, pauses, stops and lift rides on real tracks.

The existing Washington attribution and database license in WASHINGTON.md apply to displayed map data and trail information.
