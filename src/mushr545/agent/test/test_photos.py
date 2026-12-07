"""The shipped photo sets and card table agree; reads are scored as the handout says."""
import os
import unittest

from agent import cards
from agent import missions


class PhotoSets(unittest.TestCase):
    def test_every_manifest_entry_is_a_photo_with_its_cards_text(self):
        for name, folder in cards.PHOTO_SETS.items():
            entries = cards.load_photo_set(folder)
            self.assertTrue(entries, name)
            for e in entries:
                with self.subTest(set=name, image=e["image"]):
                    self.assertTrue(os.path.isfile(e["path"]))
                    if e["card"] is None:
                        self.assertIsNone(e["sign_text"])
                    else:
                        self.assertEqual(e["sign_text"], cards.CARDS[e["card"]])

    def test_every_photo_is_in_its_manifest(self):
        for name, folder in cards.PHOTO_SETS.items():
            listed = {e["path"] for e in cards.load_photo_set(folder)}
            for path, _, files in os.walk(folder):
                for f in files:
                    if f.endswith((".png", ".jpg")):
                        self.assertIn(os.path.join(path, f), listed, name)

    def test_missions_use_the_lab_set(self):
        self.assertTrue(os.path.isfile(missions.EMPTY))
        for m in missions.missions():
            for photo in m[2].get("signs", {}).values():
                if isinstance(photo, str):
                    self.assertTrue(os.path.isfile(photo), photo)


class Scoring(unittest.TestCase):
    def test_text_is_compared_loosely(self):
        e = {"sign_text": "GO TO STATION D", "object_color": None}
        self.assertEqual(cards.score({"sign_text": "Go to station D.",
                                      "object_color": None}, e), (True, True))
        self.assertEqual(cards.score({"sign_text": "GO TO STATION B"}, e)[0], False)

    def test_no_card_must_read_null(self):
        e = {"sign_text": None, "object_color": None}  # e.g. only a bulletin board
        self.assertTrue(cards.score({"sign_text": None}, e)[0])
        self.assertTrue(cards.score({"sign_text": ""}, e)[0])
        self.assertFalse(cards.score({"sign_text": "NOTICES"}, e)[0])

    def test_colour_scored_only_when_recorded(self):
        self.assertIsNone(cards.score({"object_color": "red"}, {"sign_text": None})[1])
        self.assertTrue(cards.score({"object_color": "Orange"},
                                    {"sign_text": None, "object_color": "orange"})[1])
        self.assertFalse(cards.score({"object_color": "red"},
                                     {"sign_text": None, "object_color": None})[1])


if __name__ == "__main__":
    unittest.main()
