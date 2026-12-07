#!/usr/bin/env python3
"""Print how to lay out a mission on the floor, or save it as a mission file.

    rosrun agent mission_setup.py W1                 # one practice mission
    rosrun agent mission_setup.py --all              # every practice mission
    rosrun agent mission_setup.py my_mission.yaml    # your own mission file
    rosrun agent mission_setup.py W1 --save my_mission.yaml   # a file to edit

A mission file runs with run_mission.py --mission-file and is graded with
check_run.py; the handout describes the format.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import argparse  # noqa: E402

from agent import mission_file, missions  # noqa: E402


def get(name):
    """A practice mission by name, or a mission file by path."""
    if name in missions.PRACTICE:
        return mission_file.from_practice(name)
    if os.path.isfile(name):
        return mission_file.load(name)
    raise ValueError("{} is neither a practice mission ({}) nor a file".format(
        name, ", ".join(missions.PRACTICE)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mission", nargs="?", help="W1, W2, W3, E1, E1b, E2, or a mission file")
    ap.add_argument("--all", action="store_true", help="every practice mission")
    ap.add_argument("--save", metavar="FILE", help="write the mission as a mission file")
    a = ap.parse_args()
    if a.all == bool(a.mission):
        ap.error("give one mission, or --all")
    try:
        chosen = [get(n) for n in (missions.PRACTICE if a.all else [a.mission])]
    except ValueError as err:
        ap.error(str(err))
    if a.save:
        if a.all:
            ap.error("--save takes one mission")
        with open(a.save, "w") as f:
            f.write(mission_file.dump(chosen[0]))
        print("saved", a.save)
        return
    for i, m in enumerate(chosen):
        if i:
            print()
        print("\n".join(mission_file.setup_sheet(m)))


if __name__ == "__main__":
    main()
