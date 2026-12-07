"""The agent_service node: stations, zones, legs, watchdog and log.

See STAGE2_INTERFACE.md for the contract with CarWorld. Services live under the
node's private namespace, /car/agent_service/<name>.
"""
import json
import math
import os
import threading
import time

import numpy as np
import rospy
import tf2_ros
from ackermann_msgs.msg import AckermannDriveStamped
from geometry_msgs.msg import PoseWithCovarianceStamped
from sensor_msgs.msg import CompressedImage, Image

from agent import msg, srv
from agent_service.controller_adapter import ControllerAdapter

NO_PROGRESS = "no progress for 10 s, or too far off the path"


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


class Leg(object):
    def __init__(self, leg_id, station, speed_requested, speed_applied, at):
        self.leg_id, self.station = leg_id, station
        self.speed_requested, self.speed_applied = speed_requested, speed_applied
        self.at = at  # last station reached; stays put unless the leg arrives
        self.state, self.outcome, self.detail = "planning", "", ""
        self.retryable = False
        self.approach = ""
        self.stopped_between = []
        self.length_m = 0.0
        self.pose = (0.0, 0.0, 0.0)
        self.position_error_m = self.heading_error_deg = self.particle_spread_m = 0.0
        self.t0 = time.time()
        self.t_end = None
        self.pause_count = 0
        self.cancel_reason = None

    def to_msg(self):
        m = msg.LegState()
        m.leg_id, m.state, m.outcome, m.detail = self.leg_id, self.state, self.outcome, self.detail
        m.retryable = self.retryable
        m.station = self.station if self.outcome == "arrived" else ""
        m.approach, m.at = self.approach, self.at
        m.stopped_between = list(self.stopped_between)
        m.length_m = self.length_m
        m.speed_requested, m.speed_applied = self.speed_requested, self.speed_applied
        m.x, m.y, m.theta = self.pose
        m.position_error_m, m.heading_error_deg = self.position_error_m, self.heading_error_deg
        m.particle_spread_m = self.particle_spread_m
        m.elapsed_s = (self.t_end or time.time()) - self.t0
        m.pause_count = self.pause_count
        return m


