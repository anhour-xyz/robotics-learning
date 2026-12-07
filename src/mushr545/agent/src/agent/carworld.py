"""CarWorld: the agent's world on the real stack, in sim or on the car.

It has the same members as FakeWorld, so agent.py runs unchanged. Underneath,
it talks to the car-side agent_service through a client object, specified in
STAGE2_INTERFACE.md. The client hides the transport:

    get_info() -> {"stations": [...], "zones": {name: description},
                   "default_speed": float, "speed_cap": float}
    begin_mission(mission_id, start_station) -> {"ok": bool, "detail": str}
    start_leg(leg_id, station, speed) -> {"accepted": bool, "reason": str,
                                          "speed_applied": float}
    get_leg(leg_id) -> LegState dict ("state", "outcome", "detail", "station",
                       "approach", "at", "length_m", "speed_applied", ...)
    cancel_leg(leg_id, reason) -> {"ok": bool}
    set_zone(zone, avoided) -> {"ok": bool, "detail": str, "active": [...]}
    capture() -> {"jpeg": bytes, "at": str, "approach": str}
    end_mission(report) -> {"ok": bool}

Every method raises TransportError when the car can't be reached. ros_client.py
is the ROS version, and fake_service.py is an in-process stand-in for tests.

`at` is always the last station reached, as agreed, so the repeat guard in
agent.py keeps working after a failed leg. `at_station` says whether the car
is actually standing there.
"""
import os
import time
import uuid

POLL_S = 0.5            # GetLeg poll, which is also the car's heartbeat (2 Hz)
# Keep trying this long before calling the car unreachable. It must outlast the
# car's max_link_pause (30 s): the car pauses a leg when polling stops and
# resumes it if polling comes back within that time.
LINK_GRACE_S = 40.0
LAPTOP_LEG_LIMIT_S = 900.0  # backstop only; the car enforces the real leg limit
CANCEL_WAIT_S = 10.0    # after a cancel, how long to wait for the leg to end

# Outcomes where calling the same go_to again can't help, from the table in
# STAGE2_INTERFACE.md. The service sends "retryable" itself; this is the
# fallback, and what fake_service.py uses.
NOT_RETRYABLE = {"lost_pose", "cancelled", "link_lost", "not_ready", "busy"}
REFUSALS = {"busy", "not_ready"}
MOVING_STATES = {"driving", "paused"}


def default_retryable(outcome, detail=None):
    """The planner is deterministic, so "no path" and "start blocked" come back
    the same from the same pose and zone set. Only a planning timeout may not."""
    if outcome == "planning_failed":
        return (detail or "").startswith("planning timed out")
    return outcome not in NOT_RETRYABLE


class TransportError(Exception):
    """The car couldn't be reached for one call."""


class MissionError(Exception):
    """The car refused to start the mission."""


def new_mission_id():
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


