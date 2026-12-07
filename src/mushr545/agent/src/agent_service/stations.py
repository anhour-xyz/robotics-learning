"""Stations, zones and the plannable map for one half of the floor.

No ROS here: this runs in the planning helper before rospy starts.
"""
import math
import os

import cv2
import numpy as np
import yaml


class Pose(object):
    def __init__(self, station, name, x, y, heading_deg, blocked_by=(), lead_in_m=None):
        self.station, self.name = station, name
        self.lead_in_m = None if lead_in_m is None else float(lead_in_m)  # None: the node's default
        self.x, self.y = float(x), float(y)
        self.theta = math.radians(float(heading_deg))
        self.blocked_by = tuple(blocked_by)

    @property
    def xyt(self):
        return np.array([self.x, self.y, self.theta])


class Layout(object):
    """One half of the stations file, plus the map it plans on."""

    def __init__(self, config_path, half, map_dir):
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
        h = cfg["halves"][half]
        self.half = half
        self.inflation = float(cfg["inflation_m"])
        self.connection_radius = float(cfg["connection_radius"])
        self.num_vertices = int(cfg["num_vertices"])
        self.default_speed = float(cfg["speed"]["default"])
        self.speed_cap = float(cfg["speed"]["cap"])
        self.speed_min = float(cfg["speed"].get("min", 0.0))
        self.keep = h["keep"]
        self.start = h["start"]
        self.zone_descriptions = {z: v["description"] for z, v in h["zones"].items()}
        self.zone_shapes = {z: v["shape"] for z, v in h["zones"].items()}
        # Permanent no-go areas the LiDAR can't see (stairs): painted as walls before inflation.
        self.no_go_shapes = {n: v["shape"] for n, v in (h.get("no_go") or {}).items()}
        self.poses = {}  # station -> [Pose]
        for st, v in h["stations"].items():
            self.poses[st] = [Pose(st, name, **p) for name, p in v["poses"].items()]
        self.map_path = os.path.join(map_dir, cfg["map"])
        self._load_map()

    @property
    def stations(self):
        return sorted(self.poses)

    def main_pose(self, station):
        """The pose used to start a mission at a station: its first pose."""
        return self.poses[station][0]

    def _load_map(self):
        """Same free/occupied rule as map_server and utils.get_map: free where p < free_thresh."""
        with open(self.map_path) as f:
            meta = yaml.safe_load(f)
        img = cv2.imread(os.path.join(os.path.dirname(self.map_path), meta["image"]),
                         cv2.IMREAD_GRAYSCALE)
        p = (255 - img.astype(float)) / 255.0
        if meta.get("negate", 0):
            p = 1 - p
        free = (p < float(meta["free_thresh"]))[::-1].copy()  # row 0 is y = origin y
        self.resolution = float(meta["resolution"])
        self.origin = [float(v) for v in meta["origin"][:2]]
        self.free = free
        for shape in self.no_go_shapes.values():
            free &= ~self._shape_mask(shape)
        # Distance to the nearest wall, for inflation and for clearance numbers in the log.
        self.dist = cv2.distanceTransform(free.astype(np.uint8), cv2.DIST_L2, 5) * self.resolution
        region = self.dist >= self.inflation
        yy, xx = np.mgrid[:free.shape[0], :free.shape[1]]
        X = self.origin[0] + (xx + .5) * self.resolution
        if "x_max" in self.keep:
            region &= X <= float(self.keep["x_max"])
        if "x_min" in self.keep:
            region &= X >= float(self.keep["x_min"])
        self.base_region = region
        self.zone_masks = {z: self._shape_mask(s) for z, s in self.zone_shapes.items()}

    def _shape_mask(self, shape):
        h, w = self.free.shape
        m = np.zeros((h, w), np.uint8)
        px = lambda x, y: [int((x - self.origin[0]) / self.resolution),
                           int((y - self.origin[1]) / self.resolution)]
        if "circle" in shape:
            x, y, r = shape["circle"]
            cv2.circle(m, tuple(px(x, y)), int(round(r / self.resolution)), 1, -1)
        elif "polygon" in shape:
            cv2.fillPoly(m, [np.array([px(x, y) for x, y in shape["polygon"]], np.int32)], 1)
        else:
            raise ValueError("unknown zone shape %r" % (shape,))
        return m.astype(bool)

    def clearance(self, x, y):
        i = int((y - self.origin[1]) / self.resolution)
        j = int((x - self.origin[0]) / self.resolution)
        if 0 <= i < self.dist.shape[0] and 0 <= j < self.dist.shape[1]:
            return float(self.dist[i, j])
        return 0.0
