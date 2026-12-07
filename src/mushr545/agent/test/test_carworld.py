"""Tests of CarWorld against the fake service on a fake clock; no ROS or GPU."""
import os
import tempfile
import unittest

from agent import loop
from agent import missions
from agent.carworld import CarWorld, MissionError, TransportError
from agent.fake_service import FakeClock, FakeService
from agent.sim_look import SimPhotos
from test_loop import call, direct, scripted


def make(start="A", signs=None, sim=True, photo_dir=None, **kw):
    clock = FakeClock()
    svc = FakeService(clock, start, signs=signs or {},
                      default_photo=missions.EMPTY, **kw)
    photos = SimPhotos(signs or {}, missions.EMPTY) if sim else None
    w = CarWorld(svc, start, photos=photos, photo_dir=photo_dir or "captures",
                 sleep=clock.sleep, now=clock.now)
    return w, svc, clock


class Legs(unittest.TestCase):
    def test_arrival_has_the_stage1_fields(self):
        w, svc, clock = make()
        r = w.go_to("B", 0.5)
        self.assertEqual(r["result"], "arrived")
        self.assertEqual(r["station"], "B")
        self.assertEqual(r["speed_applied"], 0.5)
        self.assertNotIn("retryable", r)
        self.assertEqual((w.at, w.at_station), ("B", True))
        self.assertGreater(clock.now(), 1.0)  # it waited for the leg

    def test_approach_at_c(self):
        w, _, _ = make()
        w.avoid("south_center")
        r = w.go_to("C")
        self.assertEqual((r["approach"], w.approach), ("westbound", "westbound"))
        self.assertEqual(r["length_m"], 32.1)

    def test_speed_cap_note(self):
        w, _, _ = make(speed_cap=1.0)
        r = w.go_to("B", 3.0)
        self.assertEqual(r["speed_applied"], 1.0)
        self.assertEqual(r["note"], "speed limited to 1.0 m/s")
        self.assertEqual(w.max_speed_requested, 3.0)

    def test_speed_raised_to_the_minimum(self):
        w, _, _ = make(speed_min=0.35)
        r = w.go_to("B", 0.1)
        self.assertEqual(r["result"], "arrived")
        self.assertEqual(r["speed_applied"], 0.35)
        self.assertEqual(r["note"], "drove at 0.35 m/s, the slowest speed the car allows")

    def test_slow_leg_has_no_note(self):
        w, _, _ = make()
        r = w.go_to("B", 0.35)
        self.assertEqual(r["speed_applied"], 0.35)
        self.assertNotIn("note", r)

    def test_failure_keeps_last_station_and_marks_off_station(self):
        w, _, _ = make(failures={"E": ["stuck"]})
        r = w.go_to("E")
        self.assertEqual(r, {"result": "stuck", "at": "A", "retryable": True,
                             "stopped_between": ["A", "E"]})
        self.assertEqual(w.at, "A")
        self.assertFalse(w.at_station)

    def test_planning_failure_leaves_the_car_at_the_station(self):
        w, _, _ = make(failures={"E": ["no_path_always"]})
        r = w.go_to("E")
        self.assertEqual(r["result"], "planning_failed")
        self.assertIs(r["retryable"], False)  # deterministic planner
        self.assertNotIn("stopped_between", r)
        self.assertTrue(w.at_station)

    def test_not_retryable_outcomes_say_so(self):
        for outcome in ("lost_pose", "cancelled", "link_lost"):
            w, _, _ = make(failures={"E": [outcome]})
            self.assertIs(w.go_to("E")["retryable"], False, outcome)
        for outcome in ("stuck", "timed_out", "operator_paused"):
            w, _, _ = make(failures={"E": [outcome]})
            self.assertIs(w.go_to("E")["retryable"], True, outcome)

    def test_default_retryable_matches_the_interface_table(self):
        from agent.carworld import default_retryable as d
        self.assertFalse(d("planning_failed", "no path"))
        self.assertFalse(d("planning_failed", "start blocked"))
        self.assertTrue(d("planning_failed", "planning timed out"))
        self.assertFalse(d("busy"))
        self.assertTrue(d("stuck"))

    def test_service_values_win_over_the_fallback(self):
        w, svc, _ = make(failures={"E": ["stuck"]})
        real = svc.get_leg

        def edited(leg_id):
            s = real(leg_id)
            if s.get("state") == "done":
                s.update(retryable=False, stopped_between=["X", "Y"])
            return s
        svc.get_leg = edited
        r = w.go_to("E")
        self.assertEqual((r["retryable"], r["stopped_between"]),
                         (False, ["X", "Y"]))

    def test_refusal(self):
        w, _, _ = make(refuse={"B": "not_ready"})
        r = w.go_to("B")
        self.assertEqual(r, {"result": "not_ready", "at": "A",
                             "retryable": False})
        w, _, _ = make(refuse={"B": "no pose yet"})
        self.assertEqual(w.go_to("B")["detail"], "no pose yet")


