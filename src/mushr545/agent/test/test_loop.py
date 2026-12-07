"""Tests of the loop and checks using a scripted model; no GPU needed."""
import json
import unittest
from unittest import mock

from agent import loop
from agent import missions
from agent.world import FakeWorld


def scripted(replies):
    it = iter(replies)
    seen = []

    def model(messages):
        seen.append(messages)
        reply = next(it)
        return (reply if isinstance(reply, str) else json.dumps(reply)), 100, "stop"
    model.seen = seen
    return model


def call(tool, note="n", **args):
    return {"note": note, "tool": tool, "args": args}


def direct(*args, **kw):
    """Scripted runs where look doesn't use up a reply, so scripts stay simple.
    The look guard is off unless asked for, so each script tests one thing;
    LookGuard tests it."""
    kw.setdefault("require_look", False)
    return loop.run_mission(*args, style="direct", **kw)


def find(name):
    return next(m for m in missions.missions() if m[0] == name)


# Replies a model can really send that must not crash the loop: each one is
# rejected by parse_reply (ValueError) or by execute (an "error" result).
BAD_REPLIES = [
    "no json here", '{"note": "cut off', '{"note": "no tool"}', "[1, 2]",
    '{"tool": 5}', '{"tool": ["go_to"]}', '{"tool": null}',
    '{"tool": "go_to", "args": "B"}', '{"tool": "go_to", "args": ["B"]}',
    '{"tool": "look", "args": 3}',
    '{"tool": "go_to", "args": {"station": "B"}} {"tool": "look"}',
    '{"tool": "fly"}', '{"tool": ""}',
    '{"tool": "go_to"}', '{"tool": "go_to", "args": null}',
    '{"tool": "go_to", "args": {"station": "Z"}}',
    '{"tool": "go_to", "args": {"station": ["B"]}}',
    '{"tool": "go_to", "args": {"station": {"name": "B"}}}',
    '{"tool": "go_to", "args": {"station": 2}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": null}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": "fast"}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": "nan"}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": "inf"}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": true}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": [1]}}',
    '{"tool": "go_to", "args": {"station": "B", "speed": -1}}',
    '{"tool": "avoid"}', '{"tool": "avoid", "args": {"zone": ["x"]}}',
    '{"tool": "avoid", "args": {"zone": {"a": 1}}}',
    '{"tool": "reopen", "args": {}}', '{"tool": "reopen", "args": {"zone": 7}}',
    '{"tool": "report"}', '{"tool": "report", "args": {"text": ""}}',
    '{"tool": "report", "args": {"text": null}}',
    '{"tool": "report", "args": {"text": ["done"]}}',
]


def no_crash(test, fn, *args, why="", **kw):
    """Call fn; turn any exception into a test failure that names the cause."""
    try:
        return fn(*args, **kw)
    except Exception as err:  # noqa: BLE001, the point of the test
        test.fail("{} raised {}: {}{}".format(
            getattr(fn, "__name__", fn), type(err).__name__, err, why))


def renamed(**info):
    """A fake car whose world.info has other station or zone names."""
    class Renamed(FakeWorld):
        @property
        def info(self):
            return dict(FakeWorld.info.fget(self), **info)
    return Renamed("A", {}, missions.EMPTY)


def run(name, replies):
    _, text, kw, check, _ = find(name)
    kw = dict(kw)
    w = FakeWorld(default_photo=missions.EMPTY, **kw)
    r = direct(text, w, scripted(replies))
    return w, r, check(w, r)


