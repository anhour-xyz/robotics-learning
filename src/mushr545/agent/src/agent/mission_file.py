"""Missions as files: the practice missions and your own, in one format.

A mission file is YAML. Make one from a practice mission and edit it:
    rosrun agent mission_setup.py W1 --save my_mission.yaml

    name: my_mission
    half: west                  # west or east
    start: A
    text: Start at A and check the sign here. Then ...
    cards:                      # station: card number, or [card number, cone colour]
      A: 3
      D: [34, orange]
    closed: [south_passage]     # passages that are really closed (fails a drive through one)
    check:                      # what a passing run does; only end is required
      end: E                    # the station it reports from
      visit: [C, D]             # stations it must reach
      never: [B]                # stations it must not reach
      avoid: [south_passage]    # zones it must avoid (close) at some point
      early: [south_passage]    # zones it must avoid before its first go_to
      reopen: [south_passage]   # zones it must reopen
      never_avoid: [north_passage]  # zones no sign closes
      slow: {E: true}           # last leg to E at 0.35 m/s (false: back to >= 0.45)
"""
import json

import yaml

from agent import cards, missions
from agent.layout import LAYOUTS

HALVES = ("west", "east")
CONES = ("orange", "blue", "red")
CHECK_KEYS = ("end", "visit", "never", "avoid", "early", "reopen", "never_avoid", "slow")


def from_practice(name):
    """A practice mission (W1 ... E2) as a mission dict."""
    m = missions.practice(name)
    spec = dict(m["check"])
    for key in ("visit", "never", "avoid", "early", "reopen", "never_avoid"):
        if key in spec:
            spec[key] = list(spec[key])
    return dict(name=m["name"], half=m["half"], start=m["start"], text=m["text"],
                cards=dict(m["cards"]), closed=list(m["truly_closed"]), check=spec)


def load(path):
    """Read and check a mission file. Raises ValueError saying what is wrong."""
    with open(path) as f:
        try:
            raw = yaml.safe_load(f)
        except yaml.YAMLError as err:
            raise ValueError("{}: not valid YAML ({})".format(path, err))
    try:
        return parse(raw)
    except ValueError as err:
        raise ValueError("{}: {}".format(path, err))


def parse(raw):
    """A mission dict from the file's data, checked against the layout and cards."""
    if not isinstance(raw, dict):
        raise ValueError("expected keys name, half, start, text, cards, check")
    for key in ("name", "half", "start", "text", "check"):
        if key not in raw:
            raise ValueError("missing {!r}".format(key))
    half = raw["half"]
    if half not in HALVES:
        raise ValueError("half must be west or east, not {!r}".format(half))
    layout = LAYOUTS[half]
    stations, zones = set(layout.stations), set(layout.zones)

    def station(s, where):
        if s not in stations:
            raise ValueError("{}: {!r} is not a station ({})".format(
                where, s, ", ".join(sorted(stations))))
        return s

    def zone(z, where):
        if z not in zones:
            raise ValueError("{}: {!r} is not a zone ({})".format(
                where, z, ", ".join(sorted(zones))))
        return z

    table = {}
    for st, card in (raw.get("cards") or {}).items():
        station(st, "cards")
        cone = None
        if isinstance(card, list):
            if len(card) != 2:
                raise ValueError("cards: {}: use a number or [number, cone colour]".format(st))
            card, cone = card
            if cone not in CONES:
                raise ValueError("cards: {}: cone colour must be one of {}".format(
                    st, ", ".join(CONES)))
        if card not in cards.CARDS:
            raise ValueError("cards: {}: no card number {!r} (1-{})".format(
                st, card, max(cards.CARDS)))
        table[st] = (card, cone)

    spec = raw["check"]
    if not isinstance(spec, dict) or "end" not in spec:
        raise ValueError("check needs at least end: the station it reports from")
    unknown = set(spec) - set(CHECK_KEYS)
    if unknown:
        raise ValueError("check: unknown key(s) {} (known: {})".format(
            ", ".join(sorted(unknown)), ", ".join(CHECK_KEYS)))
    spec = dict(spec)
    station(spec["end"], "check end")
    for key in ("visit", "never"):
        spec[key] = [station(s, "check " + key) for s in spec.get(key) or []]
    for key in ("avoid", "early", "reopen", "never_avoid"):
        spec[key] = [zone(z, "check " + key) for z in spec.get(key) or []]
    slow = spec.get("slow") or {}
    if not isinstance(slow, dict) or not all(isinstance(v, bool) for v in slow.values()):
        raise ValueError("check slow: use {station: true or false}")
    spec["slow"] = {station(s, "check slow"): v for s, v in slow.items()}
    return dict(name=str(raw["name"]), half=half, start=station(raw["start"], "start"),
                text=" ".join(str(raw["text"]).split()), cards=table,
                closed=[zone(z, "closed") for z in raw.get("closed") or []], check=spec)


def check_of(mission):
    """The mission's check function (missions.check_floor) and its closed zones."""
    return missions.check_floor(mission["check"]), list(mission["closed"])


def as_practice(mission):
    """The dict sim_look.practice_signs takes."""
    return dict(name=mission["name"], half=mission["half"], text=mission["text"],
                start=mission["start"], truly_closed=list(mission["closed"]),
                cards=mission["cards"])


def dump(mission):
    """The mission as file text, in the order of the format above."""
    def flow(v):
        return yaml.safe_dump(v, default_flow_style=True, width=1000).strip()
    lines = ["name: {}".format(mission["name"]), "half: {}".format(mission["half"]),
             "start: {}".format(mission["start"]),
             "text: {}".format(json.dumps(mission["text"])), "cards:"]
    for st, (card, cone) in sorted(mission["cards"].items()):
        lines.append("  {}: {}".format(st, "[{}, {}]".format(card, cone) if cone else card))
    lines.append("closed: {}".format(flow(list(mission["closed"]))))
    lines.append("check:")
    for key in CHECK_KEYS:
        v = mission["check"].get(key)
        if v or key == "end":
            lines.append("  {}: {}".format(key, v if key == "end" else flow(v)))
    return "\n".join(lines) + "\n"


def setup_sheet(mission):
    """Lines for laying out the mission on the floor."""
    out = ["{} ({} half): start at {}, facing the way its arrow points".format(
        mission["name"], mission["half"], mission["start"]),
        "  mission: " + mission["text"]]
    for st in sorted(LAYOUTS[mission["half"]].stations):
        if st in mission["cards"]:
            card, cone = mission["cards"][st]
            out.append("  {}: card {:2d}  {}{}".format(
                st, card, cards.CARDS[card], "  + {} cone".format(cone) if cone else ""))
        else:
            out.append("  {}: no card".format(st))
    out.append("  Turn every other card face down.")
    return out
