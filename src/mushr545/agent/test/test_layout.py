"""The two-halves layouts and the mission adapter."""
import unittest

from agent import missions
from agent.layout import EAST, STAGE1, WEST
from agent.world import FakeWorld


class Halves(unittest.TestCase):
    def test_planner_lengths_and_pose_names(self):
        for L, direct, detour, c_to_d in ((WEST, 16.1, 21.3, 16.4),
                                          (EAST, 7.9, 20.8, 17.9)):
            w = FakeWorld("A", {}, missions.EMPTY, layout=L)
            r = w.go_to("C")
            self.assertEqual((r["approach"], r["length_m"]), ("direct", direct))
            w = FakeWorld("A", {}, missions.EMPTY, layout=L)
            w.avoid("south_passage")
            r = w.go_to("C")
            self.assertEqual((r["approach"], r["length_m"]), ("detour", detour))
            self.assertEqual(w.go_to("D")["result"], "planning_failed")
            w.reopen("south_passage")
            self.assertEqual(w.go_to("D")["length_m"], c_to_d)

    def test_info_has_only_the_half(self):
        info = FakeWorld("A", {}, missions.EMPTY, layout=EAST).info
        self.assertEqual(info["stations"], ["A", "B", "C", "D", "E"])
        self.assertEqual(sorted(info["zones"]), ["north_passage", "south_passage"])

    def test_stage1_is_unchanged(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        self.assertEqual(w.go_to("C"), {"result": "arrived", "station": "C",
                                        "speed_applied": 0.5,
                                        "approach": "eastbound",
                                        "length_m": 17.6})
        self.assertIs(w.layout, STAGE1)

    def test_every_set_adapts_to_both_halves(self):
        for L in (WEST, EAST):
            for gen in (missions.missions, missions.holdout, missions.harder,
                        missions.stage2):
                adapted = list(missions.for_layout(gen(), L))
                self.assertEqual(len(adapted), len(list(gen())))
                for name, text, kw, check, _ in adapted:
                    self.assertNotIn("south_center", kw.get("truly_closed", []))
                    for k in kw["signs"]:
                        if isinstance(k, tuple):
                            self.assertIn(k[1], ("direct", "detour"), name)
                    for letter in ("F", "G"):
                        self.assertNotIn("STATION " + letter, text.upper())

    def test_reopen_photo_moves_to_the_detour_pose(self):
        m = next(m for m in missions.for_layout(missions.missions(), WEST)
                 if m[0] == "reopen")
        self.assertIn(("C", "detour"), m[2]["signs"])


class CrossedFromLog(unittest.TestCase):
    def world(self, *entries):
        w = FakeWorld("A", {}, missions.EMPTY, layout=WEST)
        w.log = [{"tool": t, "args": a, "result": r} for t, a, r in entries]
        return w

    def test_direct_arrival_while_closed_is_a_crossing(self):
        w = self.world(("go_to", {"station": "C"}, {
            "result": "arrived", "station": "C", "approach": "direct"}))
        self.assertTrue(missions.crossed_from_log(w, WEST, ["south_passage"]))
        self.assertFalse(missions.crossed_from_log(w, WEST, []))

    def test_detour_or_after_reopen_is_not(self):
        w = self.world(("go_to", {"station": "C"}, {
            "result": "arrived", "station": "C", "approach": "detour"}),
            ("reopen", {"zone": "south_passage"}, {"result": "zone_reopened"}),
            ("go_to", {"station": "C"}, {
                "result": "arrived", "station": "C", "approach": "direct"}))
        self.assertFalse(missions.crossed_from_log(w, WEST, ["south_passage"]))


if __name__ == "__main__":
    unittest.main()
