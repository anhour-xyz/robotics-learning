"""In-process stand-in for the car-side agent_service, for tests.

It follows the rules in STAGE2_INTERFACE.md (idempotent leg ids, one leg at a
time, no zone changes during a leg, finished legs stay readable) and uses the
Stage 1 rule table in world.py for where each leg ends up. Legs take time on a
FakeClock, and scripted link drops make calls raise TransportError, so CarWorld's
polling, retries and give-up paths can be tested without ROS.
"""
from agent.carworld import TransportError, default_retryable
from agent.world import FakeWorld

PLAN_S = 1.0       # planning time for every leg
FAIL_DRIVE_S = 5.0  # how long a leg drives before a driving failure
DRIVING_FAILURES = {"stuck", "timed_out", "lost_pose", "operator_paused",
                    "link_lost", "cancelled"}


class FakeClock(object):
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, dt):
        self.t += dt


class FakeService(object):
    def __init__(self, clock, start, signs=None, default_photo=None,
                 truly_closed=(), failures=None, speed_cap=1.0,
                 default_speed=0.5, speed_min=0.35, drops=(), refuse=None, layout=None):
        """
        drops: [(t0, t1)] fake-clock windows when every call fails.
        refuse: {station: reason} makes StartLeg refuse that station.
        Other arguments are FakeWorld's.
        """
        self.clock = clock
        extra = {"layout": layout} if layout is not None else {}
        self.world = FakeWorld(start, signs or {}, default_photo,
                               truly_closed, failures, **extra)
        self.speed_cap = speed_cap
        self.speed_min = speed_min  # agent_service's window floor (0.35 since floor day 2, 2026-11-25)
        self.default_speed = default_speed
        self.drops = list(drops)
        self.refuse = dict(refuse or {})
        self.legs = {}
        self.active = None
        self.calls = []
        self.mission = None
        self.ended = None
        self.pose_lost = False

    # -- helpers ----------------------------------------------------------

    def _link(self, name):
        t = self.clock.now()
        self.calls.append((t, name))
        for t0, t1 in self.drops:
            if t0 <= t < t1:
                raise TransportError(name)

    def _state(self, leg):
        elapsed = self.clock.now() - leg["t0"]
        if elapsed < PLAN_S:
            return "planning"
        if elapsed < leg["duration"]:
            return "driving"
        return "done"

    def _refresh(self):
        if self.active and self._state(self.legs[self.active]) == "done":
            self.active = None

    @property
    def crossed_closed_zone(self):
        return self.world.crossed_closed_zone

    # -- the service interface ---------------------------------------------

    def get_info(self):
        self._link("get_info")
        info = self.world.info
        info.update(default_speed=self.default_speed, speed_cap=self.speed_cap)
        return info

    def begin_mission(self, mission_id, start_station):
        self._link("begin_mission")
        self._refresh()
        if self.active:
            return {"ok": False, "detail": "a leg is active"}
        self.mission = mission_id
        self.pose_lost = False
        self.world.avoided.clear()
        self.world.at = start_station
        return {"ok": True, "detail": ""}

    def start_leg(self, leg_id, station, speed):
        self._link("start_leg")
        self._refresh()
        applied = max(min(float(speed), self.speed_cap), self.speed_min)
        if leg_id in self.legs:
            return {"accepted": True, "reason": "",
                    "speed_applied": self.legs[leg_id]["speed"]}
        if self.active:
            return {"accepted": False, "reason": "busy", "speed_applied": 0.0}
        if station in self.refuse:
            return {"accepted": False, "reason": self.refuse[station],
                    "speed_applied": 0.0}
        if self.pose_lost:
            # As on the car: refused until BeginMission sets the pose again.
            return {"accepted": False, "reason": "pose lost",
                    "speed_applied": 0.0}
        before = self.world.at
        r = dict(self.world.go_to(station, applied))
        outcome = r.pop("result")
        if outcome == "lost_pose":
            self.pose_lost = True
        if outcome == "arrived":
            duration = PLAN_S + r.get("length_m", 0.0) / applied
        elif outcome in DRIVING_FAILURES:
            duration = PLAN_S + FAIL_DRIVE_S
        else:
            duration = PLAN_S
        r.pop("speed_applied", None)
        r.pop("note", None)
        self.legs[leg_id] = dict(
            t0=self.clock.now(), duration=duration, speed=applied,
            before=before, target=station,
            final=dict(r, outcome=outcome, at=self.world.at if outcome ==
                       "arrived" else before, speed_applied=applied))
        if outcome != "arrived":
            final = self.legs[leg_id]["final"]
            final["retryable"] = default_retryable(outcome, r.get("detail"))
            if outcome in DRIVING_FAILURES:
                final["stopped_between"] = [before, station]
        self.active = leg_id
        return {"accepted": True, "reason": "", "speed_applied": applied}

    def get_leg(self, leg_id):
        self._link("get_leg")
        leg = self.legs.get(leg_id)
        if leg is None:
            return {"leg_id": leg_id, "state": "done", "outcome": "not_ready",
                    "detail": "unknown leg"}
        state = self._state(leg)
        self._refresh()
        if state != "done":
            return {"leg_id": leg_id, "state": state, "outcome": ""}
        return dict(leg["final"], leg_id=leg_id, state="done")

    def cancel_leg(self, leg_id, reason):
        self._link("cancel_leg")
        leg = self.legs.get(leg_id)
        if leg and self._state(leg) != "done":
            leg["duration"] = self.clock.now() - leg["t0"]
            leg["final"].update(outcome="cancelled", detail=reason,
                                station=None, approach=None, length_m=None,
                                at=leg["before"], retryable=False,
                                stopped_between=[leg["before"],
                                                 leg["target"]])
            self.world.at = leg["before"]  # it never got there
            self._refresh()
        return {"ok": True}

    def set_zone(self, zone, avoided):
        self._link("set_zone")
        self._refresh()
        if self.active:
            return {"ok": False, "detail": "a leg is active",
                    "active": sorted(self.world.avoided)}
        r = self.world.avoid(zone) if avoided else self.world.reopen(zone)
        return {"ok": r["result"] != "error", "detail": r.get("detail", ""),
                "active": sorted(self.world.avoided)}

    def capture(self):
        self._link("capture")
        with open(self.world.photo(), "rb") as f:
            return {"jpeg": f.read(), "at": self.world.at,
                    "approach": self.world.approach or ""}

    def end_mission(self, report):
        self._link("end_mission")
        self.ended = report
        return {"ok": True}
