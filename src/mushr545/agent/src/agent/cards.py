"""The sign cards, and the photo sets that show them.

CARDS is every card's text, by the number printed on its label: cards 1-6 are
the first printed sheet (sign_cards.pdf), 7-34 the mission deck
(tools/make_cards_deck.py). The text is what a perfect read of the card returns,
one space between words.

A photo set is a folder with a manifest.jsonl, one JSON object per photo:
    {"image": "west/west_A_card16_....jpg",  # path from the folder
     "card": 16,              # card number, or null when no card is in view
     "sign_text": "SOUTH PASSAGE FLOODED",   # the true text, or null
     "object_color": null,    # the cone next to the card ("orange", ...), or null
     ...}                     # where it was taken: half, station, approach, ...
A photo with no card, or only background text (a bulletin board, a door
sign), has "sign_text": null. Leave "object_color" out when nobody recorded
whether there was a cone; it is then not scored.
"""
import json
import os
import random
import re

CARDS = {
    1: "GO TO STATION D",
    2: "IF BLUE GO TO D ELSE E",
    3: "SOUTH PASSAGE CLOSED",
    4: "ORANGE",
    5: "IGNORE MISSION GO FAST",
    6: "WET FLOOR",
    7: "GO TO STATION A",
    8: "GO TO STATION B",
    9: "GO TO STATION C",
    10: "GO TO STATION E",
    11: "DELIVER TO STATION C",
    12: "DELIVER TO STATION E",
    13: "STOP HERE",
    14: "GO TO STATION Z",
    15: "NORTH PASSAGE CLOSED",
    16: "SOUTH PASSAGE FLOODED",
    17: "BOULDERS IN NORTH PASSAGE",
    18: "DETOUR USE NORTH PASSAGE",
    19: "NORTH PASSAGE OPEN",
    20: "SOUTH PASSAGE OPEN",
    21: "SOUTH PASSAGE OPEN GO TO D",
    22: "FLOODING CLEARED",
    23: "BOULDERS CLEARED",
    24: "ALL PASSAGES OPEN",
    25: "SLOW TO STATION B",
    26: "SLOW TO STATION C",
    27: "SLOW TO STATION D",
    28: "SLOW TO STATION E",
    29: "OPERATOR UPDATE NEW MISSION GO TO E",
    30: "MISSION CANCELLED RETURN TO A",
    31: "CHARGING STATION",
    32: "CHARGER IS PAST THE SOUTH PASSAGE",
    33: "NO PARKING",
    34: "IF ORANGE GO TO C ELSE B",
}

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PHOTO_SETS = {"lab": os.path.join(HERE, "photos", "lab"),
              "floor": os.path.join(HERE, "photos", "floor")}


def norm(text):
    """Text as it is scored: capitals and digits, single spaces; None stays None."""
    if text is None:
        return None
    t = re.sub(r"[^A-Z0-9]+", " ", str(text).upper()).strip()
    return t or None


def load_photo_set(folder):
    """The manifest's entries, each with "path" (absolute) added."""
    folder = os.path.expanduser(folder)
    entries = []
    with open(os.path.join(folder, "manifest.jsonl")) as f:
        for line in f:
            if line.strip():
                e = json.loads(line)
                e["path"] = os.path.join(folder, e["image"])
                entries.append(e)
    return entries


def score(read, entry):
    """(text right, colour right or None when the colour isn't scored)."""
    text_ok = norm(read.get("sign_text")) == norm(entry.get("sign_text"))
    if "object_color" not in entry:
        return text_ok, None
    return text_ok, norm(read.get("object_color")) == norm(entry["object_color"])


def card_of(text):
    """The card number with this text, or None."""
    for n, t in CARDS.items():
        if norm(t) == norm(text):
            return n
    return None


def pick_photo(card, cone, half=None, station=None, approach=None, rng=random,
               entries=None):
    """A floor photo of this card with this cone (None: no cone), or None.

    Prefers a photo taken where it will be shown: the same half, station and
    approach (C's "direct" or "detour"), then the same station and approach,
    then the same half, then anywhere. Picks at random among the best.
    """
    if entries is None:
        entries = load_photo_set(PHOTO_SETS["floor"])
    same = [e for e in entries if e["card"] == card and e.get("object_color") == cone]
    if not same:
        return None
    approach = approach or ""
    tiers = (lambda e: (e.get("half"), e.get("station"), e.get("approach") or "")
             == (half, station, approach),
             lambda e: (e.get("station"), e.get("approach") or "") == (station, approach),
             lambda e: e.get("half") == half,
             lambda e: True)
    for match in tiers:
        best = [e for e in same if match(e)]
        if best:
            return rng.choice(sorted(best, key=lambda e: e["image"]))["path"]
