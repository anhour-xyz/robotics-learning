"""Planning on the team laptop, with the car's own helper as the fallback.

The car's Orin plans about 4x slower than the course laptops (the detour pose at C:
77-90 s on the car, about 23 s on a laptop). So agent_service asks plan_server, which
runs the same PlannerHelper on the same layout on the laptop, over a ROS service.

Only planning moves. The watchdog, safety stop, pause and path following stay on the
car, so a laptop that sleeps or drops off Wi-Fi mid-leg still stops the car. Planning
only happens while the car is standing still.

Fallback rules:
- The laptop's service isn't advertised, or its layout fingerprint differs: plan on
  the car (slow, but works).
- The laptop accepted the call but didn't answer within budget + margin: report a
  timeout (retryable). Planning again on the car would double the wait.
"""
import hashlib
import json
import threading
import time

import numpy as np


def layout_fingerprint(layout):
    """Same map, inflation, kept region, zones and roadmap settings give the same
    roadmap on both machines (the sampler is deterministic)."""
    h = hashlib.sha1()
    h.update(layout.half.encode())
    h.update(np.ascontiguousarray(layout.base_region).tobytes())
    for z in sorted(layout.zone_masks):
        h.update(z.encode())
        h.update(np.ascontiguousarray(layout.zone_masks[z]).tobytes())
    h.update(repr((layout.num_vertices, layout.connection_radius, layout.resolution,
                   list(layout.origin))).encode())
    return h.hexdigest()[:16]


def encode_reply(reply):
    out = dict(reply)
    out["results"] = {k: dict(v, path=np.asarray(v["path"]).tolist()) if "path" in v else dict(v)
                      for k, v in reply["results"].items()}
    return json.dumps(out)


def decode_reply(text):
    reply = json.loads(text)
    for v in reply.get("results", {}).values():
        if "path" in v:
            v["path"] = np.asarray(v["path"], float)
    return reply


class RemotePlanner(object):
    """Same plan() as PlannerHelper. Tries the laptop first. Records where the last
    plan ran in `last_where` ("laptop" or "car") and why it fell back in `last_note`."""

    def __init__(self, local, service_name, fingerprint, local_budget_s=135.0, margin_s=15.0):
        import rospy
        from agent import srv
        self.rospy, self.srv = rospy, srv
        self.local, self.name, self.fp, self.margin = local, service_name, fingerprint, margin_s
        self.local_budget = local_budget_s  # the car is ~4x slower than a laptop
        self.proxy = None
        self.last_where, self.last_note = "car", ""

    def _available(self):
        try:
            self.rospy.wait_for_service(self.name, timeout=1.0)
        except self.rospy.ROSException:
            return False
        if self.proxy is None:
            self.proxy = self.rospy.ServiceProxy(self.name, self.srv.Plan)
        return True

    def plan(self, start, goals, zones, budget, grace_min=3.0, lead=1.0, over=0.0):
        if not self._available():
            return self._local("laptop planner not reachable", start, goals, zones, budget,
                               grace_min, lead, over)
        req = json.dumps({"fingerprint": self.fp, "start": [float(v) for v in start],
                          "goals": [(g[0], [float(v) for v in g[1]], None if len(g) < 3 else g[2])
                                    for g in goals],
                          "zones": list(zones), "budget": budget, "grace_min": grace_min,
                          "lead": lead, "over": over})
        box = {}

        def call():
            try:
                box["reply"] = self.proxy(req).response
            except Exception as err:  # connection refused, laptop gone, server error
                box["error"] = repr(err)

        t0 = time.time()
        th = threading.Thread(target=call, daemon=True)
        th.start()
        th.join(budget + self.margin)
        if th.is_alive():
            self.proxy = None  # don't reuse a connection that may be wedged
            self.last_where, self.last_note = "laptop", "laptop planner didn't answer"
            results = {g[0]: {"status": "timeout", "plan_s": time.time() - t0} for g in goals}
            return {"start_blocked": False, "boxed_in": False, "results": results}
        if "error" in box:
            self.proxy = None
            return self._local("laptop planner call failed: %s" % box["error"][:200], start, goals,
                               zones, budget, grace_min, lead, over)
        reply = decode_reply(box["reply"])
        if "refused" in reply:
            return self._local("laptop planner refused: %s" % reply["refused"], start, goals, zones,
                               budget, grace_min, lead, over)
        self.last_where, self.last_note = "laptop", ""
        return reply

    def _local(self, note, start, goals, zones, budget, grace_min, lead, over):
        budget = max(budget, self.local_budget)
        self.rospy.logwarn("planning on the car (budget %.0f s): %s", budget, note)
        self.last_where, self.last_note = "car", note
        return self.local.plan(start, goals, zones, budget, grace_min, lead, over)
