#!/usr/bin/env python3
"""Read photo sets many times with your READ_PROMPT and score every read.

Usage:
  rosrun agent floor_reads.py --repeats 3                 # the floor set
  rosrun agent floor_reads.py floor lab --repeats 3       # both shipped sets
  rosrun agent floor_reads.py ~/my_photos --prompt try.txt --out reads.json

A set is "floor" or "lab" (photos/floor, photos/lab in this package) or any
folder with a manifest.jsonl (see photos/README.md). Each photo's true sign
text and cone colour come from the manifest: a photo with no card, or only
background text, must read null. The settings match look() on the car: the
loop's temperature (0.3) and a different seed for each repeat.
"""
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(
    _os.path.abspath(__file__))), "src"))

import argparse
import collections
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from agent import cards
from agent import loop
from agent.progress import Progress

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def folder_of(name):
    return cards.PHOTO_SETS.get(name, os.path.expanduser(name))


def report(entries, reads):
    """Print one line per photo, then the totals. reads: {path: [read, ...]}.
    Returns (wrong texts, text reads, wrong colours, colour reads)."""
    bad_text = n_text = bad_color = n_color = 0
    names = row_labels(entries)
    print("{:28s} {:34s} {:>7s} {:>7s}  reads".format("photo", "true text", "text",
                                                      "colour"))
    for e, name in zip(entries, names):
        rs = reads[e["path"]]
        scores = [cards.score(r, e) for r in rs]
        t_ok = sum(t for t, _ in scores)
        c = [ok for _, ok in scores if ok is not None]
        bad_text += len(rs) - t_ok
        n_text += len(rs)
        bad_color += len(c) - sum(c)
        n_color += len(c)
        seen = collections.Counter(
            (cards.norm(r.get("sign_text")), cards.norm(r.get("object_color"))) for r in rs)
        want = e.get("sign_text") or "(none: must read null)"
        if e.get("object_color"):
            want += " + " + e["object_color"]
        print("{:28s} {:34s} {:>7s} {:>7s}  {}".format(
            name, want[:34], "{}/{}".format(t_ok, len(rs)),
            "{}/{}".format(sum(c), len(c)) if c else "-",
            "; ".join("{}{} x{}".format(t, " + " + col if col else "", k)
                      for (t, col), k in seen.most_common())))
    print("wrong text: {}/{}   wrong colour: {}/{}".format(
        bad_text, n_text, bad_color, n_color))
    return bad_text, n_text, bad_color, n_color


def find_reads(name):
    """A saved reads file: the path as given, else a bare name in results/ or
    writeup/results/."""
    if os.path.isfile(name) or os.path.dirname(name):
        return name
    for folder in ("results", os.path.join("writeup", "results")):
        path = os.path.join(PKG, folder, name)
        if os.path.isfile(path):
            return path
    return os.path.join(PKG, "results", name)


def label(e):
    """A short name for a photo: half, station (and approach at C), card. A
    photo with no station (the lab set) keeps its file name."""
    if not e.get("station"):
        return os.path.splitext(os.path.basename(e["image"]))[0]
    where = e.get("station", "?") + ("/" + e["approach"] if e.get("approach") else "")
    card = "card {}".format(e["card"]) if e.get("card") else "no card"
    return "{} {} {}".format(e.get("half", ""), where, card).strip()


def row_labels(entries):
    """label() for each photo, with #1, #2, ... where several share one."""
    names = [label(e) for e in entries]
    count, seen = collections.Counter(names), collections.Counter()
    out = []
    for n in names:
        seen[n] += 1
        out.append("{} #{}".format(n, seen[n]) if count[n] > 1 else n)
    return out


def shown(text, color):
    return "{}{}".format(text or "null", " + " + color if color else "")


