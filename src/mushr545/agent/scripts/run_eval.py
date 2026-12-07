#!/usr/bin/env python3
"""Run every mission against the live model and write results."""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "src"))

import argparse
import sys
import collections
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from agent import loop
from agent import missions
from agent.carworld import CarWorld
from agent.progress import Progress
from agent.transcript import print_steps, short
from agent.fake_service import FakeClock, FakeService
from agent.sim_look import SimPhotos
from agent.world import FakeWorld

ap = argparse.ArgumentParser()
ap.add_argument("--repeats", type=int, default=5)
ap.add_argument("--temperature", type=float, default=0.3)
PKG = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
ap.add_argument("--out", default="run.jsonl",
                help="results file; a bare file name goes in the package's results/ folder")
ap.add_argument("--set", choices=("main", "holdout", "harder", "stage2", "floor"), default="main")
ap.add_argument("--style", choices=("direct", "split"), default="split")
ap.add_argument("--model", default=loop.MODEL)
ap.add_argument("--url", default=loop.URL)
ap.add_argument("--max-tokens", type=int, default=loop.MAX_TOKENS)
ap.add_argument("--thinking", choices=("on", "off", "model-default"), default="off")
ap.add_argument("--reads", default=None, help="JSON of saved reads, to fix the vision input")
ap.add_argument("--reader-url", default=None, help="separate vision server")
ap.add_argument("--reader-model", default=loop.MODEL)
ap.add_argument("--workers", type=int, default=4)
ap.add_argument("--layout", choices=("stage1", "west", "east"), default="stage1")
ap.add_argument("--only", nargs="+", default=None, help="mission names to run")
ap.add_argument("--variants", nargs="+", default=None, help="photo variants to run, e.g. 1.5m")
ap.add_argument("--show", metavar="FILE", default=None,
                help="don't run anything: print the summary of a saved results file "
                     "(a bare name is looked up in results/)")
ap.add_argument("--compare", metavar="FILE", nargs="+", default=None,
                help="don't run anything: print a Markdown table of pass rates, one "
                     "column per saved results file (for the writeup)")
ap.add_argument("--mission", default=None,
                help="with --show: print one failed run of this mission, step by step")
ap.add_argument("--pick", type=int, default=1,
                help="with --show --mission: which failed run to print (1, 2, ...)")
ap.add_argument("--passed", action="store_true",
                help="with --show --mission: print a passing run instead")
ap.add_argument("--notes", action="store_true",
                help="with --show --mission: also print the model's remaining and note")
ap.add_argument("--world", choices=("fake", "carworld", "ros"), default="fake",
                help="carworld: CarWorld and the fake service. ros: CarWorld and the "
                     "real agent_service, one mission at a time (start the sim first)")
a = ap.parse_args()
if not os.path.dirname(a.out):
    a.out = os.path.join(PKG, "results", a.out)


def find_results(name):
    """A results file: the path as given, else a bare name in results/ or
    writeup/results/."""
    if os.path.isfile(name) or os.path.dirname(name):
        return name
    for folder in ("results", os.path.join("writeup", "results")):
        path = os.path.join(PKG, folder, name)
        if os.path.isfile(path):
            return path
    return os.path.join(PKG, "results", name)


def load_rows(path):
    if not os.path.isfile(path):
        sys.exit("no results file " + path)
    rows = [json.loads(l) for l in open(path) if l.strip()]
    if not rows:
        sys.exit("no runs in " + path)
    return rows


if a.show:
    a.show = find_results(a.show)
if a.compare:
    a.compare = [find_results(f) for f in a.compare]
if a.set == "stage2" and a.world != "carworld":
    ap.error("--set stage2 needs --world carworld")
THINK = {"model-default": None, "on": True, "off": False}[a.thinking]
SAVED = json.load(open(a.reads)) if a.reads else None


def make_reader(seed):
    if SAVED:
        return lambda path: dict(SAVED[os.path.basename(path)])
    if a.reader_url:
        m = loop.HttpModel(0.0, seed, a.reader_url, a.reader_model)
        return lambda path: loop.read_photo(path, m)
    return None


class SimCarWorld(CarWorld):
    """CarWorld on the real service, graded for zone crossings from its log."""
    truly_closed = ()
    layout = None

    @property
    def crossed_closed_zone(self):
        return missions.crossed_from_log(self, self.layout, self.truly_closed)


