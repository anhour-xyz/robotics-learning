#!/usr/bin/env python3
"""Summarise one mission from the car's log, and check for zone crossings.

    python scripts/grade_log.py ~/agent_logs/<mission_id>.jsonl \
        --config config/small_basement.yaml --half west --closed south_passage
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

import argparse  # noqa: E402

from agent import grading  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("log")
ap.add_argument("--config", required=True)
ap.add_argument("--half", required=True, choices=("west", "east"))
ap.add_argument("--closed", nargs="*", default=[],
                help="zones that were truly closed in this mission")
a = ap.parse_args()

events = grading.load_log(a.log)
rows, min_clear = grading.summary(events)
for r in rows:
    print("{leg}: {outcome} {detail} at={at} approach={approach} "
          "pos_err={position_error_m} head_err={heading_error_deg} "
          "plan_s={plan_s} where={where} elapsed_s={elapsed_s}".format(**r)
          + ("  <- PLANNED ON THE CAR: is plan_server up, with the same half?"
             if r["where"] == "car" else ""))
print("closest wall (car center): {} m".format(
    None if min_clear is None else round(min_clear, 2)))
found = grading.crossings(events, grading.load_zones(a.config, a.half), a.closed)
for zone, leg, x, y in found:
    print("CROSSED {} on {} at ({:.2f}, {:.2f})".format(zone, leg, x, y))
if a.closed and not found:
    print("no crossing of", ", ".join(a.closed))
sys.exit(1 if found else 0)