def compare(files):
    """Markdown for the writeup: accuracy per saved reads file, then each
    file's misreads."""
    results = []
    for path in files:
        if not os.path.isfile(path):
            sys.exit("no reads file " + path)
        saved = json.load(open(path))
        entries = {}
        for name in saved.get("sets", ["floor"]):
            for e in cards.load_photo_set(folder_of(name)):
                entries[os.path.relpath(e["path"], PKG)] = e
        t_ok = t_n = c_ok = c_n = 0
        wrong = collections.OrderedDict()
        for rel, rs in saved["reads"].items():
            e = entries.get(rel)
            if e is None:
                continue  # a photo that's no longer in the set
            for r in rs:
                t, c = cards.score(r, e)
                t_ok += t
                t_n += 1
                if c is not None:
                    c_ok += c
                    c_n += 1
                if not t or c is False:
                    # Group by what the photo shows, not by file: the set has
                    # several photos of the same card at the same station.
                    key = (label(e), shown(e.get("sign_text"), e.get("object_color")),
                           shown(r.get("sign_text"), r.get("object_color")))
                    wrong[key] = wrong.get(key, 0) + 1
        results.append((os.path.splitext(os.path.basename(path))[0], entries,
                        (t_ok, t_n, c_ok, c_n), wrong))

    def pct(ok, n):
        return "{}/{} ({:.0f}%)".format(ok, n, 100.0 * ok / n) if n else "-"
    print("| | " + " | ".join(name for name, _, _, _ in results) + " |")
    print("|---|" + "---|" * len(results))
    print("| text right | " + " | ".join(pct(t[0], t[1]) for _, _, t, _ in results) + " |")
    print("| colour right | " + " | ".join(pct(t[2], t[3]) for _, _, t, _ in results) + " |")
    top = 15
    for name, _, _, wrong in results:
        print("\n**Misreads in {}** ({} different, {} reads)\n".format(
            name, len(wrong), sum(wrong.values())))
        if not wrong:
            print("none")
            continue
        print("| photo | true | read | times |")
        print("|---|---|---|---|")
        ranked = sorted(wrong.items(), key=lambda kv: -kv[1])
        for (photo, true, read), k in ranked[:top]:
            print("| {} | {} | {} | {} |".format(photo, true, read, k))
        if len(ranked) > top:
            print("\n({} more not shown)".format(len(ranked) - top))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("sets", nargs="*", default=["floor"],
                    help='"floor", "lab", or folders with a manifest.jsonl (default: floor)')
    ap.add_argument("--compare", metavar="FILE", nargs="+", default=None,
                    help="don't read anything: print Markdown accuracy and misreads "
                         "for saved --out files (for the writeup)")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--prompt", default=None, help="file with a READ_PROMPT to try")
    ap.add_argument("--out", default=None,
                    help="save every read as JSON; a bare file name goes in results/")
    a = ap.parse_args()
    if a.compare:
        compare([find_reads(f) for f in a.compare])
        return
    if a.prompt:
        loop.READ_PROMPT = open(a.prompt).read().strip()

    entries = []
    for name in a.sets:
        folder = folder_of(name)
        if not os.path.isfile(os.path.join(folder, "manifest.jsonl")):
            ap.error("{} has no manifest.jsonl (see photos/README.md)".format(folder))
        entries += cards.load_photo_set(folder)
    jobs = [(e["path"], s) for e in entries for s in range(a.repeats)]

    def one(job):
        path, seed = job
        return path, loop.read_photo(path, loop.HttpModel(a.temperature, seed))

    reads = collections.defaultdict(list)
    bar = Progress(len(jobs), a.workers, unit="reads")
    bar.update(0)
    with ThreadPoolExecutor(a.workers) as ex:
        futures = [ex.submit(one, job) for job in jobs]
        for n, fut in enumerate(as_completed(futures), 1):
            path, r = fut.result()
            reads[path].append(r)
            bar.update(n)
    bar.finish()
    report(entries, reads)
    if a.out:
        out = a.out if os.path.dirname(a.out) else os.path.join(PKG, "results", a.out)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w") as f:
            json.dump({"prompt": loop.READ_PROMPT, "temperature": a.temperature,
                       "sets": a.sets,
                       "reads": {os.path.relpath(p, PKG): rs for p, rs in reads.items()}},
                      f, indent=1)
        print("reads saved to", out)


if __name__ == "__main__":
    main()
