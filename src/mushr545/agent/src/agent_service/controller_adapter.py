"""Runs the students' controller inside agent_service.

Approved for this year only. The plan for next year is a ~cancel service in
control_ros.py and a separate controller node again, which replaces this file and the
three calls to it in service.py. Everything controller-specific lives here.

The controller is built the way control_node builds it, from the node's private
parameters, so the launch file loads control/config/parameters.yaml and
localization/config/parameters.yaml into this node's namespace. Its debug topics
appear under /car/agent_service/ instead of /car/controller/.
"""
import numpy as np

from control.control_ros import ControlROS, controllers, get_ros_params
from control.controller import time_parameterize_ramp_up_ramp_down


class ControllerAdapter(object):
    def __init__(self):
        controller_type, params = get_ros_params()
        self.controller = controllers[controller_type](**params)
        self.node = ControlROS(self.controller)
        self.node.start()

    def follow(self, path_xyt, speed):
        """Start tracking a path at a speed. Cancels any path being tracked."""
        self.controller.cancel_path()
        self.node.follow_path(self.speed_profile(np.asarray(path_xyt), speed))

    def speed_profile(self, path_xyt, speed):
        """The staff ramp profile. It raises IndexError for a path of 4+ points shorter
        than its two 0.5 m ramps (~1 m), e.g. a resume close to the goal (floor,
        2026-11-25). Such a path runs at the controller's min_speed instead."""
        try:
            return time_parameterize_ramp_up_ramp_down(path_xyt, speed, self.controller.min_speed)
        except IndexError:
            v = np.full(len(path_xyt), self.controller.min_speed)
            return np.hstack([path_xyt, v[:, np.newaxis]])

    def cancel(self):
        self.controller.cancel_path()

    def status(self):
        """(running, completed, errored). completed and errored are valid once not running."""
        running = self.controller.path is not None
        return running, bool(self.controller.completed), bool(self.controller.errored)

    def shutdown(self):
        self.node.shutdown()
