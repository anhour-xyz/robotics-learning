# Photos

Camera photos of the sign cards, used by `look()` in the fake car and in the sim,
and by `floor_reads.py` to score your read prompt (Q3.1).

| Folder | What it holds |
|---|---|
| `lab/` | The first photos, 1280x720, of cards 1-6 taken in the lab at 1.0, 1.5 and 2.0 m, plus a few at an angle (`turnL/R`) or near the frame edge (`edgeL/R`). `card2_blue_*` and `card2_orange_*` have a paper cone of that colour next to the card. `nocard_1/2` show no card. The missions in `missions.py` use these. |
| `lab/card7_*` | **Composites, not real photos.** A card that wasn't printed yet ("SOUTH PASSAGE OPEN GO TO D", card 21 in today's numbering) pasted onto the card 3 photos. |
| `floor/west/`, `floor/east/` | Photos from the car's camera at the floor stations, taken during staff test runs on 2026-11-28 in the ECE atrium. One photo per `look()`. The name gives half, station, approach (for C) and card number. |

Each folder with photos has a `manifest.jsonl`, with one JSON object per photo:

```json
{"image": "west/west_A_card16_...jpg", "card": 16, "sign_text": "SOUTH PASSAGE FLOODED",
 "object_color": null, "half": "west", "station": "A", ...}
```

- `sign_text` is the true text of the card in view: what a perfect read returns.
  It is `null` when no card is in view, even if other text is (a bulletin board, a
  door sign). Every card's text is in `src/agent/cards.py`.
- `object_color` is the colour of the cone next to the card, or `null` for no cone.
  When the key is missing, nobody recorded it, and it isn't scored.

`rosrun agent floor_reads.py --repeats 3` reads every floor photo three times with
your `READ_PROMPT` and scores the reads against the manifest. Add `lab` to include
the lab photos, or give your own folder with a `manifest.jsonl` in the same format.
