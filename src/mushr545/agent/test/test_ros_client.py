"""RosClient with stand-in rospy and .srv modules: timeouts and field mapping."""
import sys
import threading
import types
import unittest

from agent.carworld import TransportError


class ROSException(Exception):
    pass


class ServiceException(Exception):
    pass


class Proxy(object):
    behavior = {}

    def __init__(self, name, cls):
        self.name = name

    def wait_for_service(self, timeout):
        pass

    def __call__(self, **req):
        return Proxy.behavior[self.name](**req)


def install():
    rospy = types.ModuleType("rospy")
    rospy.ROSException, rospy.ServiceException = ROSException, ServiceException
    rospy.ServiceProxy = Proxy
    srv = types.ModuleType("agent.srv")
    for n in ("GetInfo", "BeginMission", "StartLeg", "GetLeg", "CancelLeg",
              "SetZone", "Capture", "EndMission"):
        setattr(srv, n, object)
    sys.modules.update({"rospy": rospy, "agent.srv": srv})


class RosClientTest(unittest.TestCase):
    def setUp(self):
        install()
        from agent import ros_client
        self.c = ros_client.RosClient(timeout=0.1)

    def test_hung_call_becomes_transport_error(self):
        gate = threading.Event()
        Proxy.behavior["/car/agent_service/get_leg"] = lambda **r: gate.wait(5)
        with self.assertRaises(TransportError):
            self.c.get_leg("m-1")
        gate.set()

    def test_service_exception_becomes_transport_error(self):
        def boom(**r):
            raise ServiceException("connection reset")
        Proxy.behavior["/car/agent_service/start_leg"] = boom
        with self.assertRaises(TransportError):
            self.c.start_leg("m-1", "B", 0.5)

    def test_leg_state_mapping(self):
        leg = types.SimpleNamespace(leg_id="m-1", state="done",
                                    outcome="arrived", detail="", station="B",
                                    approach="", at="B", length_m=12.0)
        Proxy.behavior["/car/agent_service/get_leg"] = \
            lambda **r: types.SimpleNamespace(leg=leg)
        s = self.c.get_leg("m-1")
        self.assertEqual(s["station"], "B")
        self.assertIsNone(s["approach"])
        self.assertIsNone(s["detail"])
        self.assertIsNone(s["stopped_between"])
        self.assertNotIn("retryable", s)

    def test_info_mapping(self):
        Proxy.behavior["/car/agent_service/get_info"] = lambda **r: \
            types.SimpleNamespace(stations=["A", "B"], zone_names=["z"],
                                  zone_descriptions=["the z"],
                                  default_speed=0.5, speed_cap=1.0)
        self.assertEqual(self.c.get_info()["zones"], {"z": "the z"})


if __name__ == "__main__":
    unittest.main()