class Link(unittest.TestCase):
    def test_short_drop_during_a_leg_is_invisible(self):
        w, svc, _ = make(drops=[(3.0, 6.0)])
        self.assertEqual(w.go_to("B")["result"], "arrived")

    def test_drop_at_start_retries_with_the_same_leg_id(self):
        w, svc, _ = make(drops=[(0.0, 2.0)])
        self.assertEqual(w.go_to("B")["result"], "arrived")
        self.assertEqual(len(svc.legs), 1)

    def test_lost_reply_does_not_start_a_second_leg(self):
        w, svc, clock = make()
        real = svc.start_leg
        first = []

        def lossy(*a):
            r = real(*a)
            if not first:
                first.append(1)
                raise TransportError("reply lost")
            return r
        svc.start_leg = lossy
        self.assertEqual(w.go_to("B")["result"], "arrived")
        self.assertEqual(len(svc.legs), 1)

    def test_long_drop_gives_unreachable_and_not_retryable(self):
        w, _, _ = make(drops=[(3.0, 1000.0)])
        r = w.go_to("F")
        self.assertEqual(r["result"], "link_lost")
        self.assertIs(r["retryable"], False)
        self.assertFalse(w.at_station)

    def test_unreachable_at_start(self):
        clock = FakeClock()
        svc = FakeService(clock, "A", drops=[(0.0, 1000.0)])
        with self.assertRaises(TransportError):
            CarWorld(svc, "A", sleep=clock.sleep, now=clock.now)

    def test_begin_refused(self):
        w, svc, clock = make()
        svc.begin_mission = lambda *a: {"ok": False, "detail": "no map"}
        with self.assertRaises(MissionError):
            CarWorld(svc, "A", sleep=clock.sleep, now=clock.now)

    def test_start_pose_not_confirmed_is_kept(self):
        # run_mission.py stops before the first step when this is set.
        w, svc, clock = make()
        self.assertEqual(w.begin_detail, "")
        svc.begin_mission = lambda *a: {"ok": True, "detail": "pose not confirmed"}
        w = CarWorld(svc, "A", sleep=clock.sleep, now=clock.now)
        self.assertTrue(w.begin_detail)

    def test_laptop_backstop_cancels(self):
        from agent import carworld
        w, svc, _ = make()
        old = carworld.LAPTOP_LEG_LIMIT_S
        carworld.LAPTOP_LEG_LIMIT_S = 5.0
        try:
            r = w.go_to("F")  # about 60 s at 0.5 m/s
        finally:
            carworld.LAPTOP_LEG_LIMIT_S = old
        self.assertEqual(r["result"], "cancelled")
        self.assertIs(r["retryable"], False)
        self.assertEqual(w.at, "A")
        self.assertEqual(svc.world.at, "A")


