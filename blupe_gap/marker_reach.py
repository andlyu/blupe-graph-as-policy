"""Necessary geometry checks for the overhead marker task, never a motion permit."""

import numpy as np
from scipy.spatial.transform import Rotation

from remote_yam.api_depth import require_depth_age
from remote_yam.roboharness_control import ARMS, InputRejected
from remote_yam.yam_gripper_reference import reference_for_model

from .keyboard_rgbd import measure_keyboard_surface
from .marker_rgbd import locate_green_marker
from .task_setup import MAX_PICKUP_PITCH_RAD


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


def _clears_plane(reference, height, normal_in_tool, fractions):
    """Conservative CAD boxes across the full slide, including endpoint pose error."""
    for part in reference["nominal_cad"]["parts"].values():
        box = np.asarray(part["closed_bounds_tool_m"])
        for fraction in fractions:
            shifted = box + np.asarray(part["opening_axis_tool"]) * part["travel_m"] * fraction
            lowest = height + (shifted * normal_in_tool).min(axis=0).sum()
            radius = np.linalg.norm(np.abs(shifted).max(axis=0))
            if lowest <= .002 + .01 * radius:
                return False
    return True


def _centered_span(reference, matrix, marker_axes, extent, offset, fractions):
    """Both contact pads must span the center height and straddle the barrel.

    The marker's long axis is aligned with tool X before pitching about Y.
    Check both ends of each pad slide, so a union across openings cannot pass.
    """
    along, across = marker_axes[:, 0] @ matrix, marker_axes[:, 1] @ matrix
    for bounds, axis in zip(reference["closed_pad_bounds_tool_m"], reference["pad_opening_axes_tool"], strict=True):
        for index, fraction in enumerate(fractions):
            box = np.asarray(bounds) + np.asarray(axis) * reference["per_jaw_travel_m"] * fraction
            error = .002 + .01 * np.linalg.norm(np.abs(box).max(axis=0))
            heights = box * matrix[2]
            if (offset + heights.min(axis=0).sum() > -error or
                    offset + heights.max(axis=0).sum() < error):
                return False
            if np.abs(box * along).max(axis=0).sum() + error > extent[0]:
                raise InputRejected("The pad extends past the ends of the observed marker")
            side = box * across
            lo, hi = side.min(axis=0).sum(), side.max(axis=0).sum()
            if index == 0:
                if max(abs(lo), abs(hi)) + error >= extent[1]:
                    raise InputRejected("The reviewed closed opening cannot pinch this marker")
            elif lo <= extent[1] + error and hi >= -extent[1] - error:
                raise InputRejected("The reviewed opening is too narrow to clear this marker")
    return True


