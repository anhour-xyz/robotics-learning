#!/usr/bin/env python3
"""Run one mission on the real car (or the sim), printing each step live.

The car's ROS stack and agent_service must be running, ROS_MASTER_URI must
point at the car, and the model must be reachable (AGENT_MODEL_URL and
AGENT_API_KEY, which a login shell on the course laptops sets).
When car.launch plans remotely (the default), plan_server.launch must be
running on this laptop too, with the same half:

    roslaunch agent plan_server.launch half:=west

Before starting, this checks that the model answers and that plan_server is
up, and stops with a message if not. --allow-car-planning skips the
plan_server check, for when slow planning on the car is intended.

    python scripts/run_mission.py --start A "Look for a sign here before you \
leave. Then go to station C, look at the sign there, and report the word on it."

A practice mission by name takes its text and start station from the mission
table, and with --sim-photos a floor photo of the card at each station:

    rosrun agent run_mission.py --mission W1 --sim-photos

Your own mission works the same from a mission file (mission_setup.py makes
one): rosrun agent run_mission.py --mission-file my_mission.yaml --sim-photos
The run file keeps the mission, so check_run.py grades it.

look() captures a frame from the car's camera by default. --sim-photos uses
recorded photos instead (for the sim, which has no camera). Ctrl-C cancels
the current leg on the car. Each run is saved as JSON in --out-dir, also
when it is stopped with Ctrl-C, SIGTERM or a closed terminal: then it has
the steps so far and stop "cancelled" (stop "error" if run_mission.py crashed).

If the car's pose can't be confirmed at the start station (in sim: the car is
still where the last run left it), it stops before the first step: put the
car at the start station and run again, or pass --ignore-start-pose.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import argparse  # noqa: E402
import json  # noqa: E402
import signal  # noqa: E402
import time  # noqa: E402

from agent import loop  # noqa: E402


def preflight(allow_car_planning):
    """Return a list of problems that would spoil the mission, before any driving."""
    import urllib.request
    import rospy
    problems = []
    models_url = loop.URL.rsplit("/chat/completions", 1)[0] + "/models"
    headers = {"Authorization": "Bearer " + loop.API_KEY} if loop.API_KEY else {}
    try:
        urllib.request.urlopen(urllib.request.Request(models_url, headers=headers),
                               timeout=10).read()
    except Exception as err:  # noqa: BLE001 - any failure means no model
        hint = "" if loop.API_KEY else " AGENT_API_KEY isn't set: open a new login shell."
        problems.append("the model doesn't answer at {} ({}).{}".format(
            models_url, err, hint))
    remote = rospy.get_param("/car/agent_service/remote_planner", None)
    if remote is None:
        problems.append("agent_service isn't running on the car "
                        "(no /car/agent_service parameters): start car.launch.")
    elif remote and not allow_car_planning:
        try:
            rospy.wait_for_service(remote, timeout=3)
        except rospy.ROSException:
            problems.append(
                "plan_server isn't running ({} not found), so the car would plan "
                "on its own CPU, at 75-90 s a leg. On this laptop run: roslaunch "
                "agent plan_server.launch half:=<same half as car.launch>. Or pass "
                "--allow-car-planning.".format(remote))
    return problems


class Printing(object):
    """Wraps the model so each decision and result prints as it happens."""

    def __init__(self, model):
        self.model = model
        self.calls = 0

    def __call__(self, messages):
        last = messages[-1]["content"]
        if isinstance(last, str) and last.startswith("Result:"):
            print("   " + last.splitlines()[0][:200], flush=True)
        t = time.time()
        text, tokens, finish = self.model(messages)
        self.calls += 1
        print("{:2d} [{:.1f}s] {}".format(self.calls, time.time() - t,
                                         text.strip()[:300]), flush=True)
        return text, tokens, finish


def resolve(ap, a):
    """(mission text, start, mission dict from mission_file or None)."""
    from agent import mission_file, missions
    if a.mission and a.mission_file:
        ap.error("give --mission or --mission-file, not both")
    if a.mission or a.mission_file:
        if a.text:
            ap.error("give a mission text or a mission, not both")
        try:
            m = (mission_file.load(a.mission_file) if a.mission_file
                 else mission_file.from_practice(a.mission))
        except KeyError:
            ap.error("--mission must be one of {}".format(", ".join(missions.PRACTICE)))
        except (OSError, ValueError) as err:
            ap.error(str(err))
        if a.start and a.start != m["start"]:
            ap.error("{} starts at {}, not {}".format(m["name"], m["start"], a.start))
        return m["text"], m["start"], m
    if not a.text:
        ap.error("give a mission text, or --mission NAME ({})".format(
            ", ".join(missions.PRACTICE)))
    if not a.start:
        ap.error("--start is needed with a mission text")
    return a.text, a.start, None


def sim_signs(practice, sim_photos, seed=None):
    """The SimPhotos signs: a photo per station for a practice mission, else
    none (every look sees no card). Prints any station left with a canned read."""
    import random
    from agent import sim_look
    if not (practice and sim_photos):
        return {}
    from agent import mission_file
    signs, missing = sim_look.practice_signs(mission_file.as_practice(practice),
                                             random.Random(seed))
    if missing:
        print("note: no floor photo of the card at {}; look() there returns its "
              "text".format(", ".join(missing)))
    return signs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?", help="the mission text (or use --mission)")
    ap.add_argument("--mission", help="a practice mission by name: W1, W2, W3 (west), "
                    "E1, E1b, E2 (east)")
    ap.add_argument("--mission-file", help="your own mission (mission_setup.py makes one)")
    ap.add_argument("--start", help="start station (with --mission it comes from the "
                    "mission); the car sets its pose from it, so put the car there first")
    ap.add_argument("--sim-photos", action="store_true",
                    help="use recorded photos instead of the camera; with --mission, "
                    "a floor photo of the mission's card at each station")
    ap.add_argument("--seed", type=int, default=None,
                    help="with --sim-photos: fix which photo of each card is used")
    ap.add_argument("--out-dir", default=os.path.join(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))), "runs"),
        help="where the run is saved (default: the package's runs/ folder)")
    ap.add_argument("--max-steps", type=int, default=loop.MAX_STEPS)
    ap.add_argument("--allow-car-planning", action="store_true",
                    help="run even if plan_server isn't up on the laptop")
    ap.add_argument("--ignore-start-pose", action="store_true",
                    help="run even if the car's pose isn't confirmed at the start station")
    a = ap.parse_args()
    text, start, practice = resolve(ap, a)

    import rospy
    from agent.carworld import CarWorld
    from agent.ros_client import RosClient
    rospy.init_node("run_mission", anonymous=True, disable_signals=True)
    problems = preflight(a.allow_car_planning)
    if problems:
        for p in problems:
            print("not starting:", p)
        sys.exit(1)
    photos = None
    if a.sim_photos:
        from agent import missions
        from agent.sim_look import SimPhotos
        photos = SimPhotos(sim_signs(practice, True, a.seed), missions.EMPTY)
    world = CarWorld(RosClient(), start, photos=photos,
                     photo_dir=os.path.join(a.out_dir, "captures"))
    print("mission", world.mission_id, "| stations", world.info["stations"],
          "| zones", list(world.info["zones"]), flush=True)
    if world.begin_detail and not a.ignore_start_pose:
        print("not starting: {}. Put the car at station {} (in sim: restart sim.launch, "
              "or 2D Pose Estimate in RViz) and run again; --ignore-start-pose runs "
              "anyway.".format(world.begin_detail, start))
        sys.exit(1)

    def on_term(signum, frame):  # SIGTERM and a closed terminal take the Ctrl-C path
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, on_term)
    t0 = time.time()
    steps = []
    crash = None
    try:
        run = loop.run_mission(text, world, Printing(loop.HttpModel()),
                               max_steps=a.max_steps, steps=steps)
    except KeyboardInterrupt:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, signal.SIG_IGN)  # let the save finish
        run = {"stop": "cancelled", "steps": steps}
    except Exception as err:  # save what there is, then show the error
        crash = err
        run = {"stop": "error", "error": repr(err), "steps": steps}
    # Save before printing anything: after a closed terminal, printing fails.
    if not os.path.isdir(a.out_dir):
        os.makedirs(a.out_dir)
    path = os.path.join(a.out_dir, world.mission_id + ".json")
    with open(path, "w") as f:
        json.dump({"mission": text, "start": start, "run": run,
                   "mission_name": practice and practice["name"],
                   "half": practice and practice["half"],
                   "mission_spec": practice,
                   "seconds": round(time.time() - t0, 1),
                   "log": world.log, "legs": world.legs,
                   "report": world.report}, f, indent=1, default=str)
    try:
        if run["stop"] == "cancelled":
            print("\ninterrupted: the leg was cancelled on the car")
        print("\nstop:", run["stop"], "| report:", world.report,
              "| {:.0f} s".format(time.time() - t0))
        print("saved", path)
    except OSError:
        pass
    if crash is not None:
        raise crash


if __name__ == "__main__":
    main()