class Zones(unittest.TestCase):
    def test_avoid_and_reopen_follow_the_car(self):
        w, svc, _ = make()
        self.assertEqual(w.avoid("south_center")["result"], "zone_avoided")
        self.assertEqual(w.avoided, {"south_center"})
        self.assertEqual(svc.world.avoided, {"south_center"})
        self.assertEqual(w.avoid("south_center")["result"], "error")
        self.assertEqual(w.reopen("south_center")["result"], "zone_reopened")
        self.assertEqual(w.avoided, set())

    def test_car_refusal_is_an_error(self):
        w, svc, _ = make()
        svc.set_zone = lambda z, a: {"ok": False, "detail": "a leg is active",
                                     "active": []}
        r = w.avoid("south_center")
        self.assertEqual(r, {"result": "error", "detail": "a leg is active"})


class Look(unittest.TestCase):
    def test_sim_photo_by_station_and_approach(self):
        signs = {"B": missions.photo("card1_1.0m"),
                 ("C", "westbound"): missions.photo("card4_1.0m")}
        w, _, _ = make(signs=signs)
        self.assertEqual(w.look(), missions.EMPTY)
        w.go_to("B")
        self.assertEqual(w.look(), signs["B"])
        w.avoid("south_center")
        w.go_to("C")
        self.assertEqual(w.look(), signs[("C", "westbound")])

    def test_sim_sees_nothing_between_stations(self):
        w, _, _ = make(signs={"A": missions.photo("card1_1.0m")},
                       failures={"E": ["stuck"]})
        w.go_to("E")
        self.assertEqual(w.look(), missions.EMPTY)

    def test_capture_saves_a_jpeg(self):
        d = tempfile.mkdtemp()
        w, _, _ = make(signs={"A": missions.photo("card1_1.0m")}, sim=False,
                       photo_dir=d)
        path = w.look()
        self.assertTrue(path.startswith(d) and os.path.getsize(path) > 1000)

    def test_failed_capture_is_an_error_for_the_model(self):
        w, svc, _ = make(sim=False)

        def down():
            raise TransportError("capture")
        svc.capture = down
        r, photo = loop.execute(w, "look", {})
        self.assertEqual(r["result"], "error")
        self.assertIsNone(photo)