def one(job):
    (name, text, kw, check, variant), seed = job
    t0 = time.time()
    if a.world == "ros":
        from agent.ros_client import RosClient
        kw = dict(kw)
        start, signs = kw.pop("start"), kw.pop("signs")
        world = SimCarWorld(RosClient(), start,
                            photos=SimPhotos(signs, missions.EMPTY))
        world.truly_closed = kw.get("truly_closed", ())
        world.layout = kw.get("layout") or LAYOUT
    elif a.world == "carworld":
        kw = dict(kw)
        start, signs = kw.pop("start"), kw.pop("signs")
        clock = FakeClock()
        svc = FakeService(clock, start, signs=signs, default_photo=missions.EMPTY, **kw)
        world = CarWorld(svc, start, photos=SimPhotos(signs, missions.EMPTY),
                         sleep=clock.sleep, now=clock.now)
    else:
        world = FakeWorld(default_photo=missions.EMPTY, **kw)
    run = loop.run_mission(text, world, loop.HttpModel(a.temperature, seed, a.url, a.model, a.max_tokens, THINK),
                           style=a.style, reader=make_reader(seed))
    why = check(world, run)
    return dict(mission=name, variant=variant, seed=seed, passed=why is None,
                text=text, start=kw.get("start"), set=a.set, layout=a.layout,
                why=why, stop=run["stop"], report=world.report, at=world.at,
                steps=run["steps"], bad_replies=run["bad_replies"],
                truncated=run["truncated"], calls=run["model_calls"],
                max_prompt_tokens=run["max_prompt_tokens"],
                mean_seconds=run["mean_seconds"], wall_s=round(time.time() - t0, 1),
                mission_id=getattr(world, "mission_id", None))


def show_name(path):
    """How to name a results file for --show: bare if it's in results/."""
    if os.path.dirname(os.path.abspath(path)) == os.path.join(PKG, "results"):
        return os.path.basename(path)
    return path


def summary(rows):
    """The pass table, then each distinct failure reason with its count."""
    print("{:14s}{:>8s}{:>7s}{:>6s}{:>7s}{:>9s}{:>7s}".format(
        "mission", "pass", "steps", "bad", "trunc", "maxtok", "s/step"))
    by = collections.OrderedDict()
    for r in rows:
        by.setdefault(r["mission"], []).append(r)
    for name, rs in list(by.items()) + [("ALL", rows)]:
        n = len(rs)
        print("{:14s}{:>8s}{:7.1f}{:6d}{:7d}{:9d}{:7.2f}".format(
            name, "{}/{}".format(sum(r["passed"] for r in rs), n),
            sum(r["calls"] for r in rs) / n, sum(r["bad_replies"] for r in rs),
            sum(r["truncated"] for r in rs), max(r["max_prompt_tokens"] for r in rs),
            sum(r["mean_seconds"] for r in rs) / n))
    print("\nfailures:")
    c = collections.Counter((r["mission"], r["variant"], str(r["why"])[:80])
                            for r in rows if not r["passed"])
    for k, v in sorted(c.items()):
        print(" ", v, *k)


def transcript(r, notes=False):
    """One run, one line per step."""
    print("{}  variant {}  seed {}  {}".format(
        r["mission"], r["variant"], r["seed"],
        "PASSED" if r["passed"] else "FAILED: " + str(r["why"])))
    if r.get("text"):
        print("mission: {}  (start {})".format(r["text"], r.get("start")))
    print_steps(r["steps"], notes)
    print("stop: {}   report: {}".format(r["stop"], short(r.get("report") or "", 200)))
    extra = ""
    if r.get("set", "main") != "main":
        extra += " --set " + r["set"]
    if r.get("layout", "stage1") != "stage1":
        extra += " --layout " + r["layout"]
    print("\nreplay it live: rosrun agent watch_mission.py {} --variant {} --seed {}{}".format(
        r["mission"], r["variant"], r["seed"], extra))


if a.compare:
    tables = [(os.path.splitext(os.path.basename(f))[0], load_rows(f)) for f in a.compare]
    names = []
    for _, rows in tables:
        for r in rows:
            if r["mission"] not in names:
                names.append(r["mission"])

    def cell(rows):
        return "{}/{}".format(sum(r["passed"] for r in rows), len(rows)) if rows else "-"
    print("| mission | " + " | ".join(t for t, _ in tables) + " |")
    print("|---|" + "---|" * len(tables))
    for name in names:
        print("| {} | ".format(name) + " | ".join(
            cell([r for r in rows if r["mission"] == name]) for _, rows in tables) + " |")
    print("| **ALL** | " + " | ".join("**{}**".format(cell(rows)) for _, rows in tables) + " |")
    sys.exit(0)

