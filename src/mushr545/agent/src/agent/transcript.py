"""Print a run's steps, one line per step: shared by run_eval.py --show and
check_run.py --details, so both show a transcript the same way.

A step is what run_mission() records: {"remaining", "note", "tool", "args",
"result"}, or {"raw", "error"} for a reply that parse_reply rejected.
"""
import json


def short(obj, width=150):
    """obj as text (JSON unless it is a string), cut to width."""
    text = obj if isinstance(obj, str) else json.dumps(obj)
    return text if len(text) <= width else text[:width - 3] + "..."


def print_steps(steps, notes=False, out=print):
    """One line per step: the tool, its arguments and the result. With notes,
    also the model's remaining and note, which usually say why it chose."""
    for i, st in enumerate(steps, 1):
        if "raw" in st:  # a reply parse_reply rejected
            out("{:3d}. bad reply: {}".format(i, short(st.get("error", ""), 120)))
            out("       raw: {}".format(short(st.get("raw", ""), 140)))
            continue
        res = st.get("result")
        what = res.get("result", "") if isinstance(res, dict) else (res or "")
        rest = {k: v for k, v in res.items() if k != "result"} \
            if isinstance(res, dict) else {}
        shown = " ".join(x for x in (what, short(rest, 110) if rest else "") if x)
        out("{:3d}. {} {} -> {}".format(i, st.get("tool"), short(st.get("args", {}), 60),
                                        shown))
        if notes:
            out("       remaining: {}".format(short(st.get("remaining", ""))))
            out("       note: {}".format(short(st.get("note", ""), 300)))
