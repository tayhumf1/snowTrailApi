"""Stateless, advisory ski-run detection using mapped movement and recent fixes."""
import math
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from catalog import Point, distance_m

State = Literal["IDLE", "AT_TRAILHEAD", "DESCENDING", "PAUSED", "AT_BOTTOM", "ASCENDING"]
Action = Literal["START_RECORDING", "STOP_RECORDING", "NO_ACTION"]
MAX_GAP_S = 10
WINDOW_S = 20


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Fix(Payload):
    timestamp_ms: int = Field(ge=0, le=2**53-1, description="Monotonic milliseconds within a session")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    elevation_m: float = Field(ge=-500, le=9000)
    accuracy_m: float = Field(gt=0, le=100000, description="Horizontal accuracy in meters")


def ordered(fixes):
    return all(a.timestamp_ms < b.timestamp_ms for a, b in zip(fixes, fixes[1:]))


class Session(Payload):
    resort_id: str = Field(min_length=1, max_length=80)
    state: State = "IDLE"
    last_ms: int = Field(ge=0, le=2**53-1)
    history: list[Fix] = Field(max_length=32)
    trail_id: Optional[str] = Field(default=None, max_length=100)
    armed_at: Optional[Fix] = None
    start_elevation_m: Optional[float] = Field(default=None, ge=-500, le=9000)

    @property
    def active(self):
        return self.state in ("DESCENDING", "PAUSED")

    @model_validator(mode="after")
    def check(self):
        if not ordered(self.history) or any(
            not 0 <= self.last_ms - p.timestamp_ms <= WINDOW_S*1000 or p.accuracy_m > 25
            for p in self.history
        ):
            raise ValueError("Invalid session history")
        if self.armed_at and not 0 <= self.last_ms-self.armed_at.timestamp_ms <= 45000:
            raise ValueError("Invalid trailhead time")
        if self.active != (self.start_elevation_m is not None):
            raise ValueError("Active runs require a start elevation")
        return self


class DetectionRequest(Payload):
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "resort_id": "snoqualmie",
        "samples": [
            {"timestamp_ms": 0, "lat": 47.4104251, "lon": -121.4223307, "elevation_m": 1124.4, "accuracy_m": 5},
            {"timestamp_ms": 2000, "lat": 47.4102508, "lon": -121.4223415, "elevation_m": 1119.4, "accuracy_m": 5},
            {"timestamp_ms": 4000, "lat": 47.4101128, "lon": -121.4223039, "elevation_m": 1115.9, "accuracy_m": 5}
        ]
    }]})
    resort_id: str = Field(min_length=1, max_length=80)
    samples: list[Fix] = Field(min_length=1, max_length=60)
    context: Optional[Session] = None

    @model_validator(mode="after")
    def check(self):
        if not ordered(self.samples):
            raise ValueError("Samples must be strictly increasing")
        if self.context and self.context.resort_id != self.resort_id:
            raise ValueError("Start a new session when changing resorts")
        return self


class Detection(Payload):
    state: State
    recommended_action: Action
    action_id: Optional[str]
    reason: str
    trail: Optional[str]
    trail_id: Optional[str]
    lift: Optional[str]
    vertical_descent_m: Optional[float]
    ignored_samples: int
    context: Session


def separation(a, b):
    return distance_m(a.lat, a.lon, Point(b.lat, b.lon, None))


def near(p, xyz, radius):
    return xyz is not None and distance_m(p.lat, p.lon, Point(xyz[1], xyz[0], None)) <= radius


def project(p, line):
    """Distance to polyline and distance along it in the direction of travel."""
    scale = 111195 * math.cos(math.radians(p.lat))
    xy = [((lon-p.lon)*scale, (lat-p.lat)*111195) for lon, lat, _ in line]
    best = (math.inf, 0)
    length = 0
    for (x, y), (u, v) in zip(xy, xy[1:]):
        dx, dy = u-x, v-y
        size = math.hypot(dx, dy)
        if size:
            t = max(0, min(1, -(x*dx+y*dy)/size**2))
            best = min(best, (math.hypot(x+t*dx, y+t*dy), length+t*size))
            length += size
    return best