class AgentService(object):
    def __init__(self, layout, planner):
        self.layout, self.planner = layout, planner
        p = lambda name, default: rospy.get_param("~" + name, default)
        self.sim = p("sim", False)
        self.publish_initialpose = p("publish_initialpose", True)
        self.require_deadman = p("require_deadman", True)
        self.heartbeat_limit = p("heartbeat_limit_s", 3.0)
        self.joy_limit = p("joy_limit_s", 0.5)
        self.deadman_button = int(p("deadman_button", 5))   # R1 on the course controllers
        self.max_pause = p("max_pause_s", 60.0)             # R1 released or joystick silent
        self.max_link_pause = p("max_link_pause_s", 30.0)   # laptop stopped polling
        self.pose_limit = p("pose_limit_s", 1.0)
        self.budget = p("planning_budget_s", 30.0)
        self.grace_min = p("grace_min_s", 3.0)
        self.lead = p("lead_in_m", 1.0)
        self.over = p("overshoot_m", 0.3)  # straight past the stop pose; see planner_helper
        self.tf_prefix = p("tf_prefix", "")
        self.camera_topic = p("camera_topic", "/car/camera/color/image_raw")
        # Sampled once per leg; an empty name (sim, no filter) skips it.
        self.particles_topic = p("particles_topic", "/car/particle_filter/particles")
        self.log_dir = os.path.expanduser(p("log_dir", "~/agent_logs"))
        os.makedirs(self.log_dir, exist_ok=True)

        self.lock = threading.RLock()
        self.legs, self.active = {}, None
        self.avoided = set()
        self.at, self.approach = layout.start, ""
        self.mission_id = None
        self.pose_lost = False
        self.last_poll = time.time()
        self.last_joy = None
        self.deadman_held = False
        self.log_file = None

        self.tf_buffer = tf2_ros.Buffer()
        self.tf_listener = tf2_ros.TransformListener(self.tf_buffer)
        self.ctrl = ControllerAdapter()
        self.initialpose_pub = rospy.Publisher("/initialpose", PoseWithCovarianceStamped, queue_size=1)
        self.safety_pub = rospy.Publisher("mux/ackermann_cmd_mux/input/safety", AckermannDriveStamped,
                                          queue_size=1)
        # For rviz (tools/layout_markers.py): the zones currently avoided, as a JSON list. Latched.
        from std_msgs.msg import String
        self._zones_msg = String
        self.zones_pub = rospy.Publisher("~avoided_zones", String, queue_size=1, latch=True)
        self.zones_pub.publish(String("[]"))
        if self.require_deadman:
            from sensor_msgs.msg import Joy
            rospy.Subscriber(p("joy_topic", "teleop/joy"), Joy, self._on_joy, queue_size=1)

        for name, cls, fn in (("get_info", srv.GetInfo, self.get_info),
                              ("begin_mission", srv.BeginMission, self.begin_mission),
                              ("start_leg", srv.StartLeg, self.start_leg),
                              ("get_leg", srv.GetLeg, self.get_leg),
                              ("cancel_leg", srv.CancelLeg, self.cancel_leg),
                              ("set_zone", srv.SetZone, self.set_zone),
                              ("capture", srv.Capture, self.capture),
                              ("end_mission", srv.EndMission, self.end_mission)):
            rospy.Service("~" + name, cls, fn)
        self._log("service_ready", half=layout.half, sim=self.sim)
        rospy.loginfo("agent_service ready: %s half, stations %s", layout.half, layout.stations)

    # ---- helpers -----------------------------------------------------------------

    def _log(self, event, **fields):
        rec = dict(t=round(time.time(), 3), event=event, mission=self.mission_id, **fields)
        line = json.dumps(rec, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
        if self.log_file is None:
            self.log_file = open(os.path.join(self.log_dir, "no_mission.jsonl"), "a")
        self.log_file.write(line + "\n")
        self.log_file.flush()

    def _on_joy(self, m):
        self.last_joy = time.time()
        self.deadman_held = len(m.buttons) > self.deadman_button and m.buttons[self.deadman_button] == 1

    def _pause_cause(self, now):
        """Why the leg must not drive right now, or None.

        link: the laptop stopped polling. joystick: no fresh joystick messages, so the
        operator's controller may be gone. operator: R1 released, which also stops the car
        through the teleop zero stream. The first two need the mux safety stop."""
        if now - self.last_poll > self.heartbeat_limit:
            return "link"
        if self.require_deadman:
            if self.last_joy is None or now - self.last_joy > self.joy_limit:
                return "joystick"
            if not self.deadman_held:
                return "operator"
        return None

    def _pose(self):
        """(x, y, theta, age_s) from TF, or None."""
        try:
            t = self.tf_buffer.lookup_transform("map", self.tf_prefix + "base_footprint", rospy.Time(0))
        except (tf2_ros.LookupException, tf2_ros.ConnectivityException, tf2_ros.ExtrapolationException):
            return None
        q = t.transform.rotation
        theta = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        age = (rospy.Time.now() - t.header.stamp).to_sec()
        return t.transform.translation.x, t.transform.translation.y, theta, age

    def _safety_stop(self, seconds=3.0):
        """Send zero speed on the mux's safety input, which outranks the joystick, until the
        car has stopped or `seconds` pass, then stop sending so the operator can drive."""
        def run():
            end, still_since, last = time.time() + seconds, None, None
            cmd = AckermannDriveStamped()
            while time.time() < end and not rospy.is_shutdown():
                cmd.header.stamp = rospy.Time.now()
                self.safety_pub.publish(cmd)
                pose = self._pose()
                if pose and last and math.hypot(pose[0] - last[0], pose[1] - last[1]) < 0.002:
                    still_since = still_since or time.time()
                    if time.time() - still_since > 0.5:
                        break
                else:
                    still_since = None
                last = pose
                time.sleep(0.05)
            self._log("safety_stop_released")
        self._log("safety_stop")
        threading.Thread(target=run, daemon=True).start()

    # ---- services ----------------------------------------------------------------

    def get_info(self, _):
        L = self.layout
        zones = sorted(L.zone_descriptions)
        return srv.GetInfoResponse(L.stations, zones, [L.zone_descriptions[z] for z in zones],
                                   L.default_speed, L.speed_cap)

    def begin_mission(self, req):
        with self.lock:
            if self.active:
                return srv.BeginMissionResponse(False, "a leg is active")
            if req.start_station not in self.layout.poses:
                return srv.BeginMissionResponse(False, "unknown station: " + req.start_station)
            if self.log_file:
                self.log_file.close()
            self.mission_id = req.mission_id or time.strftime("mission_%Y%m%d_%H%M%S")
            safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in self.mission_id)
            self.log_file = open(os.path.join(self.log_dir, safe + ".jsonl"), "a")
            self.avoided.clear()
            self.zones_pub.publish(self._zones_msg("[]"))
            self.pose_lost = False
            self.at, self.approach = req.start_station, ""
            start = self.layout.main_pose(req.start_station)
        detail = self._set_pose(start)
        self._log("begin_mission", start=req.start_station, pose=start.xyt, detail=detail)
        return srv.BeginMissionResponse(True, detail)

    def _set_pose(self, pose):
        if self.sim:
            from mushr_sim.srv import CarPose
            try:
                rospy.wait_for_service("/mushr_sim/reposition", 2.0)
                rospy.ServiceProxy("/mushr_sim/reposition", CarPose)(
                    rospy.get_param("~sim_car_name", "car"), pose.x, pose.y, pose.theta)
            except rospy.ROSException as err:
                return "sim reposition failed: %s" % err
        if self.publish_initialpose:
            m = PoseWithCovarianceStamped()
            m.header.frame_id, m.header.stamp = "map", rospy.Time.now()
            m.pose.pose.position.x, m.pose.pose.position.y = pose.x, pose.y
            m.pose.pose.orientation.z = math.sin(pose.theta / 2)
            m.pose.pose.orientation.w = math.cos(pose.theta / 2)
            self.initialpose_pub.publish(m)
        end = time.time() + 3.0
        while time.time() < end:
            cur = self._pose()
            if cur and math.hypot(cur[0] - pose.x, cur[1] - pose.y) < 0.2:
                return ""
            time.sleep(0.1)
        return "pose not confirmed near the start station"

    def start_leg(self, req):
        with self.lock:
            if req.leg_id in self.legs:
                leg = self.legs[req.leg_id]
                return srv.StartLegResponse(True, "", leg.speed_applied)
            if self.active:
                return srv.StartLegResponse(False, "busy", 0.0)
            if self.pose_lost:
                return srv.StartLegResponse(False, "pose lost", 0.0)
            if self.mission_id is None:
                return srv.StartLegResponse(False, "no mission begun", 0.0)
            if req.station not in self.layout.poses:
                return srv.StartLegResponse(False, "unknown station: " + req.station, 0.0)
            requested = float(req.speed) if req.speed > 0 else self.layout.default_speed
            applied = min(max(requested, self.layout.speed_min), self.layout.speed_cap)
            note = ""
            if applied > requested + 1e-6:
                note = "speed raised to the minimum {} m/s".format(self.layout.speed_min)
            elif applied < requested - 1e-6:
                note = "speed limited to the cap {} m/s".format(self.layout.speed_cap)
            leg = Leg(req.leg_id, req.station, requested, applied, self.at)
            self.legs[req.leg_id] = leg
            self.active = req.leg_id
            self.last_poll = time.time()
        self._log("start_leg", leg=req.leg_id, station=req.station, speed_requested=requested,
                  speed_applied=applied, at=leg.at, avoided=sorted(self.avoided),
                  **({"note": note} if note else {}))
        threading.Thread(target=self._run_leg, args=(leg,), daemon=True).start()
        return srv.StartLegResponse(True, "", applied)

    def get_leg(self, req):
        self.last_poll = time.time()
        with self.lock:
            leg = self.legs.get(req.leg_id)
            if leg is None:
                m = msg.LegState(leg_id=req.leg_id, state="done", outcome="not_ready",
                                 detail="unknown leg", at=self.at)
                return srv.GetLegResponse(m)
            return srv.GetLegResponse(leg.to_msg())

    def cancel_leg(self, req):
        with self.lock:
            leg = self.legs.get(req.leg_id)
            if leg and leg.state != "done":
                leg.cancel_reason = req.reason or "cancelled"
        self._log("cancel_leg", leg=req.leg_id, reason=req.reason)
        return srv.CancelLegResponse(True)

    def set_zone(self, req):
        with self.lock:
            if req.zone not in self.layout.zone_masks:
                ok, detail = False, "unknown zone: " + req.zone
            elif self.active:
                ok, detail = False, "a leg is active"
            elif req.avoided and req.zone in self.avoided:
                ok, detail = False, "zone is already avoided"
            elif not req.avoided and req.zone not in self.avoided:
                ok, detail = False, "zone is not currently avoided"
            else:
                (self.avoided.add if req.avoided else self.avoided.discard)(req.zone)
                ok, detail = True, ""
            active = sorted(self.avoided)
            self.zones_pub.publish(self._zones_msg(json.dumps(active)))
        self._log("set_zone", zone=req.zone, avoided=req.avoided, ok=ok, detail=detail, active=active)
        return srv.SetZoneResponse(ok, detail, active)

    def capture(self, _):
        img = CompressedImage(format="jpeg")
        try:
            raw = rospy.wait_for_message(self.camera_topic, Image, timeout=2.0)
            import cv2
            a = np.frombuffer(raw.data, np.uint8).reshape(raw.height, raw.width, -1)
            if raw.encoding == "rgb8":
                a = a[:, :, ::-1]
            ok, buf = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ok:
                img.data = buf.tobytes()
                img.header = raw.header
        except (rospy.ROSException, ValueError) as err:
            rospy.logwarn("capture failed: %s", err)
        with self.lock:
            at, approach = self.at, self.approach
        self._log("capture", ok=bool(img.data), at=at, approach=approach)
        return srv.CaptureResponse(img, at, approach)

    def end_mission(self, req):
        self._log("end_mission", report=req.report, at=self.at)
        with self.lock:
            if self.log_file:
                self.log_file.close()
                self.log_file = None
            self.mission_id = None
        return srv.EndMissionResponse(True)

    # ---- one leg -----------------------------------------------------------------

    def _particle_spread(self):
        """RMS distance of the filter's particle sample from its mean, in m, or 0.0.
        Sampled once, because a standing subscription makes the filter publish them."""
        if not self.particles_topic:
            return 0.0
        from geometry_msgs.msg import PoseArray
        try:
            m = rospy.wait_for_message(self.particles_topic, PoseArray, timeout=1.0)
        except rospy.ROSException:
            return 0.0
        xy = np.array([[q.position.x, q.position.y] for q in m.poses])
        if len(xy) < 2:
            return 0.0
        return float(np.sqrt(((xy - xy.mean(0)) ** 2).sum(1).mean()))

    def _finish(self, leg, outcome, detail="", retryable=False, start_xy=None):
        spread = self._particle_spread()
        with self.lock:
            leg.particle_spread_m = spread
            leg.outcome, leg.detail, leg.retryable = outcome, detail, retryable
            pose = self._pose()
            if pose:
                leg.pose = pose[:3]
            if outcome == "arrived":
                self.at, self.approach = leg.station, leg.approach
                leg.at = leg.station
            else:
                leg.approach = ""
                moved = start_xy is not None and pose is not None and \
                    math.hypot(pose[0] - start_xy[0], pose[1] - start_xy[1]) > 0.3
                if moved:
                    leg.stopped_between = [leg.at, leg.station]
                    self.approach = ""
            leg.state, leg.t_end = "done", time.time()
            self.active = None
        self._log("leg_done", leg=leg.leg_id, outcome=outcome, detail=detail, retryable=retryable,
                  at=leg.at, approach=leg.approach, stopped_between=leg.stopped_between,
                  pose=leg.pose, position_error_m=leg.position_error_m,
                  heading_error_deg=leg.heading_error_deg, particle_spread_m=round(leg.particle_spread_m, 3),
                  pause_count=leg.pause_count, elapsed_s=leg.t_end - leg.t0)

    def _run_leg(self, leg):
        try:
            self._drive_leg(leg)
        except Exception as err:  # a bug must not leave the leg running forever
            rospy.logerr("leg %s failed: %r", leg.leg_id, err)
            self.ctrl.cancel()
            self._finish(leg, "stuck", "internal error: %r" % err, retryable=False)

    def _plan_from(self, leg, start):
        """Plan from a pose to the leg's station. Returns (path, length, goal pose) or
        finishes the leg and returns None."""
        with self.lock:
            zones = sorted(self.avoided)
        poses = self.layout.poses[leg.station]
        eligible = [p for p in poses if not set(p.blocked_by) & set(zones)]
        if not eligible:
            self._finish(leg, "planning_failed", "no path: every stop pose is blocked by an avoided zone")
            return None
        result = self.planner.plan(start, [(p.name, p.xyt, p.lead_in_m) for p in eligible], zones,
                                   self.budget, self.grace_min, self.lead, self.over)
        self._log("plan", leg=leg.leg_id, start=start, zones=zones,
                  results={k: {f: v[f] for f in v if f != "path"} for k, v in result["results"].items()},
                  start_blocked=result["start_blocked"],
                  where=getattr(self.planner, "last_where", "car"),
                  note=getattr(self.planner, "last_note", ""))
        if result["start_blocked"]:
            self._finish(leg, "planning_failed",
                         "start blocked: the car is too close to a wall or inside an avoided zone")
            return None
        oks = {k: v for k, v in result["results"].items() if v["status"] == "ok"}
        if not oks and result.get("boxed_in"):
            self._finish(leg, "planning_failed",
                         "start blocked: no room to turn from here, the car must be moved by hand")
            return None
        if not oks:
            if any(v["status"] == "timeout" for v in result["results"].values()):
                self._finish(leg, "planning_failed", "planning timed out", retryable=True)
            else:
                self._finish(leg, "planning_failed", "no path")
            return None
        name = min(oks, key=lambda k: oks[k]["length"])
        leg.approach = name if len(poses) > 1 else ""
        return oks[name]["path"], oks[name]["length"], next(p for p in eligible if p.name == name)

    def _fresh_pose(self):
        pose = self._pose()
        return None if pose is None or pose[3] > self.pose_limit else pose

    def _drive_leg(self, leg):
        pose = self._fresh_pose()
        if pose is None:
            self.pose_lost = True
            return self._finish(leg, "lost_pose", "no fresh pose from the particle filter")
        start = pose[:3]
        with self.lock:
            zones = set(self.avoided)
        for p in self.layout.poses[leg.station]:
            # Already there: report arrival instead of planning a loop back to the same spot.
            if not set(p.blocked_by) & zones and math.hypot(start[0] - p.x, start[1] - p.y) < 0.35 \
                    and abs(math.degrees(wrap(start[2] - p.theta))) < 20:
                leg.approach = p.name if len(self.layout.poses[leg.station]) > 1 else ""
                leg.position_error_m = math.hypot(start[0] - p.x, start[1] - p.y)
                leg.heading_error_deg = math.degrees(wrap(start[2] - p.theta))
                return self._finish(leg, "arrived")
        planned = self._plan_from(leg, start)
        if planned is None:
            return
        path, leg.length_m, goal = planned
        # The leg's time limit. Time spent paused is added back, so the clock stops.
        # Counted from when planning ended if it ran past the budget (the car's slower fallback).
        limit = max(leg.t0 + self.budget, time.time()) + 2 * leg.length_m / leg.speed_applied + 30
        early_retry_used = False
        pause = None  # (cause, since) while paused
        following = False
        t_follow, next_log = 0.0, 0.0

        while True:
            now = time.time()
            if leg.cancel_reason:
                self.ctrl.cancel()
                return self._finish(leg, "cancelled", leg.cancel_reason, start_xy=start)
            pose = self._fresh_pose()
            if pose is None:
                self.ctrl.cancel()
                self._safety_stop()
                self.pose_lost = True
                return self._finish(leg, "lost_pose", "no fresh pose from the particle filter", start_xy=start)
            with self.lock:
                leg.pose = pose[:3]
            if now >= next_log:
                self._log("pose", leg=leg.leg_id, x=round(pose[0], 3), y=round(pose[1], 3),
                          theta=round(pose[2], 3), clearance=round(self.layout.clearance(pose[0], pose[1]), 3))
                next_log = now + 0.2

            cause = self._pause_cause(now)
            if pause is None and cause:
                # Stop before the controller's 10 s stuck detector can fire.
                self.ctrl.cancel()
                following = False
                if cause in ("link", "joystick"):
                    self._safety_stop()
                pause = (cause, now)
                with self.lock:
                    leg.state = "paused"
                    leg.pause_count += 1
                self._log("pause", leg=leg.leg_id, cause=cause, pause_count=leg.pause_count)
            elif pause is not None and cause and cause != pause[0]:
                pause = (cause, pause[1])  # keep the start time; the worst current cause decides
            if pause is not None:
                if cause is None:
                    paused_for = now - pause[1]
                    limit += paused_for
                    self._log("resume", leg=leg.leg_id, after_s=round(paused_for, 1))
                    pause = None
                    # Continue the same path from the nearest point if the car is still on
                    # it: a pause mid-turn can leave a pose where only that continuation fits.
                    d = np.hypot(path[:, 0] - pose[0], path[:, 1] - pose[1])
                    k = int(np.argmin(d))
                    if d[k] < 0.5 and k < len(path) - 2:
                        path = path[k:]
                        self._log("resume_path", leg=leg.leg_id, from_index=k, off_path_m=round(float(d[k]), 3))
                    else:
                        with self.lock:
                            leg.state = "planning"
                        planned = self._plan_from(leg, pose[:3])  # replan from where the car stopped
                        if planned is None:
                            return
                        path, leg.length_m, goal = planned
                    with self.lock:
                        leg.state = "driving"
                else:
                    paused_for = now - pause[1]
                    if pause[0] == "link" and paused_for > self.max_link_pause:
                        return self._finish(leg, "link_lost", "the laptop stopped polling for %.0f s"
                                            % paused_for, start_xy=start)
                    if pause[0] != "link" and paused_for > self.max_pause:
                        return self._finish(leg, "operator_paused", "paused by the operator for %.0f s"
                                            % paused_for, True, start_xy=start)
                    time.sleep(0.1)
                    continue

            if not following:
                with self.lock:
                    leg.state = "driving"
                self.ctrl.follow(path, leg.speed_applied)
                following, t_follow = True, time.time()
                time.sleep(0.1)
                continue

            if now > limit:
                self.ctrl.cancel()
                return self._finish(leg, "timed_out", "the leg passed its time limit", True, start_xy=start)
            running, completed, errored = self.ctrl.status()
            if not running:
                if completed:
                    leg.position_error_m = math.hypot(pose[0] - goal.x, pose[1] - goal.y)
                    leg.heading_error_deg = math.degrees(wrap(pose[2] - goal.theta))
                    return self._finish(leg, "arrived")
                if errored and now - t_follow < 1.0 and not early_retry_used:
                    # In sim, the first path after a teleport is checked against the old pose.
                    self._log("retry_early_error", leg=leg.leg_id)
                    early_retry_used, following = True, False
                    time.sleep(0.5)
                    continue
                if errored:
                    return self._finish(leg, "stuck", NO_PROGRESS, True, start_xy=start)
                return self._finish(leg, "cancelled", "the controller stopped the path", start_xy=start)
            time.sleep(0.1)
