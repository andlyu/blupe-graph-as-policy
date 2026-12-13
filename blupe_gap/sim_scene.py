"""Build a provisional Robo-house marker scene from an archived reach report.

This is an offline simulation input. It does not bind a hardware task setup or
supply a calibration for real motion.
"""

import argparse
import json
from math import dist, isfinite
from pathlib import Path

import robosimstudio as rss
from scipy.spatial.transform import Rotation


STATION = "robot-ba8413962083809c"
CELL = "bench_075_light"
# RSS uses metres from the bench centre. The report supplies each point in
# both arm bases. Put the RSS YAM pair at its native fore/aft mount and place
# the arms half the reported lateral separation apart.
MOUNT_X = -0.3475


def measured_point(fields, name):
    point = tuple(float(fields[name][axis]) for axis in "xyz")
    if not all(isfinite(value) for value in point):
        raise ValueError(f"Non-finite {name}")
    return point


def build_scene(report, *, marker_length_m, marker_yaw_deg, keyboard_yaw_deg,
                support_height_m=0., split_support=False, keyboard_offset_m=(0., 0.)):
    if report.get("robot_id") != STATION:
        raise ValueError("Expected a Robo-house reach report")
    if not all(isfinite(value) for value in (marker_length_m, marker_yaw_deg, keyboard_yaw_deg, *keyboard_offset_m)):
        raise ValueError("Marker length and fixture headings must be finite")
    if not isfinite(support_height_m) or support_height_m < 0:
        raise ValueError("Support height must be finite and non-negative")
    left, right = (report["arms"][side] for side in ("left", "right"))
    marker_left = measured_point(left, "marker_center_m")
    marker_right = measured_point(right, "marker_center_m")
    arm_spacing = marker_right[1] - marker_left[1]
    if not .55 <= arm_spacing <= .70:
        raise ValueError("Unexpected lateral spacing in the provisional Robo-house frame")
    keyboard_left = measured_point(left, "keyboard_center_m")
    keyboard_right = measured_point(right, "keyboard_center_m")
    for a, b in ((marker_left, marker_right), (keyboard_left, keyboard_right)):
        if any(abs(value) > .001 for value in (a[0] - b[0], a[2] - b[2], b[1] - a[1] - arm_spacing)):
            raise ValueError("Report does not support a shared axis-aligned bench frame")
    width, depth = (float(v) for v in left["keyboard_size_m"])
    radius = float(left["marker_top_m"]) - marker_left[2]
    if not 0 < radius < marker_length_m / 2 or not all(isfinite(v) and v > 0 for v in (width, depth, keyboard_left[2])):
        raise ValueError("Invalid provisional marker or keyboard geometry")

    def bench_point(point):
        return (point[0] + MOUNT_X, point[1] + arm_spacing / 2, point[2])

    keyboard_top = bench_point(keyboard_left)
    keyboard_pose = (keyboard_top[0] + keyboard_offset_m[0], keyboard_top[1] + keyboard_offset_m[1],
                     keyboard_top[2] / 2,
                     *Rotation.from_euler("z", keyboard_yaw_deg, degrees=True).as_quat())
    marker_x, marker_y, marker_z = bench_point(marker_left)
    marker_pose = (marker_x, marker_y, marker_z + support_height_m,
                   *Rotation.from_euler("ZY", (marker_yaw_deg, 90), degrees=True).as_quat())
    scene = rss.Scene(cell=CELL, physics=rss.MUJOCO_500HZ)
    scene.add(rss.robot("yam_i2rt", arms_at={
        "left": (MOUNT_X, arm_spacing / 2, 0.),
        "right": (MOUNT_X, -arm_spacing / 2, 0.),
    }))
    scene.add(rss.box(name="keyboard", half=(width / 2, depth / 2, keyboard_top[2] / 2),
                      at=keyboard_pose, static=True, color=(.15, .15, .15)))
    if support_height_m:
        support_heading = Rotation.from_euler("z", marker_yaw_deg, degrees=True)
        offsets = (-.36 * marker_length_m, .36 * marker_length_m) if split_support else (0.,)
        half_length = .009 if split_support else .018
        for index, offset in enumerate(offsets):
            dx, dy, _ = support_heading.apply([offset, 0., 0.])
            scene.add(rss.box(name=f"marker_support_{index}",
                              half=(half_length, .016, support_height_m / 2),
                              at=(marker_x + dx, marker_y + dy, support_height_m / 2,
                                  *support_heading.as_quat()),
                              static=True, color=(.65, .50, .35)))
    marker = scene.add(rss.capsule(name="green_marker", radius=radius,
                                  half_height=marker_length_m / 2 - radius,
                                  at=marker_pose, mass=.015, friction=.65, color=(.04, .55, .06)))
    return scene, marker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reach_report", type=Path)
    parser.add_argument("--marker-length-m", type=float, required=True)
    parser.add_argument("--marker-yaw-deg", type=float, required=True)
    parser.add_argument("--keyboard-yaw-deg", type=float, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.reach_report.read_text())
    geometry = report.get("data", report)
    scene, marker = build_scene(geometry, marker_length_m=args.marker_length_m,
                                marker_yaw_deg=args.marker_yaw_deg,
                                keyboard_yaw_deg=args.keyboard_yaw_deg)
    sim = scene.build(device="cpu")
    initial = tuple(map(float, marker.position))
    sim.run(100).sync()
    final = tuple(map(float, marker.position))
    left = geometry["arms"]["left"]
    marker_center_z = measured_point(left, "marker_center_m")[2]
    radius = float(left["marker_top_m"]) - marker_center_z
    expected_z = initial[2] - marker_center_z + radius
    if (not all(isfinite(value) for value in (*initial, *final))
            or abs(final[2] - expected_z) > .001
            or dist(final[:2], initial[:2]) > .005):
        raise RuntimeError("Marker did not settle on the simulated bench at the expected height")
    args.out.write_text(json.dumps({
        "kind": "simulation_scene_smoke",
        "device": sim.platform.device,
        "geometry_captured_at": geometry.get("captured_at"),
        "geometry_calibration_id": geometry.get("calibration_id"),
        "geometry_calibration_status": geometry.get("calibration_status"),
        "simulated_seconds": sim.time,
        "marker_initial_world_m": initial,
        "marker_final_world_m": final,
        "marker_rest_height_error_m": final[2] - expected_z,
        "arm_motion_command_count": 0,
        "marker_length_m_estimate": args.marker_length_m,
        "marker_yaw_deg_assumption": args.marker_yaw_deg,
        "keyboard_yaw_deg_assumption": args.keyboard_yaw_deg,
        "marker_mass_kg_assumption": .015,
        "marker_friction_assumption": .65,
    }, indent=2) + "\n")


if __name__ == "__main__":
    main()
