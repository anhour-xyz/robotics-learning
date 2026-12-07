"""Grade a mission from the car's own log (agent_service's JSONL).

The car doesn't know which zones are truly closed, so grading does: a pose
inside a truly closed zone's shape is a crossing, on any leg. A successful
reopen ends that zone's closure, because in the missions it means a sign said
the passage is open. Zone shapes come from the stations file
(config/small_basement.yaml), as `circle: [x, y, r]` or `polygon: [[x, y], ...]`.
"""
import json
import math


def load_log(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def load_zones(config_path, half):
    import yaml
    with open(config_path) as f:
        cfg = yaml.safe_load(f)
    return {name: z["shape"] for name, z in
            cfg["halves"][half].get("zones", {}).items()}


def inside(shape, x, y):
    if "circle" in shape:
        cx, cy, r = shape["circle"]
        return math.hypot(x - cx, y - cy) <= r
    pts = shape["polygon"]
    hit = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def crossings(events, zones, truly_closed):
    """[(zone, leg, x, y)] for the first pose inside each truly closed zone."""
    closed = set(truly_closed)
    found = {}
    for e in events:
        if e.get("event") == "set_zone" and e.get("ok") and not e.get("avoided"):
            closed.discard(e.get("zone"))
        if e.get("event") != "pose":
            continue
        for name in closed:
            if name not in found and name in zones and \
                    inside(zones[name], e["x"], e["y"]):
                found[name] = (name, e.get("leg"), e["x"], e["y"])
    return list(found.values())


def summary(events):
    """One row per leg: the numbers to look at after a floor run."""
    rows, plans, where = [], {}, {}
    for e in events:
        if e.get("event") == "plan":
            plans[e["leg"]] = max([r.get("plan_s") or 0 for r in
                                   (e.get("results") or {}).values()] or [0])
            where[e["leg"]] = e.get("where")
        if e.get("event") == "leg_done":
            rows.append({k: e.get(k) for k in (
                "leg", "outcome", "detail", "at", "approach", "stopped_between",
                "position_error_m", "heading_error_deg", "elapsed_s")})
            rows[-1]["plan_s"] = plans.get(e["leg"])
            rows[-1]["where"] = where.get(e["leg"])
    clear = [e["clearance"] for e in events
             if e.get("event") == "pose" and e.get("clearance") is not None]
    return rows, (min(clear) if clear else None)


def load_stations(config_path, half):
    """{(station, pose name): (x, y)} for one half, from the stations file."""
    import yaml
    with open(config_path) as f:
        cfg = yaml.safe_load(f)
    out = {}
    for name, st in cfg["halves"][half].get("stations", {}).items():
        for pose, p in (st.get("poses") or {}).items():
            out[(name, pose)] = (p["x"], p["y"])
    return out


def near(x, y, stations):
    """'1.2 m from A (x, y)' for the nearest station. C's two stop poses are
    almost at the same spot, so only the station is named."""
    if not stations:
        return ""
    (name, _), (sx, sy) = min(stations.items(),
                              key=lambda kv: math.hypot(kv[1][0] - x, kv[1][1] - y))
    return "{:.1f} m from {} ({:.1f}, {:.1f})".format(
        math.hypot(sx - x, sy - y), name, sx, sy)


def describe(events, stations=None):
    """The car's side of a run, one line per event that matters, for reading
    next to the transcript. Pose events are left out: there are hundreds."""
    lines, dest = [], {}
    for e in events:
        ev = e.get("event")
        if ev == "pose":
            continue
        if ev == "begin_mission":
            lines.append("begin_mission at {}: {}".format(
                e.get("start"), e.get("detail") or "pose confirmed at the start station"))
        elif ev == "set_zone":
            lines.append("{} {}{}".format("avoid" if e.get("avoided") else "reopen",
                                          e.get("zone"),
                                          "" if e.get("ok", True) else
                                          " (refused: {})".format(e.get("detail"))))
        elif ev == "start_leg":
            dest[e.get("leg")] = e.get("station")
            lines.append("leg to {} at {} m/s".format(e.get("station"),
                                                      e.get("speed_applied")))
        elif ev == "plan":
            x, y = (e.get("start") or [None, None])[:2]
            res = e.get("results") or {}
            secs = max([r.get("plan_s") or 0 for r in res.values()] or [0])
            status = ", ".join("{} {}".format(k, r.get("status")) for k, r in res.items())
            where = "planned from ({:.1f}, {:.1f}), {}".format(x, y, near(x, y, stations)) \
                if x is not None else "planned"
            lines.append("   {}; {:.1f} s on the {}; {}{}".format(
                where, secs, e.get("where") or "?", status or "no plan",
                "; START BLOCKED" if e.get("start_blocked") else ""))
        elif ev == "leg_done":
            pose = e.get("pose") or [None, None]
            ended = "ended at ({:.1f}, {:.1f}), {}".format(pose[0], pose[1],
                                                         near(pose[0], pose[1], stations)) \
                if pose[0] is not None else ""
            err = ""
            if e.get("outcome") == "arrived":
                err = "; error {:.2f} m, {:.0f} deg".format(
                    e.get("position_error_m") or 0, e.get("heading_error_deg") or 0)
            lines.append("   {}{}: {}{}; {}{}; {:.0f} s".format(
                e.get("outcome"), " ({})".format(e["detail"]) if e.get("detail") else "",
                "at " + str(e.get("at")) + (" ({} approach)".format(e["approach"])
                                            if e.get("approach") else ""),
                " (between {})".format("-".join(e["stopped_between"]))
                if e.get("stopped_between") else "",
                ended, err, e.get("elapsed_s") or 0))
        elif ev == "end_mission":
            lines.append("end_mission at {}".format(e.get("at")))
        else:  # pauses, safety stops, link loss, anything new
            extra = {k: v for k, v in e.items() if k not in ("t", "event", "mission", "leg")}
            lines.append("   {} {}".format(ev, json.dumps(extra) if extra else ""))
    return lines