def match(lines, window, ascending=False, trailhead=None):
    matches = []
    for line in lines:
        origin = line["bottom" if ascending else "top"]
        if not origin or (trailhead and not near(trailhead, origin, 45)):
            continue
        coords = line["coordinates"]
        if coords[0] != origin:
            coords = coords[::-1]
        # Reject distant lines before projecting the rest of the window.
        end_error, end = project(window[-1], coords)
        if end_error > 30:
            continue
        start_error, start = project(window[0], coords)
        if start_error > 35 or end-start < 20:
            continue
        mid_error, mid = project(window[len(window)//2], coords)
        if mid_error <= 30 and start-5 <= mid <= end+5:
            matches.append((end_error*2 + mid_error + start_error, line["id"], line))
    return min(matches)[2] if matches else None


def sustained(window, sign):
    a, b = window[0], window[-1]
    seconds = (b.timestamp_ms-a.timestamp_ms)/1000
    if len(window) < 3 or seconds < 4:
        return False
    delta = sign*(b.elevation_m-a.elevation_m)
    moves = sum(sign*(q.elevation_m-p.elevation_m) > 0.25 for p, q in zip(window, window[1:]))
    return (delta >= 8 and moves >= 2 and
            separation(a, b) >= max(24, seconds*(1 if sign > 0 else 2.2),
                                    a.accuracy_m + b.accuracy_m))


def stationary(history, seconds):
    p = history[-1]
    still = []
    for fix in reversed(history):
        if not near(fix, [p.lon, p.lat], 10):
            break
        still.append(fix)
    return len(still) >= 3 and p.timestamp_ms-still[-1].timestamp_ms >= seconds*1000


def update(ctx, runs, resort):
    history = ctx.history
    p = history[-1]
    window = [f for f in history if p.timestamp_ms-f.timestamp_ms <= 12000]
    if sustained(window, 1):
        lift = match(resort["lifts"], window, ascending=True)
        if lift:
            ctx.armed_at = None
            ctx.state, ctx.trail_id = "ASCENDING", None
            return "uphill_on_lift", lift["name"]

    if ctx.active:
        if stationary(history, 6):
            ctx.state = "PAUSED"
            trail = runs.get(ctx.trail_id)
            bases = [l["bottom"] for l in resort["lifts"]] + [
                s["point"] for s in resort["stations"] if s["position"] == "bottom"]
            at_base = any(near(p, base, 65) for base in bases)
            # Some mapped runs end before the lift queue. Require a longer dwell
            # and no nearby downhill continuation for this wider base zone.
            near_queue = (stationary(history, 18) and any(near(p, b, 125) for b in bases)
                          and not any(near(p, r["top"], 50) for r in runs.values()))
            if (stationary(history, 12) and (at_base or near_queue) and trail
                    and near(p, trail["bottom"], 45) and ctx.start_elevation_m-p.elevation_m >= 15):
                ctx.state = "AT_BOTTOM"
                return "stopped_at_lift_base", None
            return "stationary_during_run", None
        if sustained(window, -1):
            trail = match(runs.values(), window)
            if trail:
                ctx.trail_id = trail["id"]
            ctx.state = "DESCENDING"
            return "downhill_motion", None
        return "holding_run", None

    if ctx.armed_at and sustained(window, -1):
        trail = match(runs.values(), window, trailhead=ctx.armed_at)
        if trail:
            ctx.state, ctx.trail_id = "DESCENDING", trail["id"]
            ctx.start_elevation_m = ctx.armed_at.elevation_m
            ctx.armed_at = None
            return "downhill_from_trailhead", None
    if ctx.state == "AT_BOTTOM" and ctx.trail_id in runs and near(p, runs[ctx.trail_id]["bottom"], 45):
        return "still_at_bottom", None
    ctx.trail_id = None
    if any(near(p, trail["top"], 40) for trail in runs.values()):
        if not ctx.armed_at or stationary(history, 4):
            ctx.armed_at = p
        ctx.state = "AT_TRAILHEAD"
        return "near_trailhead", None
    ctx.state = "IDLE"
    return "no_confirmed_motion", None


def detect(request, resort):
    runs = {r["id"]: r for r in resort["routes"] + resort["runs"]
            if r["top"] and not r.get("route_id")}
    ctx = (request.context.model_copy(deep=True) if request.context else
           Session(resort_id=request.resort_id, last_ms=0, history=[]))
    initial = ctx.active
    reason, lift, ignored = "no_new_samples", None, 0
    transition = None
    descent = None
    for i, p in enumerate(request.samples):
        if (request.context or i) and p.timestamp_ms <= ctx.last_ms:
            ignored += 1
            continue
        ctx.last_ms = p.timestamp_ms
        if ctx.armed_at and p.timestamp_ms-ctx.armed_at.timestamp_ms > 45000:
            ctx.armed_at = None
        if ctx.history and p.timestamp_ms-ctx.history[-1].timestamp_ms > MAX_GAP_S*1000:
            ctx.history.clear()
            ctx.armed_at = None
            if not ctx.active:
                ctx.state, ctx.trail_id = "IDLE", None
        ctx.history = [f for f in ctx.history if p.timestamp_ms-f.timestamp_ms <= WINDOW_S*1000]
        if p.accuracy_m > 25:
            ignored += 1
            if transition is None:
                reason = "poor_accuracy"
            continue
        if ctx.history:
            prev = ctx.history[-1]
            dt = (p.timestamp_ms-prev.timestamp_ms)/1000
            if (dt < 0.75 or separation(prev, p) > 45*dt+10 or
                    abs(p.elevation_m-prev.elevation_m) > 20*dt+5):
                ignored += 1
                if transition is None:
                    reason = "too_frequent_or_implausible"
                continue
        ctx.history.append(p)
        was_active = ctx.active
        reason, lift = update(ctx, runs, resort)
        if ctx.start_elevation_m is not None:
            descent = round(max(0.0, ctx.start_elevation_m-p.elevation_m), 1)
        if was_active != ctx.active:
            transition = p.timestamp_ms
            if not ctx.active:
                ctx.start_elevation_m = None
                ctx.history = [p]
    action = "NO_ACTION"
    if initial != ctx.active:
        action = "START_RECORDING" if ctx.active else "STOP_RECORDING"
    trail = runs.get(ctx.trail_id)
    return Detection(state=ctx.state, recommended_action=action,
                     action_id=f"{ctx.resort_id}:{transition}:{action}" if action != "NO_ACTION" else None,
                     reason=reason, trail=trail["name"] if trail else None, trail_id=ctx.trail_id,
                     lift=lift, vertical_descent_m=descent, ignored_samples=ignored, context=ctx)
