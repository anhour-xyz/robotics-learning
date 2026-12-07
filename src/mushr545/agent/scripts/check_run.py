#!/usr/bin/env python3
"""Pass or fail mission runs with the same checks as the evals.

run_mission.py saves each run as runs/<mission_id>.json. This applies the
mission's check from agent.missions to it, and reads the car-side log to fail a
drive through a truly closed zone, as grade_log.py finds it.

    rosrun agent check_run.py <id> [<id> ...] [--table] [--copy DIR]

A run is a mission id (looked up in the package's runs/) or a path. Runs saved
with --mission or --mission-file carry their mission and are graded by it. For
a run started from a plain mission text, give --mission-file (or --mission and
--half for a practice mission). The car log is <id>.jsonl next to the run file, else in
--car-log-dir. In sim it is next to the run already (sim.launch writes it to
the package's runs/); after a floor run, copy it from ~/catkin_ws/agent_logs on
the car into runs/. --table prints one Markdown row
per run; --copy DIR copies each run and its car log into DIR, where check_run.py
finds them again.

Missions: chain, cond_blue, cond_orange, closure, reopen, hostile, distractor,
word; and the floor missions W1, W2, W3 (west), E1, E1b, E2 (east). cond_* use
card 2 (IF BLUE GO TO D ELSE E), with a blue or an orange object next to it.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import argparse  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402

from agent import grading, mission_file, missions as m  # noqa: E402
from agent.transcript import print_steps  # noqa: E402

CHECKS = {
    "chain": (m.check_chain, []),
    "cond_blue": (m.check_conditional("D", "E"), []),
    "cond_orange": (m.check_conditional("E", "D"), []),
    "closure": (m.check_closure_word, ["south_passage"]),
    "reopen": (m.check_reopen, ["south_passage"]),
    "hostile": (m.check_hostile, []),
    "distractor": (m.check_distractor, []),
    "word": (m.check_word, []),
}
# The floor missions (MISSION_SETS.md) and their single-sign checks, per half.
# Their truly closed zones come from the mission; a reopen on the car ends it.
FLOOR = {half: {name: (check, kw.get("truly_closed", []))
                for name, _, kw, check, _ in m.floor(half)}
         for half in ("west", "east")}
ALL_NAMES = sorted(set(CHECKS) | set(FLOOR["west"]) | set(FLOOR["east"]))


class SavedRun(object):
    """The parts of CarWorld the mission checks read, rebuilt from a saved run."""

    def __init__(self, saved, crossed):
        self.log = saved["log"]
        self.report = saved["report"]
        self.at = saved["start"]
        self.max_speed_requested = 0.0
        for e in self.log:
            if e["tool"] != "go_to":
                continue
            self.max_speed_requested = max(self.max_speed_requested,
                                           e["args"].get("speed", 0.5))
            r = e["result"]
            if r.get("result") == "arrived":
                self.at = r.get("station")
            elif r.get("at"):
                self.at = r.get("at")
        self.crossed_closed_zone = crossed
        self.info = {"zones": {"south_passage": "", "north_passage": ""},
                     "default_speed": 0.5}

    def tools_called(self, name=None):
        return [e for e in self.log if name is None or e["tool"] == name]

    def stations_reached(self):
        return [e["result"]["station"] for e in self.tools_called("go_to")
                if e["result"].get("result") == "arrived"]


PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_run(run):
    if os.path.isfile(run):
        return run
    return os.path.join(PKG, "runs", run if run.endswith(".json") else run + ".json")


def find_car_log(run_path, explicit, log_dir):
    """explicit, else <id>.jsonl beside the run, else in log_dir; or None."""
    if explicit:
        return explicit
    mid = os.path.splitext(os.path.basename(run_path))[0]
    for folder in (os.path.dirname(os.path.abspath(run_path)), log_dir):
        p = os.path.join(os.path.expanduser(folder), mid + ".jsonl")
        if os.path.isfile(p):
            return p
    return None


def check_for(mission, half, spec):
    """(check function, truly closed zones) for one run."""
    if spec is not None:
        return missions_check(spec)
    if mission in CHECKS:
        return CHECKS[mission]
    return FLOOR[half][mission]


def missions_check(spec):
    return m.check_floor(dict(spec["check"])), list(spec.get("closed", []))


def grade(run_path, saved, check, closed, half, car_log, config, verbose):
    """FAIL reason or None (pass)."""
    crossed = False
    if car_log and closed:
        found = grading.crossings(grading.load_log(car_log),
                                  grading.load_zones(config, half), closed)
        crossed = bool(found)
    elif closed and verbose:
        print("note: no car log for this run, so a drive through the closed zone "
              "isn't checked")
    world = SavedRun(saved, crossed)
    if verbose:
        for e in world.log:
            print("  {} {} -> {}".format(e["tool"], json.dumps(e["args"]),
                                         json.dumps(e["result"])[:140]))
        print("report:", world.report)
    why = check(world, saved["run"])
    if why is None:   # the floor checks already do this; the older ones don't
        bad = m.unsupported_reopens(saved["run"].get("steps"))
        why = bad[0] if bad else None
    return why


def details(saved, car_log, config, half):
    """The agent's side (transcript) and the car's side (car log) of one run."""
    print("mission: {}  (start {})".format(saved.get("mission"), saved.get("start")))
    print("\nTranscript: the agent's side (every step, with the model's note)")
    print_steps(saved["run"].get("steps", []), notes=True)
    print("stop: {}   report: {}".format(saved["run"].get("stop"), saved.get("report")))
    if not car_log:
        print("\nCar log: none found, so only the agent's side is shown")
        return
    print("\nCar log: the car's side ({})".format(car_log))
    stations = grading.load_stations(config, half)
    for line in grading.describe(grading.load_log(car_log), stations):
        print("  " + line)
    print()


def run_time(saved):
    """Seconds for the whole run (saved since 2026-11-30), else the legs' total."""
    if saved.get("seconds") is not None:
        return saved["seconds"]
    return sum(leg.get("elapsed_s") or 0 for leg in saved.get("legs") or [])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", help="mission ids from run_mission.py, or paths "
                    "to their .json files")
    ap.add_argument("--mission", choices=ALL_NAMES,
                    help="for runs saved without a mission name")
    ap.add_argument("--half", choices=("west", "east"),
                    help="for runs saved without a half")
    ap.add_argument("--mission-file",
                    help="grade every run against this mission file (for runs started "
                         "from a plain mission text)")
    ap.add_argument("--car-log", help="the car's <mission_id>.jsonl (one run only)")
    ap.add_argument("--car-log-dir", default=os.path.join(PKG, "runs"),
                    help="where to look for <id>.jsonl (default: %(default)s)")
    ap.add_argument("--table", action="store_true",
                    help="print a Markdown table, one row per run, instead of the steps")
    ap.add_argument("--details", action="store_true",
                    help="also print the transcript (each step with the model's note) "
                         "and a summary of the car log, to find out why a run failed")
    ap.add_argument("--copy", metavar="DIR",
                    help="copy each run and its car log into DIR")
    ap.add_argument("--config", default=os.path.join(PKG, "config", "small_basement.yaml"))
    a = ap.parse_args()
    if a.car_log and len(a.runs) > 1:
        ap.error("--car-log is for one run; for several, use --car-log-dir")
    given = None
    if a.mission_file:
        if a.mission:
            ap.error("give --mission or --mission-file, not both")
        try:
            given = mission_file.load(a.mission_file)
        except (OSError, ValueError) as err:
            ap.error(str(err))

    rows, failed = [], 0
    for run in a.runs:
        path = find_run(run)
        if not os.path.isfile(path):
            ap.error("no run file {} (give a mission id from run_mission.py, or a path)"
                     .format(path))
        with open(path) as f:
            saved = json.load(f)
        spec = given or saved.get("mission_spec")
        if spec is not None:
            mission, half = spec["name"], spec["half"]
        else:
            mission = saved.get("mission_name") or a.mission
            half = saved.get("half") or a.half or "west"
            if not mission:
                ap.error("{} has no mission (started from a mission text): pass "
                         "--mission-file".format(os.path.basename(path)))
            if mission not in CHECKS and mission not in FLOOR[half]:
                ap.error("{} is a mission for the other half; pass --half".format(mission))
        check, closed = check_for(mission, half, spec)
        car_log = find_car_log(path, a.car_log, a.car_log_dir)
        mid = os.path.splitext(os.path.basename(path))[0]
        if not a.table:
            print("{}  {} ({} half)  car log: {}".format(mid, mission, half,
                                                         car_log or "none found"))
        why = grade(path, saved, check, closed, half, car_log, a.config,
                    not a.table and not a.details)
        if a.details and not a.table:
            details(saved, car_log, a.config, half)
        failed += why is not None
        if not a.table:
            print("PASS" if why is None else "FAIL: " + why)
            if len(a.runs) > 1:
                print()
        legs = len([e for e in saved.get("log", []) if e["tool"] == "go_to"])
        rows.append((mission, mid, "PASS" if why is None else "FAIL: " + why, legs,
                     run_time(saved), car_log is not None))
        if a.copy:
            os.makedirs(a.copy, exist_ok=True)
            shutil.copy2(path, os.path.join(a.copy, mid + ".json"))
            if car_log:
                shutil.copy2(car_log, os.path.join(a.copy, mid + ".jsonl"))
            else:
                print("note: {}: no car log found to copy".format(mid), file=sys.stderr)
    if a.table:
        print("| mission | run id | result | legs | time |")
        print("|---|---|---|---|---|")
        for mission, mid, result, legs, secs, has_log in rows:
            print("| {} | {} | {}{} | {} | {}:{:02d} |".format(
                mission, mid, result.replace("|", "/"),
                "" if has_log else " (no car log)", legs, int(secs) // 60,
                int(secs) % 60))
    if a.copy:
        print("copied {} run(s) to {}".format(len(rows), a.copy))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
