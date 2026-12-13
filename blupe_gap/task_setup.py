"""Read operator-reviewed pick-and-place measurements in one YAM arm base."""

import hashlib
import json
import math
from pathlib import Path
from typing import Literal, TypedDict

from gap_core.types import OrientedBoundingBox, Quaternion, Vec3
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.roboharness_control import ARMS, fields, number, vector


class PlacementSurface(TypedDict):
    center: Vec3
    half_extents_m: list[float]
    orientation: Quaternion
    contact_tolerance_m: float


OVERHEAD_KEYBOARD = "overhead_keyboard"
MAX_PICKUP_PITCH_RAD = .5


class _PickAndPlaceSetup(TypedDict):
    robot_id: str
    calibration_id: str
    arm: str
    object_name: str
    approach_offset_m: list[float]
    grasp_offset_m: list[float]
    lift_offset_m: list[float]
    tool_orientation: Quaternion
    closed_fraction: float
    minimum_lift_m: float
    maximum_tracking_error_m: float
    maximum_grasp_hand_distance_m: float
    maximum_closed_fraction: float
    release_offset_m: list[float]
    withdraw_offset_m: list[float]
    open_fraction: float
    minimum_margin_m: float
    minimum_open_fraction: float
    minimum_placement_hand_distance_m: float


class BoxTaskSetup(_PickAndPlaceSetup):
    box_interior: OrientedBoundingBox


class SurfaceTaskSetup(_PickAndPlaceSetup):
    placement_surface: PlacementSurface


class CameraSurfaceTaskSetup(_PickAndPlaceSetup):
    placement_surface: Literal["overhead_keyboard"]


class RolledKeyboardSetup(CameraSurfaceTaskSetup):
    placement_roll_rad: float


class PitchedKeyboardSetup(RolledKeyboardSetup):
    pickup_pitch_limit_rad: float
    pickup_surface_max_z_m: float


TaskSetup = BoxTaskSetup | SurfaceTaskSetup | CameraSurfaceTaskSetup | RolledKeyboardSetup | PitchedKeyboardSetup


def _setup_fields(setup):
    if (isinstance(setup, dict) and setup.get("placement_surface") == OVERHEAD_KEYBOARD
            and "placement_roll_rad" in setup):
        if "pickup_pitch_limit_rad" in setup:
            return PitchedKeyboardSetup.__annotations__
        return RolledKeyboardSetup.__annotations__
    kind = SurfaceTaskSetup if isinstance(setup, dict) and "placement_surface" in setup else BoxTaskSetup
    return kind.__annotations__


def _quaternion(value: Quaternion, label: str) -> None:
    fields(value, "wxyz")
    components = [number(value[axis], label, -1, 1) for axis in "wxyz"]
    if not math.isclose(math.hypot(*components), 1, rel_tol=0, abs_tol=1e-5):
        raise ValueError(f"{label} must be a unit quaternion")


def validate_task_setup(setup: TaskSetup, *, robot_id: str, calibration_id: str) -> None:
    fields(setup, _setup_fields(setup))
    for key in ("robot_id", "calibration_id", "object_name"):
        value = setup[key]
        if not isinstance(value, str) or not value or value.strip() != value:
            raise ValueError(f"Task setup {key} must be a nonempty string without surrounding whitespace")
    if (setup["robot_id"] != robot_id or setup["calibration_id"] != calibration_id
            or workspace_for_robot(robot_id) is None or setup["arm"] not in ARMS):
        raise ValueError("Task setup must match the configured station, calibration and one supported arm")
    for key in ("approach_offset_m", "grasp_offset_m", "lift_offset_m", "release_offset_m",
                "withdraw_offset_m"):
        vector(setup[key], 3, key)
    _quaternion(setup["tool_orientation"], "tool_orientation")

    smallest_extent = None
    if setup.get("placement_surface") == OVERHEAD_KEYBOARD:
        # The run checks the measured extent before enabling the approach.
        if "placement_roll_rad" in setup:
            number(setup["placement_roll_rad"], "placement_roll_rad", -.5, .5)
        if "pickup_pitch_limit_rad" in setup:
            number(setup["pickup_pitch_limit_rad"], "pickup_pitch_limit_rad",
                   -MAX_PICKUP_PITCH_RAD, MAX_PICKUP_PITCH_RAD)
            number(setup["pickup_surface_max_z_m"], "pickup_surface_max_z_m")
            if any(setup["grasp_offset_m"][:2]):
                raise ValueError("Pitch search requires a centered pickup in XY")
    elif "placement_surface" in setup:
        surface = setup["placement_surface"]
        fields(surface, PlacementSurface.__annotations__)
        fields(surface["center"], "xyz")
        for axis in "xyz":
            number(surface["center"][axis], "placement surface center")
        _quaternion(surface["orientation"], "placement surface orientation")
        x, y = surface["orientation"]["x"], surface["orientation"]["y"]
        if 1 - 2 * (x * x + y * y) <= 0:
            raise ValueError("Placement surface normal must point upward in the arm base")
        if number(surface["contact_tolerance_m"], "surface contact tolerance") <= 0:
            raise ValueError("Surface contact tolerance must be positive")
        smallest_extent = float(min(vector(surface["half_extents_m"], 2, "surface half-extents")))
    else:
        interior = setup["box_interior"]
        fields(interior, ("center", "extent", "orientation"))
        for key in ("center", "extent"):
            fields(interior[key], "xyz")
        for axis in "xyz":
            number(interior["center"][axis], "box interior center")
        _quaternion(interior["orientation"], "box interior orientation")
        smallest_extent = min(number(interior["extent"][axis], "box interior half-extent") for axis in "xyz")
    margin = number(setup["minimum_margin_m"], "minimum_margin_m", 0)
    if smallest_extent is not None and margin >= smallest_extent:
        raise ValueError("Placement margin must be smaller than every reviewed target half-extent")

    for key in ("minimum_lift_m", "maximum_grasp_hand_distance_m", "minimum_placement_hand_distance_m"):
        if number(setup[key], key) <= 0:
            raise ValueError(f"{key} must be positive")
    number(setup["maximum_tracking_error_m"], "maximum_tracking_error_m", 0)
    closed = number(setup["closed_fraction"], "closed_fraction", 0, 1)
    closed_limit = number(setup["maximum_closed_fraction"], "maximum_closed_fraction", 0, 1)
    opened = number(setup["open_fraction"], "open_fraction", 0, 1)
    open_limit = number(setup["minimum_open_fraction"], "minimum_open_fraction", 0, 1)
    if not closed <= closed_limit < open_limit <= opened:
        raise ValueError("Gripper settings need consistent closed and open verification thresholds")


def load_task_setup(path: Path) -> TaskSetup:
    setup = json.loads(path.read_text(encoding="utf-8"))
    fields(setup, _setup_fields(setup))
    validate_task_setup(setup, robot_id=setup["robot_id"], calibration_id=setup["calibration_id"])
    return setup


def task_setup_snapshot(setup: TaskSetup) -> tuple[bytes, str]:
    artifact = (json.dumps(setup, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    return artifact, hashlib.sha256(artifact).hexdigest()