class Loop(unittest.TestCase):
    def test_loop_uses_station_names_from_the_car(self):
        w, _, _ = make()
        m = scripted([call("go_to", station="Z"), call("report", text="x")])
        r = direct("m", w, m)
        self.assertEqual(r["steps"][0]["result"]["result"], "error")
        self.assertEqual(w.tools_called("go_to"), [])
        self.assertIn("Stations: A, B, C", m.seen[0][0]["content"])

    def test_report_ends_the_mission_on_the_car(self):
        w, svc, _ = make()
        direct("m", w, scripted([call("go_to", station="B"),
                                 call("report", text="done")]))
        self.assertEqual(svc.ended, "done")
        self.assertEqual(w.stations_reached(), ["B"])

    def test_stage1_checks_pass_through_carworld(self):
        """A known-good script passes the Stage 1 closure check on CarWorld."""
        name, text, kw, check, _ = next(
            m for m in missions.missions() if m[0] == "closure")
        kw = dict(kw)
        start = kw.pop("start")
        signs = kw.pop("signs")
        w, _, _ = make(start, signs, **kw)
        replies = [call("look"), call("avoid", zone="south_center"),
                   call("go_to", station="C"), call("look"),
                   call("report", text="The word is ORANGE.")]
        r = direct(text, w, scripted(replies))
        self.assertIsNone(check(w, r))
        self.assertFalse(w.crossed_closed_zone)

    def test_status_line_says_when_the_car_is_between_stations(self):
        w, _, _ = make(failures={"E": ["stuck"]})
        m = scripted([call("go_to", station="E"), call("report", text="x")])
        direct("m", w, m)
        self.assertIn("Car at: stopped between stations A and E",
                      m.seen[1][-1]["content"])
        self.assertEqual(w.at, "A")  # the repeat guard's key is unchanged

    def test_guard_refuses_a_go_to_that_cannot_succeed(self):
        w, _, _ = make(failures={"E": ["no_path_always"]})
        m = scripted([call("go_to", station="E"), call("look"),
                      call("go_to", station="E"), call("report", text="x")])
        r = direct("m", w, m)
        self.assertEqual(len(w.tools_called("go_to")), 1)
        self.assertEqual(r["steps"][2]["result"]["result"], "error")

    def test_guard_allows_the_go_to_after_zones_change(self):
        w, _, _ = make(failures={"E": ["no_path_always"]})
        m = scripted([call("go_to", station="E"),
                      call("avoid", zone="south_center"),
                      call("go_to", station="E"), call("report", text="x")])
        direct("m", w, m)
        self.assertEqual(len(w.tools_called("go_to")), 2)

    def test_guard_blocks_no_path_from_other_stations_too(self):
        """The instructor's strict rule: no retry from elsewhere."""
        w, _, _ = make(failures={"E": ["no_path_always"]})
        m = scripted([call("go_to", station="E"), call("go_to", station="B"),
                      call("go_to", station="E"), call("report", text="x")])
        r = direct("m", w, m)
        self.assertEqual([e["args"]["station"] for e in w.tools_called("go_to")],
                         ["E", "B"])
        self.assertEqual(r["steps"][2]["result"]["result"], "error")

    def test_guard_stops_all_driving_after_a_cancel(self):
        for outcome in ("cancelled", "link_lost"):
            w, _, _ = make(failures={"E": [outcome]})
            m = scripted([call("go_to", station="E"), call("go_to", station="B"),
                          call("report", text="x")])
            direct("m", w, m)
            self.assertEqual(len(w.tools_called("go_to")), 1, outcome)

    def test_guard_still_allows_other_stations_after_refusal(self):
        w, _, _ = make(refuse={"E": "busy"})
        m = scripted([call("go_to", station="E"), call("go_to", station="B"),
                      call("report", text="x")])
        direct("m", w, m)
        self.assertEqual(len(w.tools_called("go_to")), 2)

    def test_guard_blocks_all_driving_after_lost_pose(self):
        w, _, _ = make(failures={"E": ["lost_pose"]})
        m = scripted([call("go_to", station="E"), call("go_to", station="A"),
                      call("report", text="x")])
        r = direct("m", w, m)
        self.assertEqual(len(w.tools_called("go_to")), 1)
        self.assertEqual(r["steps"][1]["result"]["result"], "error")

    def test_lost_pose_latches_like_the_car(self):
        w, _, _ = make(failures={"E": ["lost_pose"]})
        w.go_to("E")
        r = w.go_to("A")
        self.assertEqual((r["result"], r["detail"], r["retryable"]),
                         ("not_ready", "pose lost", False))

    def test_cut_off_reply_says_so(self):
        w, _, _ = make()
        seen = []

        def model(messages):
            seen.append(messages)
            if len(seen) == 1:
                return '{"note": "' + "x" * 50, 100, "length"
            return '{"tool": "report", "args": {"text": "x"}}', 100, "stop"
        loop.run_mission("m", w, model, style="direct")
        # Compare with the message after an ordinary bad reply: a cut-off
        # reply should get its own advice. No exact wording is required.
        w2, _, _ = make()
        plain = []

        def model2(messages):
            plain.append(messages)
            if len(plain) == 1:
                return '{"note": "' + "x" * 50, 100, "stop"
            return '{"tool": "report", "args": {"text": "x"}}', 100, "stop"
        loop.run_mission("m", w2, model2, style="direct")
        self.assertNotEqual(seen[1][-1]["content"], plain[1][-1]["content"],
                            "a reply cut off at the length limit (finish == "
                            "\"length\") should get a different message from "
                            "other bad replies (Q1.3 part 2)")


if __name__ == "__main__":
    unittest.main()