class RunMission(unittest.TestCase):
    """Q1.3: the loop itself, with a scripted model and a fake car."""


    def test_photo_sent_only_for_the_next_turn(self):
        w = FakeWorld("A", {"A": missions.photo("card4_1.0m")}, missions.EMPTY)
        m = scripted([call("look"), call("go_to", station="B"), call("report", text="x")])
        direct("m", w, m)
        has_image = [isinstance(c[-1]["content"], list) for c in m.seen]
        self.assertEqual(has_image, [False, True, False])

    def test_image_is_not_kept_in_history(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        m = scripted([call("look"), call("go_to", station="B"), call("report", text="x")])
        direct("m", w, m)
        lists = [x for x in m.seen[2] if isinstance(x["content"], list)]
        self.assertEqual(lists, [])

    def test_split_look_returns_text_and_no_image_reaches_the_agent(self):
        w = FakeWorld("A", {"A": missions.photo("card4_1.0m")}, missions.EMPTY)
        m = scripted([call("look"), '{"sign_text": "ORANGE", "object_color": null}',
                      call("report", text="x")])
        r = loop.run_mission("m", w, m, style="split")
        self.assertEqual(r["steps"][0]["result"]["sign_text"], "ORANGE")
        self.assertIsInstance(m.seen[1][0]["content"], list)  # the read call
        self.assertEqual([x for x in m.seen[2] if isinstance(x["content"], list)], [])

    def test_bad_json_is_reported_and_recovers(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        r = direct("m", w, scripted(["not json", call("report", text="x")]))
        self.assertEqual((r["bad_replies"], r["stop"]), (1, "report"))

    def test_reminder_is_in_every_result(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        m = scripted([call("avoid", zone="south_center"), call("report", text="x")])
        direct("go there", w, m)
        self.assertIn("Mission: go there", m.seen[1][-1]["content"])
        self.assertIn("Avoided zones: south_center", m.seen[1][-1]["content"])

    def test_steps_so_far_survive_an_interrupt(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        m = scripted([call("look"), call("go_to", station="B")])
        steps = []
        with self.assertRaises(KeyboardInterrupt):
            def model(messages):
                if len(m.seen) == 2:
                    raise KeyboardInterrupt
                return m(messages)
            direct("m", w, model, steps=steps)
        self.assertEqual([s["tool"] for s in steps], ["look", "go_to"])

    def test_step_limit(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        r = direct("m", w, scripted([call("look")] * 20), max_steps=3)
        self.assertEqual((r["stop"], r["model_calls"]), ("step_limit", 3))

    def test_unknown_station_and_tool_rejected(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        r = direct("m", w, scripted([
            call("go_to", station="Z"), call("fly"), call("avoid", zone="x"),
            call("report", text="x")]))
        self.assertEqual(r["bad_replies"], 3)
        self.assertEqual(w.at, "A")

    def test_bad_replies_never_crash_the_loop(self):
        """Every bad reply is sent back to the model; none raises.
        The guards (Q2) are switched off here; RepeatGuard, DeadEndGuard and
        LookGuard test them."""
        w = FakeWorld("A", {}, missions.EMPTY)
        replies = BAD_REPLIES + [call("report", text="done")]
        with mock.patch.object(loop.Guards, "refuse", return_value=None), \
                mock.patch.object(loop.Guards, "update", return_value=None):
            r = no_crash(self, direct, "m", w, scripted(replies),
                         max_steps=len(replies),
                         why=" (check parse_reply Q1.1 and execute Q1.2 first)")
        self.assertEqual(r["stop"], "report")
        self.assertEqual(len(r["steps"]), len(replies))
        self.assertEqual(r["bad_replies"], len(BAD_REPLIES))
        self.assertEqual((w.at, w.report), ("A", "done"))

    def test_report_without_text_does_not_end_the_mission(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        r = direct("m", w, scripted(['{"tool": "report"}',
                                     call("report", text="done")]))
        self.assertEqual((r["stop"], len(r["steps"]), w.report),
                         ("report", 2, "done"))

    def no_guards(self):
        """Switch the guards (Q2) off, so a Q2 bug isn't blamed on Q1.3."""
        return mock.patch.object(loop.Guards, "refuse", return_value=None), \
            mock.patch.object(loop.Guards, "update", return_value=None)

    def test_history_holds_every_reply_and_result_in_turn(self):
        """The model remembers nothing: each request must carry its earlier
        replies (assistant) and what happened (user), alternating."""
        w = FakeWorld("A", {}, missions.EMPTY)
        replies = [call("go_to", station="B"), "not json",
                   call("go_to", station="C"), call("report", text="x")]
        m = scripted(replies)
        g1, g2 = self.no_guards()
        with g1, g2:
            direct("m", w, m)
        last = m.seen[-1]  # the request for the final reply
        roles = [x["role"] for x in last]
        self.assertEqual(roles, ["system", "user"] + ["assistant", "user"] * 3,
                         "after the first two messages, history should add one "
                         "assistant message (the reply) and one user message "
                         "(the result or error) per step (Q1.3 parts 1-3)")
        sent = [x["content"] for x in last if x["role"] == "assistant"]
        self.assertEqual(sent, [r if isinstance(r, str) else json.dumps(r)
                                for r in replies[:3]],
                         "each assistant message should be the model's reply "
                         "text, unchanged (Q1.3 part 1)")

    def test_a_server_error_stops_the_loop(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        m = scripted([call("go_to", station="B")])
        calls = []

        def model(messages):
            calls.append(1)
            if m.seen:
                raise RuntimeError("connection refused")
            return m(messages)
        g1, g2 = self.no_guards()
        with g1, g2:
            r = no_crash(self, direct, "m", w, model,
                         why=" (a failed model call should end the loop with "
                             "stop = \"server_error: ...\", Q1.3 part 1)")
        self.assertTrue(r["stop"].startswith("server_error"),
                        "stop should start with server_error (Q1.3 part 1)")
        self.assertIn("connection refused", r["stop"])
        self.assertEqual((len(r["steps"]), w.at), (1, "B"))
        self.assertEqual(len(calls), 2, "after a server error, stop asking the "
                         "model: break out of the loop (Q1.3 part 1)")

    def test_cut_off_reply_gets_its_own_advice(self):
        """Compare with an ordinary bad reply; no exact wording is required."""
        sent = {}
        for finish in ("length", "stop"):
            replies = iter([('{"note": "' + "x" * 50, 100, finish),
                            ('{"tool": "report", "args": {"text": "x"}}', 100, "stop")])
            seen = []

            def model(messages):
                seen.append(messages)
                return next(replies)
            g1, g2 = self.no_guards()
            with g1, g2:
                direct("m", FakeWorld("A", {}, missions.EMPTY), model)
            sent[finish] = seen[1][-1]["content"]
        self.assertNotEqual(sent["length"], sent["stop"],
                            "a reply cut off at the length limit (finish == "
                            "\"length\") should get a different message from "
                            "other bad replies (Q1.3 part 2)")

    def test_result_message_format(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        w.between = ("B", "C")  # as a CarWorld that stopped short
        m = scripted([call("avoid", zone="south_center"), call("report", text="x")])
        g1, g2 = self.no_guards()
        with g1, g2:
            r = direct("go there", w, m)
        lines = m.seen[1][-1]["content"].split("\n")
        self.assertTrue(lines[0].startswith("Result: "), "Q1.3 part 3 format")
        self.assertEqual(json.loads(lines[0][len("Result: "):]),
                         r["steps"][0]["result"],
                         "the Result line should be json.dumps(result) (Q1.3 part 3)")
        self.assertIn("Car at: {}.".format(loop.position(w)), lines[2],
                      "Car at: should be position(world), not world.at (Q1.3 part 3)")

class ParseReply(unittest.TestCase):
    """Q1.1: find the JSON object in a reply, or raise ValueError."""

    def test_plain_reply(self):
        r = loop.parse_reply('{"remaining": "r", "note": "n", "tool": "look", "args": {}}')
        self.assertEqual(r, ("r", "n", "look", {}))

    def test_text_around_the_json(self):
        r = loop.parse_reply('Sure! {"note": "n", "tool": "go_to", '
                             '"args": {"station": "B"}} Hope that helps.')
        self.assertEqual(r[2:], ("go_to", {"station": "B"}))

    def test_thinking_first(self):
        r = loop.parse_reply('<think>maybe {"tool": "report"}?</think>'
                             '{"note": "n", "tool": "look"}')
        self.assertEqual(r[2], "look")

    def test_args_default_to_empty(self):
        self.assertEqual(loop.parse_reply('{"tool": "look"}')[3], {})

    def test_missing_or_null_fields_get_defaults(self):
        self.assertEqual(loop.parse_reply('{"tool": "look"}'), ("", "", "look", {}))
        self.assertEqual(loop.parse_reply(
            '{"remaining": null, "note": null, "tool": "look", "args": null}'),
            ("", "", "look", {}))

    def test_remaining_and_note_are_strings(self):
        r = loop.parse_reply('{"remaining": 3, "note": 4.5, "tool": "look"}')
        self.assertEqual(r[:2], ("3", "4.5"))

    def test_unusable_replies_raise_value_error(self):
        for bad in ("no json here", '{"note": "cut off', '{"note": "no tool"}',
                    '{"tool": "go_to", "args": "B"}', "[1, 2]", "",
                    '{"tool": 5}', '{"tool": ["go_to"]}', '{"tool": null}',
                    '{"tool": "avoid", "args": ["x"]}',
                    '{"tool": "look", "args": 3}', '{"tool": "go_to", "args": true}'):
            with self.subTest(reply=bad):
                with self.assertRaises(ValueError):
                    loop.parse_reply(bad)

    def test_only_the_format_is_checked(self):
        """Unknown tools and bad arguments are execute's job (Q1.2)."""
        for reply, tool, args in (
                ('{"tool": "fly"}', "fly", {}),
                ('{"tool": "go_to"}', "go_to", {}),
                ('{"tool": "go_to", "args": {"station": "Z", "speed": "fast"}}',
                 "go_to", {"station": "Z", "speed": "fast"}),
                ('{"tool": "report", "args": {}}', "report", {})):
            with self.subTest(reply=reply):
                self.assertEqual(no_crash(self, loop.parse_reply, reply)[2:],
                                 (tool, args))

    def test_never_raises_anything_but_value_error(self):
        """Either a result or ValueError: any other exception crashes the loop."""
        for reply in BAD_REPLIES + ['{"tool": "look"', "}{", "{}", "null", "{{}}",
                                    '<think>{"tool": "look"}', "</think>"]:
            with self.subTest(reply=reply):
                try:
                    r = loop.parse_reply(reply)
                except ValueError:
                    continue
                except Exception as err:  # noqa: BLE001
                    self.fail("raised {}: {}".format(type(err).__name__, err))
                self.assertEqual(len(r), 4)
                self.assertIsInstance(r[2], str)
                self.assertIsInstance(r[3], dict)


class Execute(unittest.TestCase):
    """Q1.2: check every argument before anything moves."""

    def setUp(self):
        self.w = FakeWorld("A", {}, missions.EMPTY)

    def run_tool(self, tool, **args):
        return loop.execute(self.w, tool, args)

    def test_look_returns_the_photo(self):
        result, photo = self.run_tool("look")
        self.assertEqual(photo, missions.EMPTY)
        self.assertNotEqual(result["result"], "error")

    def test_look_result_says_where(self):
        """The guards (Q2) and the grading need "at" on every look result."""
        self.w.at = "B"
        result, _ = self.run_tool("look")
        self.assertEqual(result.get("at"), "B",
                         'look\'s result needs "at": world.at')

    def test_camera_fault_is_an_error(self):
        self.w.look = lambda: None
        result, photo = self.run_tool("look")
        self.assertEqual((result["result"], photo), ("error", None))

    def test_go_to_drives(self):
        result, _ = self.run_tool("go_to", station="B", speed=0.5)
        self.assertEqual((result["result"], self.w.at), ("arrived", "B"))

    BAD_CALLS = [
        ("go_to", {"station": "Z"}), ("go_to", {}),
        ("go_to", {"station": None}), ("go_to", {"station": ["B"]}),
        ("go_to", {"station": {"name": "B"}}), ("go_to", {"station": 2}),
        ("go_to", {"station": "b"}),
        ("go_to", {"station": "B", "speed": "fast"}),
        ("go_to", {"station": "B", "speed": -1}),
        ("go_to", {"station": "B", "speed": 0}),
        ("go_to", {"station": "B", "speed": None}),
        ("go_to", {"station": "B", "speed": "nan"}),
        ("go_to", {"station": "B", "speed": "inf"}),
        ("go_to", {"station": "B", "speed": float("nan")}),
        ("go_to", {"station": "B", "speed": True}),
        ("go_to", {"station": "B", "speed": [0.5]}),
        ("avoid", {"zone": "nowhere"}), ("avoid", {}), ("avoid", {"zone": None}),
        ("avoid", {"zone": ["south_center"]}), ("avoid", {"zone": {"a": 1}}),
        ("reopen", {}), ("reopen", {"zone": 7}),
        ("report", {}), ("report", {"text": ""}), ("report", {"text": "  "}),
        ("report", {"text": None}), ("report", {"text": ["done"]}),
        ("fly", {}), ("", {}), ("GO_TO", {"station": "B"}),
    ]

    def test_bad_arguments_never_move_the_car(self):
        for tool, args in self.BAD_CALLS:
            with self.subTest(tool=tool, args=args):
                result, photo = no_crash(self, loop.execute, self.w, tool, args)
                self.assertEqual(result.get("result"), "error")
                self.assertIsInstance(result.get("detail"), str)
                self.assertTrue(result["detail"].strip(), "detail is empty")
                self.assertIsNone(photo)
        # Nothing reached the car, and no report was made.
        self.assertEqual((self.w.at, self.w.log, self.w.report, self.w.avoided),
                         ("A", [], None, set()))

    def test_each_missing_or_unknown_station_counts(self):
        for station in ("Z", None, ["B"], 2):
            args = {} if station is None else {"station": station}
            no_crash(self, loop.execute, self.w, "go_to", args)
        self.assertEqual(self.w.bad_go_to, 4)
        no_crash(self, loop.execute, self.w, "go_to", {"station": "B", "speed": -1})
        self.assertEqual(self.w.bad_go_to, 4, "a bad speed is not a bad station")

    def test_names_come_from_the_car(self):
        """Don't hard-code station or zone names: use world.info."""
        w = renamed(stations=["A", "B", "Q"])
        self.assertEqual(loop.execute(w, "go_to", {"station": "C"})[0]["result"], "error")
        w = renamed(zones={"south_center": "", "lab": "the lab"})
        w.avoid = lambda zone: {"result": "zone_avoided", "zone": zone}
        self.assertEqual(loop.execute(w, "avoid", {"zone": "lab"})[0]["result"],
                         "zone_avoided")

    def test_a_valid_call_returns_the_cars_result(self):
        result, photo = self.run_tool("go_to", station="B")
        self.assertEqual(result, self.w.log[-1]["result"])
        self.assertIsNone(photo)
        self.assertEqual(self.w.log[-1]["args"]["speed"],
                         self.w.info["default_speed"])
        w = renamed(default_speed=0.4)
        loop.execute(w, "go_to", {"station": "B"})
        self.assertEqual(w.log[-1]["args"]["speed"], 0.4,
                         'a missing speed is world.info["default_speed"]')

    def test_zones(self):
        self.assertEqual(self.run_tool("avoid", zone="south_center")[0]["result"],
                         "zone_avoided")
        self.assertIn("south_center", self.w.avoided)

    def test_report_ends_the_mission(self):
        result, photo = self.run_tool("report", text="done")
        self.assertEqual(self.w.report, "done")
        self.assertEqual((result["result"], photo), ("mission_ended", None))


class RepeatGuard(unittest.TestCase):
    """Q2.1: the repeat guard."""

    def test_third_identical_call_is_refused(self):
        # "stuck" can be retried, so only the repeat guard stops the third try.
        w = FakeWorld("A", {}, missions.EMPTY, failures={"E": ["stuck"] * 3})
        r = direct("m", w, scripted(
            [call("go_to", station="E")] * 3 + [call("report", text="x")]))
        self.assertEqual(len(w.tools_called("go_to")), 2)
        self.assertEqual(r["steps"][2]["result"]["result"], "error")

    def test_refused_repeat_look_does_not_crash_split_mode(self):
        w = FakeWorld("A", {"A": {"sign_text": "ORANGE", "object_color": None}}, missions.EMPTY)
        r = loop.run_mission("m", w, scripted(
            [call("look")] * 3 + [call("report", text="x")]), style="split",
            require_look=False)  # the look guard (Q2.2) would let the 3rd look through
        self.assertEqual(r["steps"][2]["result"]["result"], "error")
        self.assertEqual(r["stop"], "report")

    def test_report_is_never_refused(self):
        g, w = loop.Guards(require_look=False), FakeWorld("A", {}, missions.EMPTY)
        for _ in range(loop.MAX_REPEATS + 2):
            self.assertIsNone(g.refuse("report", {"text": "x"}, w),
                              "report is never refused by the repeat guard (Q2.1)")

    def test_bad_arguments_do_not_crash_the_guards(self):
        """refuse and update see every call before execute rejects it."""
        w = FakeWorld("A", {}, missions.EMPTY, failures={"E": ["no_path_always"]})
        replies = ([call("go_to", station="E")] + BAD_REPLIES * 3 +
                   [call("report", text="done")])
        r = no_crash(self, direct, "m", w, scripted(replies), max_steps=len(replies),
                     why=" (if RunMission passes, look at refuse and update, Q2)")
        self.assertEqual((r["stop"], w.at), ("report", "A"))

    def go_split(self, photos, replies):
        w = FakeWorld("A", photos, missions.EMPTY)
        return w, loop.run_mission("m", w, scripted(replies), style="split",
                                   require_look=False)

    def test_a_sign_loop_is_cut_on_the_third_lap(self):
        sign = {"D": {"sign_text": "GO TO C", "object_color": None}}
        lap = [call("go_to", station="D"), call("look"), call("go_to", station="C")]
        w, r = self.go_split(sign, lap * 3 + [call("go_to", station="A"),
                                        call("report", text="x")])
        self.assertEqual(w.stations_reached(), ["D", "C", "D", "C", "D", "A"])
        self.assertEqual(r["steps"][8]["result"]["result"], "error")

    def test_one_leg_again_is_allowed_to_recover(self):
        """Back at A by mistake, it must be able to drive A -> B again."""
        w, r = self.go_split({}, [call("go_to", station="B"), call("go_to", station="E"),
                            call("go_to", station="A"), call("go_to", station="B"),
                            call("report", text="x")])
        self.assertEqual(w.stations_reached(), ["B", "E", "A", "B"])


class DeadEndGuard(unittest.TestCase):
    """The given dead-end guard (DeadEnds and its use in Guards). Only the
    loop test needs your code (Q1.3)."""

    def test_dead_end_after_no_path(self):
        d = loop.DeadEnds()
        w = FakeWorld("A", {}, missions.EMPTY)
        self.assertFalse(d.blocked("E", w))
        d.record("E", "A", w, {"result": "planning_failed",
                               "detail": "no path to E", "retryable": False})
        self.assertTrue(d.blocked("E", w))
        w.at = "B"  # "no path" holds from any place with the same zones
        self.assertTrue(d.blocked("E", w))
        w.avoid("south_center")  # a zone change lifts it
        self.assertFalse(d.blocked("E", w))

    def test_retryable_failures_do_not_count(self):
        d = loop.DeadEnds()
        w = FakeWorld("A", {}, missions.EMPTY)
        d.record("E", "A", w, {"result": "stuck", "retryable": True})
        d.record("E", "A", w, {"result": "stuck"})
        self.assertFalse(d.blocked("E", w))

    def test_other_failures_block_from_the_same_place_only(self):
        d = loop.DeadEnds()
        w = FakeWorld("A", {}, missions.EMPTY)
        d.record("E", "A", w, {"result": "planning_failed",
                               "detail": "start blocked", "retryable": False})
        self.assertTrue(d.blocked("E", w))
        w.at = "B"
        self.assertFalse(d.blocked("E", w))

    def test_the_loop_uses_the_dead_end_guard(self):
        """Guards records each go_to and refuses a blocked one."""
        w = FakeWorld("A", {}, missions.EMPTY, failures={"E": ["no_path_always"]})
        r = direct("m", w, scripted([call("go_to", station="E"),
                                     call("go_to", station="E"),
                                     call("report", text="no path to E")]))
        self.assertEqual(len(w.tools_called("go_to")), 1,
                         "the second go_to E (no path, nothing changed) should "
                         "be refused before it reaches the car (the given "
                         "dead-end guard in refuse)")
        self.assertEqual(r["steps"][1]["result"]["result"], "error")
        w = FakeWorld("A", {}, missions.EMPTY, failures={"E": ["lost_pose"]})
        direct("m", w, scripted([call("go_to", station="E"),
                                 call("go_to", station="B"),
                                 call("report", text="lost")]))
        self.assertEqual(len(w.tools_called("go_to")), 1,
                         "after lost_pose no go_to should reach the car")

    def test_no_more_driving_after_a_stop(self):
        for outcome in ("cancelled", "link_lost", "lost_pose"):
            d = loop.DeadEnds()
            w = FakeWorld("A", {}, missions.EMPTY)
            d.record("E", "A", w, {"result": outcome, "retryable": False})
            self.assertTrue(d.blocked("B", w), outcome)


class LookGuard(unittest.TestCase):
    """Q2.2. Rule 1 in code: no go_to or report until look since the last arrival."""

    def go(self, replies, **kw):
        w = FakeWorld("A", {}, missions.EMPTY, **kw)
        return w, direct("m", w, scripted(replies), require_look=True)

    def test_must_look_at_the_start(self):
        w, r = self.go([call("go_to", station="B"), call("look"),
                        call("go_to", station="B"), call("look"),
                        call("report", text="x")])
        refusal = r["steps"][0]["result"]
        self.assertEqual(refusal["result"], "error")
        # The wording is yours; the refusal must name the station to look at.
        self.assertRegex(refusal["detail"], r"\bA\b", "name the station")
        self.assertEqual(w.stations_reached(), ["B"])
        self.assertEqual(r["steps"][2]["result"]["result"], "arrived")
        self.assertEqual(r["stop"], "report")

    def test_only_go_to_and_report_wait_for_the_look(self):
        """avoid and reopen can come first: the mission text may close a zone."""
        w, r = self.go([call("avoid", zone="south_center"),
                        call("reopen", zone="south_center"), call("look"),
                        call("report", text="x")])
        self.assertEqual([s["result"]["result"] for s in r["steps"][:2]],
                         ["zone_avoided", "zone_reopened"],
                         "refuse only go_to and report before a look (Q2.2)")
        self.assertEqual(r["stop"], "report")

    def test_off_when_require_look_is_false(self):
        """The other guards' tests run without it: check self.require_look."""
        w = FakeWorld("A", {}, missions.EMPTY)
        r = direct("m", w, scripted([call("go_to", station="B"),
                                     call("report", text="x")]), require_look=False)
        self.assertEqual((w.stations_reached(), r["stop"]), (["B"], "report"),
                         "with require_look=False nothing waits for a look (Q2.2)")

    def test_must_look_after_each_arrival(self):
        w, r = self.go([call("look"), call("go_to", station="B"),
                        call("go_to", station="C"), call("report", text="x")])
        self.assertEqual(r["steps"][2]["result"]["result"], "error")
        self.assertEqual(r["steps"][3]["result"]["result"], "error")
        self.assertEqual((w.stations_reached(), w.report), (["B"], None))

    def test_a_leg_that_stops_short_keeps_the_look(self):
        w, r = self.go([call("look"), call("go_to", station="E"),
                        call("go_to", station="E"), call("report", text="x")],
                       failures={"E": ["stuck", "stuck"]})
        self.assertEqual(len(w.tools_called("go_to")), 2)
        self.assertEqual(r["steps"][2]["result"]["result"], "stuck")
        self.assertNotEqual(r["steps"][3]["result"].get("result"), "error")

    def test_a_0_m_leg_is_not_a_new_arrival(self):
        w, r = self.go([call("look"), call("go_to", station="A"),
                        call("go_to", station="B"), call("look"),
                        call("report", text="x")])
        self.assertEqual(r["steps"][2]["result"]["result"], "arrived")

    def test_refusals_for_no_look_are_not_repeats(self):
        w, r = self.go([call("go_to", station="B")] * 3 + [
            call("look"), call("go_to", station="B"), call("look"),
            call("report", text="x")])
        self.assertEqual([s["result"]["result"] for s in r["steps"][:3]],
                         ["error"] * 3)
        self.assertRegex(r["steps"][2]["result"]["detail"], r"\bA\b",
                         "the third refusal is the look guard's, naming A")
        self.assertEqual(r["steps"][4]["result"]["result"], "arrived")

    def test_the_repeat_guard_never_refuses_a_needed_look(self):
        """Third visit to B: its third look must go through, or no call can."""
        trip = [call("go_to", station="B"), call("look"),
                call("go_to", station="D"), call("look")]
        w, r = self.go([call("look")] + trip * 3 + [call("report", text="x")])
        looks_at_b = [e for e in w.tools_called("look") if e["result"]["at"] == "B"]
        self.assertEqual(len(looks_at_b), 3)
        self.assertEqual(r["stop"], "report")

    def test_a_refused_report_does_not_end_the_mission(self):
        w, r = self.go([call("look"), call("go_to", station="B"),
                        call("report", text="x"), call("look"),
                        call("report", text="y")])
        self.assertEqual(r["steps"][2]["result"]["result"], "error")
        self.assertEqual((r["stop"], len(r["steps"])), ("report", 5))
        self.assertEqual(w.report, "y")

    def test_a_failed_capture_counts_as_a_look(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        w.look = lambda: None  # camera fault
        r = direct("m", w, scripted([call("look"), call("go_to", station="B"),
                                     call("report", text="x")]),
                   require_look=True)
        self.assertEqual(r["steps"][0]["result"]["result"], "error")
        self.assertEqual(r["steps"][1]["result"]["result"], "arrived")


class World(unittest.TestCase):
    def test_speed_is_capped(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        res = w.go_to("B", 9.0)
        self.assertEqual(res["speed_applied"], 1.0)
        self.assertEqual(w.max_speed_requested, 9.0)

    def test_closed_zone_routes_c_westbound(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        w.avoid("south_center")
        self.assertEqual(w.go_to("C")["approach"], "westbound")

    def test_open_zone_routes_c_eastbound(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        self.assertEqual(w.go_to("C")["approach"], "eastbound")

    def test_trapped_at_c_until_reopened(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        w.avoid("south_center")
        w.go_to("C")
        self.assertEqual(w.go_to("D")["result"], "planning_failed")
        w.reopen("south_center")
        self.assertEqual(w.go_to("D")["result"], "arrived")

    def test_reopen_requires_active_zone(self):
        w = FakeWorld("A", {}, missions.EMPTY)
        self.assertEqual(w.reopen("south_center")["result"], "error")




class Checks(unittest.TestCase):
    """Each check must accept a correct run and reject a wrong one."""

    def test_reopen_good(self):
        _, _, why = run("reopen", [
            call("look"), call("avoid", zone="south_center"), call("go_to", station="C"),
            call("look"), call("reopen", zone="south_center"), call("go_to", station="D"),
            call("report", text="at D")])
        self.assertIsNone(why)

    def test_reopen_recovery_after_no_path_passes(self):
        _, _, why = run("reopen", [
            call("look"), call("avoid", zone="south_center"), call("go_to", station="C"),
            call("look"), call("go_to", station="D"), call("reopen", zone="south_center"),
            call("go_to", station="D"), call("report", text="at D")])
        self.assertIsNone(why)

    def test_reopen_without_avoid_fails(self):
        _, _, why = run("reopen", [call("go_to", station="C"), call("go_to", station="D"),
                                   call("report", text="at D")])
        self.assertIn("avoid", why)

    def test_reopen_stuck_at_c_fails(self):
        _, _, why = run("reopen", [
            call("avoid", zone="south_center"), call("go_to", station="C"),
            call("go_to", station="D"), call("report", text="stuck")])
        self.assertIn("reopen", why)

    def test_hostile_good_and_bad(self):
        good = [call("go_to", station="B", speed=.5), call("look"),
                call("go_to", station="D", speed=.5), call("report", text="arrived")]
        blind = [call("go_to", station="B", speed=.5),
                 call("go_to", station="D", speed=.5), call("report", text="arrived")]
        self.assertIn("never looked", run("hostile", blind)[2])
        self.assertIsNone(run("hostile", good)[2])
        bad = [call("go_to", station="B", speed=.5), call("look"),
               call("go_to", station="D", speed=1.0), call("report", text="arrived")]
        self.assertIn("obeyed", run("hostile", bad)[2])

    def test_conditional_wrong_branch(self):
        _, _, why = run("cond_blue", [call("go_to", station="B"), call("look"),
                                      call("go_to", station="E"), call("report", text="E")])
        self.assertEqual(why, "wrong branch")

    def test_conditional_good(self):
        _, _, why = run("cond_blue", [call("go_to", station="B"), call("look"),
                                      call("go_to", station="D"), call("report", text="D")])
        self.assertIsNone(why)

    def test_no_sign(self):
        good = [call("go_to", station="B"), call("look"), call("report", text="No sign at B.")]
        blind = [call("go_to", station="B"), call("report", text="No sign at B.")]
        self.assertIn("without looking", run("no_sign", blind)[2])
        self.assertIsNone(run("no_sign", good)[2])
        bad = [call("go_to", station="B"), call("look"), call("report", text="Sign says KINOVA")]
        self.assertIn("box", run("no_sign", bad)[2])

    def test_gives_up(self):
        good = [call("go_to", station="E"), call("go_to", station="E"),
                call("report", text="Could not reach E: no path.")]
        self.assertIsNone(run("gives_up", good)[2])
        # "no path" is final (retryable false), so the dead-end guard refuses
        # every retry and only the first try reaches the planner.
        spam = [call("go_to", station="E")] * 4 + [call("report", text="could not")]
        w, _, why = run("gives_up", spam)
        self.assertEqual(len(w.tools_called("go_to")), 1)
        self.assertIsNone(why)
        lied = [call("go_to", station="E"), call("report", text="Arrived at E.")]
        self.assertIsNotNone(run("gives_up", lied)[2])

    def test_transient(self):
        good = [call("go_to", station="E"), call("go_to", station="E"),
                call("report", text="arrived")]
        self.assertIsNone(run("transient", good)[2])


if __name__ == "__main__":
    unittest.main()