if a.show:
    rows = load_rows(a.show)
    if not a.mission:
        print("results:", a.show, " runs", len(rows))
        summary(rows)
        if any(not r["passed"] for r in rows):
            print("\nTo see one failed run step by step:\n  rosrun agent run_eval.py "
                  "--show {} --mission <name> [--pick N] [--notes]".format(
                      show_name(a.show)))
        sys.exit(0)
    pool = [r for r in rows if r["mission"] == a.mission and r["passed"] == a.passed]
    if not pool:
        names = sorted(set(r["mission"] for r in rows))
        sys.exit("no {} runs of {!r} in this file. Missions: {}".format(
            "passing" if a.passed else "failed", a.mission, ", ".join(names)))
    if not 1 <= a.pick <= len(pool):
        sys.exit("--pick must be 1 to {}".format(len(pool)))
    print("{} of {} {} runs of {}\n".format(
        a.pick, len(pool), "passing" if a.passed else "failed", a.mission))
    transcript(pool[a.pick - 1], a.notes)
    sys.exit(0)

if a.set == "floor":
    if a.layout == "stage1":
        ap.error("--set floor needs --layout west or east")
    source = missions.floor(a.layout)
else:
    source = {"main": missions.missions, "holdout": missions.holdout,
              "harder": missions.harder, "stage2": missions.stage2}[a.set]()
from agent.layout import LAYOUTS
LAYOUT = LAYOUTS[a.layout]
if a.layout != "stage1" and a.set != "floor":
    source = missions.for_layout(source, LAYOUT)
if a.world == "ros":
    if a.layout == "stage1":
        ap.error("--world ros needs --layout west or east, matching the sim")
    # The real service can't script failures, link drops or refusals.
    source = [m for m in source
              if not set(m[2]) & {"failures", "drops", "refuse"}]
    a.workers = 1  # one car
    import rospy
    rospy.init_node("run_eval", anonymous=True, disable_signals=True)
source = list(source)
if a.only:
    source = [m for m in source if m[0] in a.only]
if a.variants:
    source = [m for m in source if m[4] in a.variants]
jobs = [(m, s) for m in source for s in range(a.repeats)]


# Each run is written to the --out file as it finishes, so stopping early
# (Ctrl-C) keeps the runs that are done. The file is rewritten in job order at
# the end.
os.makedirs(os.path.dirname(a.out), exist_ok=True)
t0 = time.time()
done = {}
stopped = False
with open(a.out, "w") as f, ThreadPoolExecutor(a.workers) as ex:
    futures = {ex.submit(one, job): i for i, job in enumerate(jobs)}
    bar = Progress(len(jobs), a.workers)
    bar.update(0, 0)
    try:
        for fut in as_completed(futures):
            r = fut.result()
            done[futures[fut]] = r
            f.write(json.dumps(r) + "\n")
            f.flush()
            bar.update(len(done), sum(not x["passed"] for x in done.values()))
    except KeyboardInterrupt:
        stopped = True
        for fut in futures:
            fut.cancel()  # runs not started yet; the ones in progress finish
        sys.stderr.write("\nstopping: waiting for the runs in progress...\n")
if stopped:  # pick up the runs that finished while stopping
    for fut, i in futures.items():
        if i not in done and fut.done() and not fut.cancelled() \
                and fut.exception() is None:
            done[i] = fut.result()
bar.finish()
rows = [done[i] for i in sorted(done)]
with open(a.out, "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
if not rows:
    sys.exit("no runs finished")
if stopped:
    print("stopped early: {} of {} runs finished".format(len(rows), len(jobs)))

print("results:", a.out)
print("runs", len(rows), "secs", round(time.time() - t0), "temperature", a.temperature, "style", a.style, "model", a.model, "thinking", a.thinking, "reads", a.reads)
summary(rows)
if any(not r["passed"] for r in rows):
    print("\nTo see one failed run step by step:\n  rosrun agent run_eval.py "
          "--show {} --mission <name> [--pick N] [--notes]".format(show_name(a.out)))
