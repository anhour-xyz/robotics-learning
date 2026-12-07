"""Simulated look(): a recorded sign photo chosen by where the car is.

The sim has no camera, so CarWorld calls this instead of the car's Capture
service. Keys match FakeWorld's: a station name, or (station, approach) for a
sign that only faces one approach. A car stopped between stations sees no sign.
"""


class SimPhotos(object):
    def __init__(self, signs, default_photo):
        """signs: {station or (station, approach): image path or canned read}"""
        self.signs = dict(signs)
        self.default_photo = default_photo

    def __call__(self, at, approach, at_station):
        if not at_station:
            return self.default_photo
        return self.signs.get((at, approach),
                              self.signs.get(at, self.default_photo))


def practice_signs(mission, rng=None):
    """SimPhotos signs for a practice mission (missions.practice): a floor photo
    of each station's card, chosen by cards.pick_photo. A card with no photo
    gets a canned read of its text, so the mission still runs.

    Returns (signs, missing): missing lists the stations that got a canned read.
    """
    import random
    from agent import cards
    rng = rng or random.Random()
    entries = cards.load_photo_set(cards.PHOTO_SETS["floor"])
    signs, missing = {}, []
    for station, (card, cone) in sorted(mission["cards"].items()):
        canned = {"sign_text": cards.CARDS[card], "object_color": cone}
        approaches = ("direct", "detour") if station == "C" else (None,)
        for approach in approaches:
            path = cards.pick_photo(card, cone, mission["half"], station, approach,
                                    rng, entries)
            if path is None:
                missing.append(station)
            key = (station, approach) if approach else station
            signs[key] = path or canned
    return signs, sorted(set(missing))
