"""Replay idealized 1 Hz descents. No network, hardware or real rider data."""
from catalog import Point, distance_m
from detector import DetectionRequest, Fix, detect
from resorts import RESORTS


def resample(run, speed=8):
    coords = run["coordinates"]
    if coords[0] != run["top"]:
        coords = coords[::-1]
    pos = 0.0
    target = 0
    for (x, y, z), (u, v, w) in zip(coords, coords[1:]):
        length = distance_m(y, x, Point(v, u, None))
        while length and target < pos+length:
            f = (target-pos)/length
            yield x+f*(u-x), y+f*(v-y), z+f*(w-z)
            target += speed
        pos += length
    yield coords[-1]


def replay(resort, run):
    samples = list(resample(run))
    samples += [samples[-1]]*20
    ctx = None
    for i, (x, y, z) in enumerate(samples):
        fix = Fix(lat=y, lon=x, elevation_m=z, accuracy_m=5, timestamp_ms=i*1000)
        result = detect(DetectionRequest(resort_id=resort["id"], samples=[fix], context=ctx), resort)
        ctx = result.context
        yield result


if __name__ == "__main__":
    for resort in RESORTS.values():
        # Longest eligible named line per resort, favor the joined route at Snoqualmie.
        runs = [r for r in resort["runs"] if r["top"] and r["name"] and
                not r.get("route_id") and all(c[2] is not None for c in r["coordinates"])]
        run = (resort["routes"] or sorted(runs, key=lambda r: -r["length_m"]))[0]
        actions = [(i, d.recommended_action, d.trail) for i, d in enumerate(replay(resort, run))
                   if d.recommended_action != "NO_ACTION"]
        print(resort["id"], run["name"], actions)
