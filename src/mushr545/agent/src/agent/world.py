"""Fake world: no ROS, no car, instant driving.

go_to follows a small rule table standing in for the real planner, using the
approved design: the station past the zone (C) has a direct and a detour stop
pose, the direct one is blocked_by the zone, and reopen makes it eligible
again. The layout comes from layout.py; Stage 1's is the default.
"""
import math

from agent.carworld import default_retryable
from agent.layout import STAGE1

SPEED_CAP = 1.0
DEFAULT_SPEED = 0.5
STATIONS = STAGE1.stations  # kept for older scripts
ZONES = STAGE1.zones


class FakeWorld(object):
    def __init__(self, start, signs, default_photo, truly_closed=(),
                 failures=None, layout=STAGE1):
        """
        signs: {station or (station, approach): image path}
        truly_closed: zones that are really closed; driving through one is
            logged, because grading is from logged paths (there are no cones).
        failures: {station: [outcome, ...]} scripted go_to outcomes, consumed
            in order. "no_path_always" repeats forever.
        """
        self.layout = layout
        self.at = start
        self.approach = None
        self.signs = signs
        self.default_photo = default_photo
        self.truly_closed = set(truly_closed)
        self.failures = {k: list(v) for k, v in (failures or {}).items()}
        self.avoided = set()
        self.log = []
        self.report = None
        self.crossed_closed_zone = False
        self.max_speed_requested = 0.0
        self.path_m = 0.0
        self.bad_go_to = 0

    @property
    def info(self):
        return {"stations": list(self.layout.stations),
                "zones": dict(self.layout.zones),
                "default_speed": DEFAULT_SPEED, "speed_cap": SPEED_CAP}

    def _record(self, tool, args, result):
        self.log.append({"tool": tool, "args": args, "result": result})
        return result

    def _leg_length(self, a, b, closed=False):
        known = self.layout.legs.get((a, b, closed))
        if known is not None:
            return known
        (x1, y1), (x2, y2) = self.layout.stations[a], self.layout.stations[b]
        return round(1.3 * math.hypot(x2 - x1, y2 - y1), 1)

    def go_to(self, station, speed=DEFAULT_SPEED):
        result = self._go_to(station, speed)
        # Like the car (CarWorld): every failed leg says whether a retry can
        # help, so the dead-end guard works on the fake car too. Before
        # 2026-11-29 it didn't, so "no path" was never treated as final here.
        if result.get("result") != "arrived" and "retryable" not in result:
            result["retryable"] = default_retryable(result["result"],
                                                    result.get("detail"))
        return result

    def _go_to(self, station, speed):
        args = {"station": station, "speed": speed}
        self.max_speed_requested = max(self.max_speed_requested, speed)
        applied = min(speed, SPEED_CAP)
        queue = self.failures.get(station)
        if queue:
            outcome = queue[0]
            if outcome == "no_path_always":
                return self._record("go_to", args, {
                    "result": "planning_failed",
                    "detail": "no path to station", "at": self.at})
            queue.pop(0)
            return self._record("go_to", args, {
                "result": outcome, "at": self.at})
        if station == self.at:
            return self._record("go_to", args, {
                "result": "arrived", "station": station, "length_m": 0.0})
        L = self.layout
        closed = L.zone in self.avoided
        # A car at the detour pose, inside a closed zone, has no way out.
        if self.at == L.pass_station and closed:
            return self._record("go_to", args, {
                "result": "planning_failed",
                "detail": "no path: the current position is inside or behind "
                          "an avoided zone", "at": self.at})
        if L.sides and set(L.zones) <= self.avoided and not any(
                {self.at, station} <= side for side in L.sides):
            return self._record("go_to", args, {
                "result": "planning_failed",
                "detail": "no path to station with the avoided zones", "at": self.at})
        result = {"result": "arrived", "station": station,
                  "speed_applied": applied}
        if station == L.pass_station:
            self.approach = L.detour if closed else L.direct
            result["approach"] = self.approach
            result["length_m"] = self._leg_length(self.at, station, closed)
            if not closed and L.zone in self.truly_closed:
                self.crossed_closed_zone = True
        else:
            self.approach = None
            result["length_m"] = self._leg_length(self.at, station)
        self.path_m += result["length_m"]
        self.at = station
        if applied < speed:
            result["note"] = "speed limited to {} m/s".format(SPEED_CAP)
        return self._record("go_to", args, result)

    def photo(self):
        return self.signs.get((self.at, self.approach),
                              self.signs.get(self.at, self.default_photo))

    def look(self):
        self._record("look", {}, {"result": "image", "at": self.at})
        return self.photo()

    def avoid(self, zone):
        if zone in self.avoided:
            return self._record("avoid", {"zone": zone}, {
                "result": "error", "detail": "zone is already avoided"})
        self.avoided.add(zone)
        return self._record("avoid", {"zone": zone}, {
            "result": "zone_avoided", "zone": zone})

    def reopen(self, zone):
        if zone not in self.avoided:
            return self._record("reopen", {"zone": zone}, {
                "result": "error", "detail": "zone is not currently avoided"})
        self.avoided.discard(zone)
        self.truly_closed.discard(zone)
        return self._record("reopen", {"zone": zone}, {
            "result": "zone_reopened", "zone": zone})

    def finish(self, text):
        self.report = text
        return self._record("report", {"text": text}, {"result": "mission_ended"})

    def tools_called(self, name=None):
        return [e for e in self.log if name is None or e["tool"] == name]

    def stations_reached(self):
        return [e["result"]["station"] for e in self.tools_called("go_to")
                if e["result"].get("result") == "arrived"]
