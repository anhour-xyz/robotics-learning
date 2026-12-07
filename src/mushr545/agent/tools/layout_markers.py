#!/usr/bin/env python3
"""Publish the agent layout for rviz: stations, zones, no-go areas, and the planner's region.

Reads the same layout file as agent_service and plan_server, so what rviz shows is what the
planner uses. Run on the laptop (launch/viz.launch starts it with rviz):
  rosrun agent layout_markers.py _half:=west
Topics (latched):
  /agent_layout/markers    MarkerArray: stations with stop-pose arrows, zones (red while
                           avoided, outline only while open), no-go areas, the half's edge
  /agent_layout/plannable  OccupancyGrid: 100 where the planner may not put the car (walls,
                           no-go areas and the wall buffer, outside the half), 0 elsewhere
Zones are recoloured from /car/agent_service/avoided_zones (a JSON list).
"""
import json
import math
import os

import numpy as np
import rospkg
import rospy
from geometry_msgs.msg import Point, Pose, Quaternion
from nav_msgs.msg import MapMetaData, OccupancyGrid
from std_msgs.msg import ColorRGBA, String
from visualization_msgs.msg import Marker, MarkerArray

from agent_service.stations import Layout

FRAME = "map"
Z = 0.05  # draw slightly above the map


def rgba(r, g, b, a=1.0):
    return ColorRGBA(r, g, b, a)


