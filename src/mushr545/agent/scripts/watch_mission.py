#!/usr/bin/env python3
"""Run one mission on the fake car and print every message as it happens.

Use it to look at a single problem: the system prompt (once), each message
your loop adds to the history (the mission, every result and error), each raw
reply from the model, and finally the mission's check.

  rosrun agent watch_mission.py --list                    # the missions in main
  rosrun agent watch_mission.py closure                   # one closure run
  rosrun agent watch_mission.py closure --variant 1.5m --seed 2
  rosrun agent watch_mission.py closure --save closure.txt  # also keep it in results/

It runs your own loop.py, so it shows exactly what your loop sends. The model is
random (temperature 0.3), so a replay with the same --seed is usually close to
the original run, not always identical.
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "src"))

import argparse
import json
import os
import sys
import textwrap

from agent import loop
from agent import missions
from agent.layout import LAYOUTS
from agent.world import FakeWorld

PKG = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))

ap = argparse.ArgumentParser(
    description=__doc__.split("\n\n")[0],
    epilog="Use run_eval.py to find which missions fail, then this to see one.")
ap.add_argument("mission", nargs="?", help="mission name, e.g. closure (see --list)")
ap.add_argument("--list", action="store_true", help="list the missions in the set and exit")
ap.add_argument("--set", choices=("main", "holdout", "floor"), default="main")
ap.add_argument("--layout", choices=("stage1", "west", "east"), default="stage1",
                help="floor half (the floor set needs west or east)")
ap.add_argument("--variant", default=None, help="photo variant, e.g. 1.5m (default: the first)")
ap.add_argument("--seed", type=int, default=0, help="model seed; run_eval.py uses 0, 1, 2, ...")
ap.add_argument("--style", choices=("split", "direct"), default="split")
ap.add_argument("--temperature", type=float, default=0.3)
ap.add_argument("--max-steps", type=int, default=loop.MAX_STEPS)
ap.add_argument("--no-system", action="store_true", help="don't print the system prompt")
ap.add_argument("--save", metavar="FILE", default=None,
                help="also write everything printed to FILE (a bare name goes in results/)")
a = ap.parse_args()


def mission_set():
    if a.set == "floor":
        if a.layout == "stage1":
            ap.error("--set floor needs --layout west or east")
        return list(missions.floor(a.layout))
    source = {"main": missions.missions, "holdout": missions.holdout}[a.set]()
    if a.layout != "stage1":
        source = missions.for_layout(source, LAYOUTS[a.layout])
    return list(source)


ALL = mission_set()

def describe(kw, variant):
    """The signs (a card photo, or the text a canned read returns) and any
    scripted conditions, so missions with the same text can be told apart."""
    parts = []
    for where, sign in kw.get("signs", {}).items():
        where = where if isinstance(where, str) else "{} ({})".format(*where)
        if isinstance(sign, dict):
            what = repr(sign.get("sign_text"))
            if sign.get("object_color"):
                what += " + " + sign["object_color"] + " cone"
        else:
            what = os.path.splitext(os.path.basename(str(sign)))[0]
            what = what.replace("_" + str(variant), "") + " photo"
        parts.append("{}: {}".format(where, what))
    for station, outcomes in kw.get("failures", {}).items():
        parts.append("go_to {} fails: {}".format(station, ", ".join(outcomes)))
    if kw.get("truly_closed"):
        parts.append("really closed: " + ", ".join(kw["truly_closed"]))
    return "; ".join(parts) or "no signs"


if a.list or not a.mission:
    by = {}
    for name, text, kw, _, variant in ALL:
        by.setdefault(name, [text, kw, []])[2].append(variant)
    print("missions in {} ({} layout):\n".format(a.set, a.layout))
    for name, (text, kw, variants) in by.items():
        print("{}  [{}]  start {}".format(name, ", ".join(map(str, variants)), kw.get("start")))
        print(textwrap.indent(textwrap.fill(text, 76), "    "))
        print(textwrap.indent(textwrap.fill(describe(kw, variants[0]), 76), "    "))
    if not a.list:
        print("\nPick one: rosrun agent watch_mission.py <name> [--variant V] [--seed N]")
    sys.exit(0)

matches = [m for m in ALL if m[0] == a.mission]
if not matches:
    sys.exit("no mission {!r} in {}. Missions: {}".format(
        a.mission, a.set, ", ".join(sorted(set(m[0] for m in ALL)))))
if a.variant is not None:
    chosen = [m for m in matches if str(m[4]) == a.variant]
    if not chosen:
        sys.exit("{} has no variant {!r}. Variants: {}".format(
            a.mission, a.variant, ", ".join(str(m[4]) for m in matches)))
    matches = chosen
name, text, kw, check, variant = matches[0]

save = None
if a.save:
    path = a.save if os.path.dirname(a.save) else os.path.join(PKG, "results", a.save)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    save = open(path, "w")


def out(line=""):
    print(line, flush=True)
    if save:
        save.write(line + "\n")


def header(title):
    out("")
    out("── {} ".format(title) + "─" * max(0, 60 - len(title)))


def content_text(content):
    """A message's text; an attached photo is shown as [image]."""
    if isinstance(content, str):
        return content
    parts = []
    for c in content:
        parts.append("[image]" if c.get("type") == "image_url" else c.get("text", ""))
    return "\n".join(parts)


