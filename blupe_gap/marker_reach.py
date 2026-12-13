"""Necessary geometry checks for the overhead marker task, never a motion permit."""

import numpy as np
from scipy.spatial.transform import Rotation

from remote_yam.api_depth import require_depth_age
from remote_yam.roboharness_control import ARMS, InputRejected
from remote_yam.yam_gripper_reference import reference_for_model

from .keyboard_rgbd import measure_keyboard_surface
from .marker_rgbd import locate_green_marker


def _xyz(point):
    return np.array([point[axis] for axis in "xyz"])


def _pad_heights(control, tool_z, rotation, fractions):
    """Bound the Z span of each nominal pad throughout a linear close."""
    ref = reference_for_model(control.ik, control.robot_id)
    if not ref.get("available"):
        raise InputRejected("No matching nominal gripper geometry for this station")
    heights = []
    for bounds, axis in zip(ref["closed_pad_bounds_tool_m"], ref["pad_opening_axes_tool"], strict=True):
        # Project each box and its slide separately. The extrema along a
        # fixed direction occur at corners and the two ends of the slide.
        z = rotation[2]
        box = np.asarray(bounds) * z
        slide = np.dot(axis, z) * ref["per_jaw_travel_m"] * np.asarray(fractions)
        heights.append((float(tool_z + box.min(axis=0).sum() + slide.min()),
                        float(tool_z + box.max(axis=0).sum() + slide.max())))
    return heights


def check_marker_targets(control, setup, marker, keyboard):
    """Reject an impossible observed pickup or placement before opening the hand."""
    lower, upper = control.bounds[ARMS.index(setup["arm"])]
    targets = {}
    for stage in ("approach", "grasp", "lift", "release", "withdraw"):
        source = keyboard if stage in ("release", "withdraw") else marker
        target = _xyz(source["center"]) + setup[stage + "_offset_m"]
        if not np.all(np.isfinite(target) & (target >= lower) & (target <= upper)):
            raise InputRejected(f"The {stage} target is outside the existing YAM workspace")
        targets[stage] = target
    rotation = Rotation.from_quat([setup["tool_orientation"][k] for k in "xyzw"]).as_matrix()
    pads = _pad_heights(control, targets["grasp"][2], rotation,
                        (setup["closed_fraction"], setup["open_fraction"]))
    center, extent = marker["center"]["z"], marker["extent"]["z"]
    # The marker detector fits yaw only. Its Z extent is already in the arm base.
    if any(lo > center + extent or hi < center - extent for lo, hi in pads):
        raise InputRejected("The nominal gripper pads miss the observed pen height at the configured grasp")


def inspect_marker_scene(control, snapshot, calibration_id):
    """One paired frame, both bases. A vertical reach screen only, without offsets."""
    if (snapshot.metadata["robot_id"] != control.robot_id or snapshot.metadata["camera"] != "top"
            or snapshot.metadata["calibration_id"] != calibration_id):
        raise ValueError("Camera frame does not match the configured station")
    require_depth_age(snapshot.age())
    arms = {}
    for arm, (lower, upper) in zip(ARMS, control.bounds, strict=True):
        marker = locate_green_marker(snapshot, arm)
        keyboard = measure_keyboard_surface(snapshot, arm)
        # Tool +Z points down. Use the full slide, the most favorable height
        # allowed by the runner and the lower reach shared by both pads.
        pads = _pad_heights(control, lower[2], np.diag([1., -1., -1.]), (0., 1.))
        pad_floor = max(lo for lo, _ in pads)
        top = marker["center"]["z"] + marker["extent"]["z"]
        centers_xy = np.array([_xyz(item["center"])[:2] for item in (marker, keyboard)])
        arms[arm] = {
            "marker_center_m": marker["center"], "keyboard_center_m": keyboard["center"],
            "keyboard_size_m": [2 * v for v in keyboard["half_extents_m"]],
            "marker_top_m": top, "vertical_pad_floor_m": pad_floor,
            "below_vertical_reach": top < pad_floor,
            "centers_in_xy_bounds": bool(np.all((centers_xy >= lower[:2]) & (centers_xy <= upper[:2]))),
        }
    require_depth_age(snapshot.age())
    return {"captured_at": snapshot.metadata["captured_at"], "robot_id": control.robot_id,
            "calibration_id": calibration_id, "arms": arms,
            "calibration_status": snapshot.calibration["quality"].get("status"),
            "scope": "nominal_vertical_reach_only"}
