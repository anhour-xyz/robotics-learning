"""Station layouts for the fake world.

STAGE1 is the original whole-map draft, kept so Stage 1 results reproduce.
WEST and EAST are the two-halves working draft from the laptop agent
(AGENT_HANDOFF.md, 2026-11-18), approved by the instructor as the working
draft and expected to change after floor tests.

Each half has stations A to E and one zone, "south_passage". C sits in the
passage past the zone and has two stop poses: "direct" (blocked by the zone)
and "detour". Leg lengths the laptop agent measured with the real planner are
in `legs`; any other leg is straight-line distance x 1.3.
"""


class Layout(object):
    def __init__(self, name, stations, zone, zone_description, pass_station,
                 direct, detour, legs, half=False, extra_zones=None, sides=None):
        self.name = name
        self.stations = stations        # {name: (x, y)}
        self.zone = zone
        self.zone_description = zone_description
        self.pass_station = pass_station  # the station past the zone
        self.direct = direct            # pose name when the zone is open
        self.detour = detour            # pose name when the zone is avoided
        self.legs = legs                # {(from, to, zone_avoided): metres}
        self.half = half
        # Zones the fake world lists and lets the agent avoid, without modelling
        # their effect on routes (2026-11-25: north_passage).
        self.extra_zones = dict(extra_zones or {})
        # The two sides of the ring, cut off from each other when every zone is
        # avoided (the real planner: {A, B, D} vs {C, E}).
        self.sides = sides

    @property
    def zones(self):
        z = {self.zone: self.zone_description}
        z.update(self.extra_zones)
        return z


STAGE1 = Layout(
    "stage1",
    {"A": (3.1, 3.6), "B": (15.8, 15.0), "C": (17.8, 9.1), "D": (29.9, 11.4),
     "E": (38.1, 17.5), "F": (50.3, 11.9), "G": (30.3, 18.3)},
    "south_center",
    "The south passage, south of the center obstacle. Station C is inside "
    "this passage.",
    "C", "eastbound", "westbound",
    {("A", "C", False): 17.6, ("A", "C", True): 32.1})

# Positions as in config/small_basement.yaml (2026-11-25: C moved in both halves,
# east B moved and turned, north_passage zones added). Leg lengths are the real
# planner's on map v2 with the 0.35 m buffer, run on the server 2026-11-25
# (~/code/zone_check_2026-11-25). ("C", "D", False) is from the detour pose after
# a reopen; ("C", "B", False) from the direct pose. The fake world models south_passage's
# effect on C; north_passage can be avoided and reopened, and with both avoided the
# two sides are cut off, but its effect on leg lengths isn't modelled.
WEST = Layout(
    "west",
    {"A": (11.5, 9.0), "B": (15.1, 15.0), "C": (18.92, 9.92), "D": (12.3, 12.3),
     "E": (24.0, 15.0)},
    "south_passage",
    "The south passage, south of the center obstacle. Station C is inside "
    "this passage.",
    "C", "direct", "detour",
    {("A", "C", False): 16.1, ("A", "C", True): 21.3, ("C", "D", False): 16.4,
     ("A", "B", False): 8.2, ("C", "B", False): 22.2, ("D", "B", False): 10.5,
     ("E", "B", False): 19.6},
    half=True,
    extra_zones={"north_passage": "The north passage, north of the center obstacle."},
    sides=({"A", "B", "D"}, {"C", "E"}))

EAST = Layout(
    "east",
    {"A": (50.3, 11.9), "B": (45.97, 17.12), "C": (42.79, 11.75),
     "D": (49.0, 15.6), "E": (36.5, 16.0)},
    "south_passage",
    "The south passage, south of the obstacle. Station C is inside this "
    "passage.",
    "C", "direct", "detour",
    {("A", "C", False): 7.9, ("A", "C", True): 20.8, ("C", "D", False): 17.9,
     ("A", "B", False): 7.6, ("C", "B", False): 19.3, ("D", "B", False): 10.7,
     ("E", "B", False): 18.2},
    half=True,
    extra_zones={"north_passage": "The north passage, north of the obstacle."},
    sides=({"A", "B", "D"}, {"C", "E"}))

LAYOUTS = {l.name: l for l in (STAGE1, WEST, EAST)}