class Watch(object):
    """Wraps the model: before each call, print what's new in the messages;
    after it, print the reply. Your loop never knows it's being watched."""

    def __init__(self, model):
        self.model = model
        self.shown = 0          # messages of the history already printed
        self.last_reply = None
        self.step = 0

    def is_read(self, messages):
        # The split-style sign read: a fresh one-message request with a photo.
        return (len(messages) == 1 and not isinstance(messages[0]["content"], str))

    def __call__(self, messages):
        if self.is_read(messages):
            text, tokens, finish = self.model(messages)
            out("   (sign read: {})".format(text.split("</think>")[-1].strip()))
            return text, tokens, finish
        new = messages[self.shown:]
        if self.shown and (not new or new[0]["role"] != "assistant"
                           or new[0]["content"] != self.last_reply):
            out("\n   (note: the model's last reply is not in the history: "
                "add it as an assistant message, Q1.3 part 1)")
        for m in new:
            if m["role"] == "assistant" and m["content"] == self.last_reply:
                continue  # already printed as the reply
            if m["role"] == "system":
                if a.no_system:
                    continue
                header("SYSTEM")
            else:
                header(m["role"].upper())
            out(content_text(m["content"]))
        self.step += 1
        try:
            text, tokens, finish = self.model(messages)
        except Exception as err:
            header("MODEL ERROR")
            out(str(err))
            raise
        header("ASSISTANT (step {}, {} prompt tokens{})".format(
            self.step, tokens, ", cut off" if finish == "length" else ""))
        out(text)
        self.shown = len(messages)
        self.last_reply = text
        return text, tokens, finish


out("mission {}  variant {}  seed {}  set {}  style {}".format(
    name, variant, a.seed, a.set, a.style))
out("start {}: {}".format(kw.get("start"), text))
world = FakeWorld(default_photo=missions.EMPTY, **kw)
model = Watch(loop.HttpModel(a.temperature, a.seed, loop.URL, loop.MODEL,
                             loop.MAX_TOKENS, False))
try:
    run = loop.run_mission(text, world, model, max_steps=a.max_steps, style=a.style)
except KeyboardInterrupt:
    out("\n(stopped)")
    sys.exit(1)

why = check(world, run)
header("RESULT")
out("{}{}".format("PASS" if why is None else "FAIL: ", "" if why is None else why))
out("stop: {}   steps: {}   bad replies: {}   report: {}".format(
    run["stop"], len(run["steps"]), run["bad_replies"], world.report))
if save:
    save.close()
    print("\nsaved to", path)