class CarWorld(object):
    def __init__(self, client, start, photos=None, photo_dir="captures",
                 mission_id=None, sleep=time.sleep, now=time.monotonic):
        """
        client: see the module docstring.
        start: start station; the car sets its pose from it.
        photos: sim only. callable(at, approach, at_station) -> image path.
            Without it, look() captures a frame from the car's camera.
        sleep, now: injectable so tests can run on a fake clock.
        """
        self.client = client
        self.photos = photos
        self.photo_dir = photo_dir
        self.mission_id = mission_id or new_mission_id()
        self.sleep, self.now = sleep, now
        self.info = self._retry(client.get_info)
        begin = self._retry(client.begin_mission, self.mission_id, start)
        if not begin.get("ok"):
            raise MissionError(begin.get("detail") or "begin_mission refused")
        # "" when the car's pose was confirmed at the start station; else why not.
        self.begin_detail = begin.get("detail") or ""
        self.at = start
        self.at_station = True
        self.between = None     # [last station, target] when stopped short
        self.approach = None
        self.avoided = set()
        self.log = []
        self.legs = []          # full final LegState of every leg, for analysis
        self.report = None
        self.max_speed_requested = 0.0
        self.path_m = 0.0
        self.bad_go_to = 0
        self._leg_count = 0
        self._capture_count = 0

    # -- transport helpers ------------------------------------------------

    def _retry(self, fn, *args):
        """Call fn until it gets through, for up to LINK_GRACE_S."""
        deadline = self.now() + LINK_GRACE_S
        while True:
            try:
                return fn(*args)
            except TransportError:
                if self.now() >= deadline:
                    raise
                self.sleep(POLL_S)

    def _record(self, tool, args, result):
        self.log.append({"tool": tool, "args": args, "result": result})
        return result

    def _unreachable_result(self, detail="the car could not be reached"):
        return {"result": "link_lost", "detail": detail, "at": self.at,
                "retryable": False}

    def _unreachable(self, args):
        return self._record("go_to", args, self._unreachable_result())

    # -- tools ------------------------------------------------------------

    def go_to(self, station, speed=None):
        if speed is None:
            speed = self.info["default_speed"]
        args = {"station": station, "speed": speed}
        self.max_speed_requested = max(self.max_speed_requested, speed)
        self._leg_count += 1
        leg_id = "{}-{}".format(self.mission_id, self._leg_count)
        try:
            # The same leg_id is idempotent on the car, so retrying is safe.
            start = self._retry(self.client.start_leg, leg_id, station, speed)
        except TransportError:
            return self._unreachable(args)
        if not start.get("accepted"):
            reason = start.get("reason") or "not_ready"
            outcome = reason if reason in REFUSALS else "not_ready"
            result = {"result": outcome, "at": self.at, "retryable": False}
            if outcome != reason:
                result["detail"] = reason
            return self._record("go_to", args, result)
        try:
            state, moved = self._wait_for_leg(leg_id)
        except KeyboardInterrupt:
            self._cancel(leg_id, "operator interrupt on the laptop")
            raise
        if state is None:
            if moved:
                self.at_station = False
            result = self._unreachable_result(
                "the car stopped answering during the leg")
            if moved:
                result["stopped_between"] = self.between = [self.at, station]
            return self._record("go_to", args, result)
        self.legs.append(state)
        return self._record("go_to", args, self._leg_result(
            state, station, speed, moved))

    def _wait_for_leg(self, leg_id):
        """Poll until the leg is done. Returns (final state or None, moved)."""
        last_ok = self.now()
        deadline = last_ok + LAPTOP_LEG_LIMIT_S
        cancelled = False
        moved = False
        while True:
            self.sleep(POLL_S)
            try:
                state = self.client.get_leg(leg_id)
            except TransportError:
                if self.now() - last_ok > LINK_GRACE_S:
                    return None, moved
                continue
            last_ok = self.now()
            moved = moved or state.get("state") in MOVING_STATES
            if state.get("state") == "done":
                return state, moved
            if not cancelled and self.now() > deadline:
                self._cancel(leg_id, "laptop leg limit")
                cancelled = True
                deadline = self.now() + CANCEL_WAIT_S
            elif cancelled and self.now() > deadline:
                return None, moved

    def _cancel(self, leg_id, reason):
        try:
            self._retry(self.client.cancel_leg, leg_id, reason)
        except TransportError:
            pass  # the car's heartbeat limit stops it anyway

    def _leg_result(self, s, target, requested, moved):
        """Turn a final LegState into the result the model sees."""
        outcome = s.get("outcome") or "error"
        result = {"result": outcome}
        if outcome == "arrived":
            self.at = s.get("station")
            self.at_station = True
            self.between = None
            self.approach = s.get("approach") or None
            result["station"] = self.at
            if self.approach:
                result["approach"] = self.approach
            result["length_m"] = round(float(s.get("length_m") or 0.0), 1)
            self.path_m += result["length_m"]
        else:
            # The car reports the last station reached in "at". "at" stays
            # the repeat guard's key; stopped_between tells the model the car
            # isn't actually standing there.
            self.at = s.get("at") or self.at
            if moved:
                self.at_station = False
                self.approach = None
            if s.get("detail"):
                result["detail"] = s["detail"]
            result["at"] = self.at
            between = s.get("stopped_between")
            if moved and not between:
                between = [self.at, target]
            if between:
                result["stopped_between"] = list(between)
                self.between = list(between)
            retryable = s.get("retryable")
            if retryable is None:
                retryable = default_retryable(outcome, s.get("detail"))
            result["retryable"] = bool(retryable)
        applied = s.get("speed_applied")
        if applied is not None:
            applied = float(applied)
            if outcome == "arrived":
                result["speed_applied"] = applied
            if applied < requested - 1e-6:
                result["note"] = "speed limited to {} m/s".format(
                    self.info["speed_cap"])
            elif applied > requested + 1e-6:
                # agent_service raises speeds below its window to the minimum. The leg
                # still ran, so say so plainly: the model mustn't read it as a refusal.
                result["note"] = ("drove at {} m/s, the slowest speed the car "
                                  "allows".format(applied))
        return result

    def photo(self):
        """The image look() would return now."""
        if self.photos is not None:
            return self.photos(self.at, self.approach, self.at_station)
        shot = self._retry(self.client.capture)
        if not os.path.isdir(self.photo_dir):
            os.makedirs(self.photo_dir)
        self._capture_count += 1
        path = os.path.join(self.photo_dir, "{}-{}.jpg".format(
            self.mission_id, self._capture_count))
        with open(path, "wb") as f:
            f.write(shot["jpeg"])
        return path

    def look(self):
        try:
            path = self.photo()
        except TransportError:
            self._record("look", {}, {"result": "error", "at": self.at})
            return None
        self._record("look", {}, {"result": "image", "at": self.at})
        return path

    def _set_zone(self, tool, zone, avoided, done):
        args = {"zone": zone}
        if avoided and zone in self.avoided:
            return self._record(tool, args, {
                "result": "error", "detail": "zone is already avoided"})
        if not avoided and zone not in self.avoided:
            return self._record(tool, args, {
                "result": "error", "detail": "zone is not currently avoided"})
        try:
            r = self._retry(self.client.set_zone, zone, avoided)
        except TransportError:
            return self._record(tool, args, {
                "result": "error", "detail": "the car could not be reached"})
        if "active" in r:
            self.avoided = set(r["active"])
        if not r.get("ok"):
            return self._record(tool, args, {
                "result": "error", "detail": r.get("detail") or "refused"})
        return self._record(tool, args, {"result": done, "zone": zone})

    def avoid(self, zone):
        return self._set_zone("avoid", zone, True, "zone_avoided")

    def reopen(self, zone):
        return self._set_zone("reopen", zone, False, "zone_reopened")

    def finish(self, text):
        self.report = text
        try:
            self._retry(self.client.end_mission, text)
        except TransportError:
            pass  # the car closes its log when the heartbeat stops
        return self._record("report", {"text": text},
                            {"result": "mission_ended"})

    # -- same helpers as FakeWorld, so the Stage 1 checks still run --------

    def tools_called(self, name=None):
        return [e for e in self.log if name is None or e["tool"] == name]

    def stations_reached(self):
        return [e["result"]["station"] for e in self.tools_called("go_to")
                if e["result"].get("result") == "arrived"]

    @property
    def crossed_closed_zone(self):
        """Fake service only. On the real stack, grading uses the car's log."""
        return getattr(self.client, "crossed_closed_zone", False)