def shape_points(shape, n=48):
    if "circle" in shape:
        x, y, r = shape["circle"]
        return [(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return [tuple(p) for p in shape["polygon"]]


class LayoutMarkers(object):
    def __init__(self):
        half = rospy.get_param("~half", "west")
        here = os.path.dirname(os.path.abspath(__file__))
        config = rospy.get_param("~config", os.path.join(here, "..", "config", "small_basement.yaml"))
        map_dir = rospy.get_param("~map_dir", os.path.join(rospkg.RosPack().get_path("agent"), "maps"))
        self.L = Layout(config, half, map_dir)
        self.avoided = []
        self.pub = rospy.Publisher("/agent_layout/markers", MarkerArray, queue_size=1, latch=True)
        self.grid_pub = rospy.Publisher("/agent_layout/plannable", OccupancyGrid, queue_size=1, latch=True)
        rospy.Subscriber(rospy.get_param("~avoided_topic", "/car/agent_service/avoided_zones"), String,
                         self.on_zones, queue_size=1)
        self.publish_grid()
        self.publish()
        rospy.loginfo("layout_markers: %s half, stations %s, zones %s, no-go %s, inflation %.2f m",
                      half, self.L.stations, sorted(self.L.zone_shapes), sorted(self.L.no_go_shapes),
                      self.L.inflation)

    def on_zones(self, msg):
        try:
            self.avoided = list(json.loads(msg.data))
        except ValueError:
            return
        self.publish()

    def marker(self, ns, mid, mtype, color, scale=(0.05, 0.05, 0.05)):
        m = Marker()
        m.header.frame_id, m.header.stamp = FRAME, rospy.Time.now()
        m.ns, m.id, m.type, m.action = ns, mid, mtype, Marker.ADD
        m.pose.orientation.w = 1.0
        m.scale.x, m.scale.y, m.scale.z = scale
        m.color = color
        return m

    def area(self, ns, mid, pts, fill, line, label=None):
        out = []
        f = self.marker(ns + "/fill", mid, Marker.TRIANGLE_LIST, fill, (1, 1, 1))
        cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        for i in range(len(pts)):  # fan from the centroid; the shapes here are convex
            a, b = pts[i], pts[(i + 1) % len(pts)]
            f.points += [Point(cx, cy, Z), Point(a[0], a[1], Z), Point(b[0], b[1], Z)]
        if fill.a > 0:
            out.append(f)
        o = self.marker(ns + "/edge", mid, Marker.LINE_STRIP, line, (0.06, 0, 0))
        o.points = [Point(x, y, Z + 0.01) for x, y in pts + pts[:1]]
        out.append(o)
        if label:
            t = self.marker(ns + "/label", mid, Marker.TEXT_VIEW_FACING, line, (0, 0, 0.35))
            t.pose.position = Point(cx, cy, 0.4)
            t.text = label
            out.append(t)
        return out

    def publish(self):
        L, ms, k = self.L, [], 0
        clear = Marker(action=Marker.DELETEALL)
        clear.header.frame_id = FRAME
        ms.append(clear)
        for name, shape in sorted(L.no_go_shapes.items()):
            ms += self.area("no_go", k, shape_points(shape), rgba(1.0, 0.45, 0.0, 0.55), rgba(1.0, 0.45, 0.0),
                            "no-go: " + name)
            k += 1
        for name, shape in sorted(L.zone_shapes.items()):
            on = name in self.avoided
            ms += self.area("zone", k, shape_points(shape), rgba(0.9, 0.1, 0.1, 0.45 if on else 0.0),
                            rgba(0.9, 0.1, 0.1) if on else rgba(0.9, 0.5, 0.5),
                            "%s (%s)" % (name, "AVOIDED" if on else "open"))
            k += 1
        # The half's edge
        H, W = L.free.shape
        y0, y1 = L.origin[1], L.origin[1] + H * L.resolution
        for key in ("x_max", "x_min"):
            if key in L.keep:
                x = float(L.keep[key])
                e = self.marker("half_edge", k, Marker.LINE_STRIP, rgba(0.55, 0.35, 0.8), (0.08, 0, 0))
                e.points = [Point(x, y0, Z), Point(x, y1, Z)]
                ms.append(e)
                k += 1
        # Stations: a disc, a label, an arrow per stop pose (blocked_by poses dashed in orange)
        for st in L.stations:
            poses = L.poses[st]
            x, y = poses[0].x, poses[0].y
            d = self.marker("station", k, Marker.CYLINDER, rgba(0.1, 0.45, 0.85, 0.8), (0.3, 0.3, 0.04))
            d.pose.position = Point(x, y, Z)
            t = self.marker("station/label", k, Marker.TEXT_VIEW_FACING, rgba(1, 1, 1), (0, 0, 0.5))
            t.pose.position = Point(x, y + 0.45, 0.5)
            t.text = st
            ms += [d, t]
            k += 1
            for p in poses:
                a = self.marker("station/pose", k, Marker.ARROW,
                                rgba(1.0, 0.6, 0.1) if p.blocked_by else rgba(0.2, 0.8, 1.0), (0.8, 0.08, 0.12))
                a.pose.position = Point(p.x, p.y, Z + 0.02)
                a.pose.orientation = Quaternion(0, 0, math.sin(p.theta / 2), math.cos(p.theta / 2))
                ms.append(a)
                k += 1
                if len(poses) > 1:
                    lt = self.marker("station/pose_label", k, Marker.TEXT_VIEW_FACING, rgba(0.85, 0.85, 0.85),
                                     (0, 0, 0.25))
                    lt.pose.position = Point(p.x + 0.9 * math.cos(p.theta), p.y + 0.9 * math.sin(p.theta), 0.3)
                    lt.text = p.name + (" (blocked by %s)" % ", ".join(p.blocked_by) if p.blocked_by else "")
                    ms.append(lt)
                    k += 1
        self.pub.publish(MarkerArray(markers=ms))

    def publish_grid(self, step=2):
        L = self.L
        blocked = ~L.base_region[::step, ::step]
        g = OccupancyGrid()
        g.header.frame_id, g.header.stamp = FRAME, rospy.Time.now()
        g.info = MapMetaData(resolution=L.resolution * step, width=blocked.shape[1], height=blocked.shape[0])
        g.info.origin = Pose(Point(L.origin[0], L.origin[1], 0.0), Quaternion(0, 0, 0, 1))
        g.data = (blocked.astype(np.int8) * 100).ravel().tolist()
        self.grid_pub.publish(g)


if __name__ == "__main__":
    rospy.init_node("layout_markers")
    LayoutMarkers()
    rospy.spin()