def resolve_pickup_pitch(control, setup, marker, cancelled):
    """Resolve an opt-in signed tilt range on a private setup copy, before route validation."""
    limit = setup.pop("pickup_pitch_limit_rad")
    surface = setup.pop("pickup_surface_max_z_m")
    lower, upper = control.bounds[ARMS.index(setup["arm"])]
    target = _xyz(marker["center"]) + setup["grasp_offset_m"]
    if not np.all(np.isfinite(target) & (target >= lower) & (target <= upper)):
        raise InputRejected("The grasp target is outside the existing YAM workspace")
    reference = reference_for_model(control.ik, control.robot_id)
    if not reference.get("available"):
        raise InputRejected("No matching nominal gripper geometry for this station")
    grasp = Rotation.from_quat([setup["tool_orientation"][k] for k in "xyzw"])
    release = Rotation.from_quat([setup["placement_tool_orientation"][k] for k in "xyzw"])
    axes = Rotation.from_quat([marker["orientation"][k] for k in "xyzw"]).as_matrix()
    if (grasp.as_matrix()[2, 2] > -np.cos(.01) or
            abs(grasp.as_matrix()[:, 0] @ axes[:, 0]) < np.cos(.01)):
        raise InputRejected("The vertical pickup frame is misaligned with the marker")
    fractions = (setup["closed_fraction"], setup["open_fraction"])
    extent = _xyz(marker["extent"])
    support = max(surface, marker["center"]["z"] - extent[2])
    # Sample no coarser than the graph's orientation tolerance, including the
    # exact signed endpoint. Never adjust the TCP, stroke or reviewed limits.
    for angle in np.linspace(0., limit, int(np.ceil(abs(limit) / .01)) + 1):
        cancelled()
        pitch = Rotation.from_rotvec([0., angle, 0.])
        matrix = (grasp * pitch).as_matrix()
        if not _centered_span(reference, matrix, axes, extent, setup["grasp_offset_m"][2], fractions):
            continue
        if not _clears_plane(reference, target[2] - support, matrix[2], fractions):
            raise InputRejected("The tilted gripper could intersect the pickup support")
        # Right-compose both frames so the relative rotation of the held pen
        # remains exactly the reviewed yaw and placement roll.
        for key, frame in (("tool_orientation", grasp), ("placement_tool_orientation", release)):
            setup[key] = dict(zip("xyzw", (frame * pitch).as_quat().tolist(), strict=True))
        return float(angle)
    raise InputRejected("Neither straight nor reviewed tilted pads reach the marker center")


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
    # Apply the actual release offset and wrist rotation to the observed marker.
    # Merely fitting it at the center can miss an overhang at the chosen edge.
    surface = Rotation.from_quat([keyboard["orientation"][k] for k in "xyzw"]).as_matrix()
    release = Rotation.from_quat([setup["placement_tool_orientation"][k] for k in "xyzw"]).as_matrix()
    placed = surface.T @ release @ rotation.T
    local = surface.T @ np.asarray(setup["release_offset_m"]) - placed @ np.asarray(setup["grasp_offset_m"])
    marker_axes = Rotation.from_quat([marker["orientation"][k] for k in "xyzw"]).as_matrix()
    footprint = np.abs(placed @ marker_axes) @ _xyz(marker["extent"])
    room = np.asarray(keyboard["half_extents_m"]) - np.abs(local[:2]) - footprint[:2]
    if np.min(room) < setup["minimum_margin_m"]:
        raise InputRejected("The projected release would overhang the keyboard margin")
    if local[2] <= footprint[2]:
        raise InputRejected("The projected marker would intersect the keyboard before release")

    # Check the full nominal gripper at both ends of the linear opening in
    # the measured keyboard frame. Include the pose planner's endpoint errors.
    reference = reference_for_model(control.ik, control.robot_id)
    normal = surface[:, 2]
    if not _clears_plane(reference, normal @ setup["release_offset_m"], normal @ release,
                         (setup["closed_fraction"], setup["open_fraction"])):
        raise InputRejected("The gripper could intersect the keyboard while opening")
    return targets


def check_marker_route(control, state, setup, targets, cancelled):
    """Check nominal IK along the route before any packet, using the current measured seed.

    This operates on model poses only. No predicted feedback is sent to the bridge.
    The actual motion still requires fresh lease feedback and canonical packet validation.
    """
    index = ARMS.index(setup["arm"])
    seed, _, _ = control.observe(state)
    q = seed.copy()
    ik = control.ik
    try:
        for stage in ("approach", "grasp", "lift", "release", "withdraw"):
            field = "placement_tool_orientation" if stage in ("release", "withdraw") else "tool_orientation"
            goal = Rotation.from_quat([setup[field][k] for k in "xyzw"])
            destination = targets[stage] + control.bases[index]
            # Follow the graph's independent translation and rotation budgets.
            for _ in range(16):
                cancelled()
                poses = list(ik._poses())
                origin, matrix = poses[index]
                start = Rotation.from_matrix(matrix)
                delta = destination - origin
                turn = (goal * start.inv()).as_rotvec()
                distance, angle = np.linalg.norm(delta), np.linalg.norm(turn)
                if distance <= .002 and angle <= .01:
                    break
                delta *= min(1., .1 / max(1e-12, distance))
                turn *= min(1., .5 / max(1e-12, angle))
                count = max(1, int(np.ceil(np.linalg.norm(delta) / .005)),
                            int(np.ceil(np.linalg.norm(turn) / .025)))
                for n in range(1, count + 1):
                    cancelled()
                    t = n / count
                    poses[index] = (origin + t * delta, (Rotation.from_rotvec(t * turn) * start).as_matrix())
                    try:
                        q = ik._solve(q, tuple(poses))
                    except RuntimeError as exc:
                        raise InputRejected(f"Cannot plan the {stage} path within YAM limits") from exc
            else:
                raise InputRejected(f"Cannot finish the {stage} path within the planning budget")
    finally:
        ik._forward(seed)


