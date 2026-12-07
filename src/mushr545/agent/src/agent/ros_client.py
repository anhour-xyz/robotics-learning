"""ROS client for CarWorld: calls the car-side agent_service over ROS services.

Not yet run against the real agent_service. It is tested over real ROS against
tools/fake_service_node.py (tools/ros_smoke.py). The service names come from the
table in STAGE2_INTERFACE.md. The message definitions are
in ros_proposal/, agreed with the laptop agent; every name lives in this file,
so only this file changes if they do.

Each call has a timeout, and any ROS communication failure becomes
TransportError, which CarWorld retries. rospy service calls have no timeout of
their own and can hang for a long time when Wi-Fi drops mid-call, so each call
runs in a worker thread and is abandoned after 2 x CALL_TIMEOUT_S.
"""
import concurrent.futures
import importlib

from agent.carworld import TransportError

SRV_PACKAGE = "agent"  # catkin merges agent.msg and agent.srv into this module
NAMESPACE = "/car/agent_service/"  # the node runs in the /car namespace
CALL_TIMEOUT_S = 2.0
SERVICES = ("GetInfo", "BeginMission", "StartLeg", "GetLeg", "CancelLeg",
            "SetZone", "Capture", "EndMission")
LEG_FIELDS = ("leg_id", "state", "outcome", "detail", "station", "approach",
              "at", "length_m", "speed_requested", "speed_applied",
              "stopped_between", "x", "y", "theta",
              "position_error_m", "heading_error_deg", "particle_spread_m",
              "elapsed_s", "pause_count", "retryable")


def _snake(name):
    out = ""
    for i, c in enumerate(name):
        out += ("_" if i and c.isupper() else "") + c.lower()
    return out


class RosClient(object):
    def __init__(self, namespace=NAMESPACE, package=SRV_PACKAGE,
                 timeout=CALL_TIMEOUT_S):
        import rospy  # imported here so the rest of the agent runs without ROS
        self.rospy = rospy
        self.timeout = timeout
        # Abandoned calls keep a thread until rospy gives up, hence several.
        self.pool = concurrent.futures.ThreadPoolExecutor(8)
        srv = importlib.import_module(package + ".srv")
        self.proxies = {}
        for name in SERVICES:
            self.proxies[name] = rospy.ServiceProxy(
                namespace + _snake(name), getattr(srv, name))

    def _call(self, name, **request):
        proxy = self.proxies[name]
        def call():
            proxy.wait_for_service(timeout=self.timeout)
            return proxy(**request)
        try:
            return self.pool.submit(call).result(timeout=self.timeout * 2)
        except concurrent.futures.TimeoutError:
            raise TransportError("{}: no reply".format(name))
        except (self.rospy.ROSException, self.rospy.ServiceException,
                OSError) as err:
            raise TransportError("{}: {}".format(name, err))

    def get_info(self):
        r = self._call("GetInfo")
        return {"stations": list(r.stations),
                "zones": dict(zip(r.zone_names, r.zone_descriptions)),
                "default_speed": r.default_speed, "speed_cap": r.speed_cap}

    def begin_mission(self, mission_id, start_station):
        r = self._call("BeginMission", mission_id=mission_id,
                       start_station=start_station)
        return {"ok": r.ok, "detail": r.detail}

    def start_leg(self, leg_id, station, speed):
        r = self._call("StartLeg", leg_id=leg_id, station=station,
                       speed=float(speed))
        return {"accepted": r.accepted, "reason": r.reason,
                "speed_applied": r.speed_applied}

    def get_leg(self, leg_id):
        s = self._call("GetLeg", leg_id=leg_id).leg
        out = {f: getattr(s, f) for f in LEG_FIELDS if hasattr(s, f)}
        for f in ("approach", "detail", "station", "outcome"):
            if out.get(f) == "":
                out[f] = None  # ROS strings can't be null
        out["stopped_between"] = list(out.get("stopped_between") or []) or None
        return out

    def cancel_leg(self, leg_id, reason):
        return {"ok": self._call("CancelLeg", leg_id=leg_id, reason=reason).ok}

    def set_zone(self, zone, avoided):
        r = self._call("SetZone", zone=zone, avoided=avoided)
        return {"ok": r.ok, "detail": r.detail, "active": list(r.active)}

    def capture(self):
        r = self._call("Capture")
        return {"jpeg": bytes(r.image.data), "at": r.at, "approach": r.approach}

    def end_mission(self, report):
        return {"ok": self._call("EndMission", report=report).ok}