def _pad_midpoint_limits(control):
    """An optimistic limit for a centered pinch, independent of wrist direction.

    At a shared opening fraction, the midpoints of any two opposing pad points
    form a box. Its farthest corner bounds the vertical projection under every
    rotation. The norm is convex along the slide, so check both stroke ends.
    """
    ref = reference_for_model(control.ik, control.robot_id)
    if not ref.get("available"):
        raise InputRejected("No matching nominal gripper geometry for this station")
    mid = np.mean(ref["closed_pad_bounds_tool_m"], axis=0)
    travel = np.mean(ref["pad_opening_axes_tool"], axis=0) * ref["per_jaw_travel_m"]
    corners = np.array([np.abs(mid + travel * f).max(axis=0) for f in (0., 1.)])
    radius = np.linalg.norm(corners, axis=1).max()
    # Also bound the actual pitch search. Permit the full initial 0.01 rad
    # alignment tolerance, then reserve at least its 2 mm translation error.
    horizontal = np.linalg.norm(corners[:, :2], axis=1)
    vertical = corners[:, 2]
    tilt = np.minimum(np.arctan2(horizontal, vertical), MAX_PICKUP_PITCH_RAD + .01)
    projected = horizontal * np.sin(tilt) + vertical * np.cos(tilt)
    return float(radius), float(projected.max() - .002)


def describe_reach(arms):
    """Explain only constraints measured on the same arm in one overhead frame."""
    candidates = [(side, arm) for side, arm in arms.items() if arm["centers_in_xy_bounds"]]
    if not candidates:
        return "horizontal_bounds", "Neither arm covers both centers horizontally."
    side, best = min(candidates, key=lambda item: item[1]["pitch_center_floor_m"] - item[1]["marker_center_m"]["z"])
    floor = 1000 * best["vertical_pad_floor_m"]
    center = 1000 * best["marker_center_m"]["z"]
    limit = 1000 * best["pad_midpoint_floor_m"]
    pitch_floor = 1000 * best["pitch_center_floor_m"]
    if center < pitch_floor:
        who = "Neither arm can" if len(candidates) == 2 else f"The {side} arm cannot"
        return "below_center_reach", (
            f"{who} reach the estimated center at {center:.1f} mm above the arm base. "
            f"Straight-down pads stop at {floor:.1f} mm. The tilt planner needs at least "
            f"{pitch_floor:.1f} mm, a gap of {pitch_floor - center:.1f} mm. "
            f"The ideal two-pad limit at any angle is {limit:.1f} mm. "
            "Check camera alignment or raise the marker on a stable support."
        )
    if center < floor:
        return "tilted_grasp_review", (
            f"The marker center is {floor - center:.1f} mm below straight-down reach on the {side} arm. "
            "A tilted pickup needs verified calibration, a reviewed tilt range and clearance checks."
        )
    return "missing_grasp", (
        f"The {side} arm passes the center height and horizontal checks. "
        "Physical pickup still needs verified calibration and a bound grasp plan."
    )


def inspect_marker_scene(control, snapshot, calibration_id):
    """One paired frame, both bases. Screen nominal reach without planning motion."""
    if (snapshot.metadata["robot_id"] != control.robot_id or snapshot.metadata["camera"] != "top"
            or snapshot.metadata["calibration_id"] != calibration_id):
        raise ValueError("Camera frame does not match the configured station")
    require_depth_age(snapshot.age())
    radius, pitched = _pad_midpoint_limits(control)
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
            "pad_midpoint_floor_m": float(lower[2] - radius),
            "pitch_center_floor_m": float(lower[2] - pitched),
            "below_center_reach": bool(marker["center"]["z"] < lower[2] - pitched),
            "centers_in_xy_bounds": bool(np.all((centers_xy >= lower[:2]) & (centers_xy <= upper[:2]))),
        }
    require_depth_age(snapshot.age())
    reason, detail = describe_reach(arms)
    return {"reach_check": {"reason": reason, "detail": detail},
            "captured_at": snapshot.metadata["captured_at"], "robot_id": control.robot_id,
            "calibration_id": calibration_id, "arms": arms,
            "calibration_status": snapshot.calibration["quality"].get("status"),
            "scope": "nominal_pad_reach_only"}
