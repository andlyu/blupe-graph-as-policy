"""Bridge upstream GaP tools to one already-admitted BluPe runner lease."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib
from pathlib import Path
from queue import Empty
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace
from typing import TypedDict
from urllib.error import HTTPError
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from gap_core.errors import PipelineError
from gap_core.tools import ToolRegistry
from gap_core.tools.schema import extract_schema
from gap_core.types import OrientedBoundingBox, Quaternion, Vec3
from remote_yam.api_depth import ApiDepth, depth_robot_stopped, require_depth_age
from remote_yam.api_depth_set import ApiDepthSet
from remote_yam.cameras import CameraUnavailable
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.mujoco_ik import ROBOT_SHA256
from remote_yam.program_packet_bridge import ProgramPacketBridge
from remote_yam.providers import PolicyComplete
from remote_yam.roboharness_control import ARMS, InputRejected, RoboHarnessControl, fields, number, vector
from remote_yam.session import SessionAPIError

from . import APPROACH, PROVIDER
from .keyboard_rgbd import KeyboardNotFound, measure_keyboard_surface
from .marker_reach import check_marker_route, check_marker_targets, resolve_pickup_pitch
from .marker_rgbd import MARKER_NAMES, MARKER_RGBD, MarkerNotFound, locate_green_marker
from .reference_perception import ReferencePerception, ReferencePerceptionUnavailable, reference_camera
from .task_setup import (
    OVERHEAD_KEYBOARD, BoxTaskSetup, PlacementSurface, SurfaceTaskSetup, TaskSetup,
    task_setup_snapshot, validate_task_setup,
)
from .workflow import execute_workflow, prepare_workflow


class Pose(TypedDict):
    position_m: list[float]
    rotation_matrix: list[list[float]]
    gripper: float


class YAMState(TypedDict):
    left: Pose
    right: Pose
    step_id: int


class OverheadFrame(TypedDict):
    frame_id: str
    captured_at: float
    calibration_id: str
    width: int
    height: int


class SurfacePoint(TypedDict):
    point_base_m: list[float]
    optical_z_m: float
    patch_spread_m: float
    valid_samples: int


class LocatedObject(TypedDict):
    detection_id: str
    obb: OrientedBoundingBox
    captured_at: float
    arm: str


class PoseStep(TypedDict):
    delta_m: list[float]
    rotation_vector_rad: list[float]
    position_error_m: float
    orientation_error_rad: float
    at_target: bool


class GraspEvidence(TypedDict):
    route: str
    verified: bool
    object_lift_m: float
    hand_lift_m: float
    tracking_error_m: float
    hand_distance_m: float
    gripper_fraction: float


class PlacementEvidence(TypedDict):
    route: str
    verified: bool
    interior_margin_m: float
    hand_distance_m: float
    gripper_fraction: float


class SurfacePlacementEvidence(TypedDict):
    route: str
    verified: bool
    footprint_margin_m: float
    bottom_height_m: float
    hand_distance_m: float
    gripper_fraction: float


class ResolvedSurfaceSetup(SurfaceTaskSetup):
    placement_tool_orientation: Quaternion


@dataclass(frozen=True)
class ObjectObservation:
    arm: str
    object_name: str
    frame_id: str
    step_id: int
    captured_at: float
    obb: OrientedBoundingBox
    pose: Pose


def _xyz(values: Vec3, label: str) -> np.ndarray:
    fields(values, "xyz")
    return vector([values[axis] for axis in "xyz"], 3, label)


def _placement_rotation(orientation: Quaternion) -> np.ndarray:
    fields(orientation, "wxyz")
    quat = vector([orientation[axis] for axis in "xyzw"], 4, "placement orientation")
    if not np.isclose(float(np.hypot.reduce(quat)), 1, rtol=0, atol=1e-5):
        raise InputRejected("Expected a unit quaternion for placement orientation; no motion sent")
    return Rotation.from_quat(quat).as_matrix()


def _placement_geometry(obb: OrientedBoundingBox, center: Vec3, orientation: Quaternion):
    relative_rotation = _placement_rotation(orientation).T
    object_center = _xyz(obb["center"], "released object center")
    local_center = relative_rotation @ (object_center - _xyz(center, "placement target center"))
    # Project the observed envelope onto the axes of the reviewed target.
    observed_extent = _xyz(obb["extent"], "released object half-extents")
    envelope = np.abs(relative_rotation @ _placement_rotation(obb["orientation"])) @ observed_extent
    return object_center, local_center, envelope


def _keyboard_placement_orientation(marker: OrientedBoundingBox, surface: PlacementSurface,
                                    grasp_orientation: Quaternion, margin: float, roll: float = 0.) -> Quaternion:
    marker_rotation = _placement_rotation(marker["orientation"])
    surface_rotation = _placement_rotation(surface["orientation"])
    marker_axis, surface_axis = marker_rotation[:2, 0], surface_rotation[:2, 0]
    cross = marker_axis[0] * surface_axis[1] - marker_axis[1] * surface_axis[0]
    angle = np.arctan2(cross, marker_axis @ surface_axis)
    # Either end of the marker can point along the keyboard. Use the closer yaw.
    yaw = (angle + np.pi / 2) % np.pi - np.pi / 2
    turning = Rotation.from_rotvec([0., 0., yaw])
    extent = _xyz(marker["extent"], "marker half-extents")
    envelope = np.abs(surface_rotation.T @ turning.as_matrix() @ marker_rotation) @ extent
    if np.any(np.asarray(surface["half_extents_m"]) - envelope[:2] < margin):
        raise RunEnded("The observed marker footprint does not fit the keyboard patch")
    tool = turning * Rotation.from_matrix(_placement_rotation(grasp_orientation))
    if roll:
        # The reviewed roll is about the tool's long contact axis. Applying it
        # when the marker is crosswise would tip one end into the keyboard.
        if abs(tool.as_matrix()[:, 0] @ turning.apply(marker_rotation[:, 0])) < np.cos(.01):
            raise RunEnded("The observed marker is misaligned with the reviewed placement roll")
        tool = tool * Rotation.from_rotvec([roll, 0., 0.])
    return dict(zip("xyzw", tool.as_quat().tolist(), strict=True))


class RunEnded(RuntimeError):
    # GaP preserves terminal exceptions through its tool wrapper and skips
    # subgraph recovery when the run is no longer authorized or available.
    terminal = True


def station_control(robot_id: str, report: dict, expected_calibration_id: str):
    profile = workspace_for_robot(robot_id)
    if profile is None:
        raise ValueError("Choose a registered six-joint YAM station")
    profile.validate_report(report)
    if not expected_calibration_id or report.get("calibration_id") != expected_calibration_id:
        raise ValueError("The station calibration ID differs from the installed configuration")
    if (report.get("measurement_scope") == "camera_optical_only"
            or report.get("quality", {}).get("failures")):
        raise ValueError("Station calibration is unavailable for physical control")
    native = report.get("native_joint_calibration")
    corrected = report.get("model_joint_calibration")
    if profile.joint_offsets_rad is None:
        if (corrected is not None or not native
                or native.get("additional_offsets_rad") != {"left": [0] * 6, "right": [0] * 6}
                or report.get("kinematics", {}).get("robot_model_sha256") != ROBOT_SHA256
                or report.get("base_geometry", {}).get("spacing_m") != .50):
            raise ValueError("Expected the native calibrated YAM encoder convention")
    elif not corrected or report.get("base_geometry", {}).get("spacing_m") != profile.guard_base_spacing_m:
        raise ValueError("Expected the registered corrected YAM encoder convention")
    return RoboHarnessControl(robot_id, joint_offsets_rad=profile.joint_offsets_rad)


class GraphAsPolicy(ProgramPacketBridge):
    provider_name = PROVIDER
    model = APPROACH
    supports_runtime_steering = False
    supports_workspace_replanning = False
    trajectory_cadence_hz = 10

    def __init__(self, *, workflow_path: Path, recording_root: Path,
                 robot_id: str, calibration_report: dict, calibration_id: str,
                 underlying_models: dict | None = None, overhead: ApiDepth | None = None,
                 reference_perception: ReferencePerception | None = None, task_setup: TaskSetup | None = None,
                 perception_mode: str | None = None):
        self._init_packet_bridge()
        self._stop = Event()
        self._finished = Event()
        self._worker_error = None
        self._identity = None
        self._observation = None
        self._settled_observation = None
        self._overhead = overhead
        self._reference_perception = reference_perception
        self._marker_rgbd = perception_mode == MARKER_RGBD
        if self._marker_rgbd and reference_perception is not None:
            raise ValueError("Select one perception method for the marker workflow")
        self._overhead_frame = None
        self._located: dict[str, ObjectObservation] = {}
        self._verified_grasps: dict[str, str] = {}
        self._placement_verified_step: int | None = None
        self._stage = "waiting_for_home"
        self._control = station_control(robot_id, calibration_report, calibration_id)
        self._calibration_id = calibration_id
        self._task_setup = deepcopy(task_setup)
        self._observed_surface: PlacementSurface | None = None
        self._task_setup_sha256 = None
        if self._task_setup is not None:
            validate_task_setup(self._task_setup, robot_id=robot_id, calibration_id=calibration_id)
            if self._task_setup.get("placement_surface") == OVERHEAD_KEYBOARD and not self._marker_rgbd:
                raise ValueError("Camera-derived keyboard setup needs green-marker RGB-D")
        self._underlying_models = deepcopy(underlying_models or {})
        self.runner_name = None
        self.execution_mode = None
        self.cancelled = lambda: False
        self.refresh_observation = None
        self.interaction_sink = None
        self.home_feedback_sink = None
        self._recordings = Path(recording_root) / f"gap-{uuid4().hex}"
        if overhead is not None:
            if overhead.robot_id != robot_id or overhead.camera != "top":
                raise ValueError("Expected the configured station's overhead RGB-D camera")
            self._overhead_calibration = deepcopy(calibration_report)
        self.registry = yam_tools(
            self, overhead=overhead is not None, reference=reference_perception is not None or self._marker_rgbd,
            task_setup=self._task_setup is not None,
            surface_setup=self._task_setup is not None and "placement_surface" in self._task_setup,
        )
        if workflow_path.name != "workflow.json":
            raise ValueError("A GaP artifact must be named workflow.json")
        artifact = workflow_path.read_bytes()
        snapshot = self._recordings / "input" / "workflow.json"
        snapshot.parent.mkdir(parents=True, mode=0o700)
        snapshot.write_bytes(artifact)
        if self._task_setup is not None:
            task_artifact, self._task_setup_sha256 = task_setup_snapshot(self._task_setup)
        self._workflow = prepare_workflow(snapshot, self.registry, task_setup_sha256=self._task_setup_sha256)
        if self._task_setup is not None:
            snapshot.with_name("task-setup.json").write_bytes(task_artifact)
        self._workflow_sha256 = hashlib.sha256(artifact).hexdigest()

    def _report(self, stage, message, **details):
        self._stage = stage
        if self.interaction_sink is not None:
            self.interaction_sink("gap_progress", message, stage=stage, **details)

    def public_config(self):
        return {
            "provider": self.provider_name,
            "model": self.model,
            "display_name": self.model,
            "recording_path": str(self._recordings),
            "execution": "physical",
            "calibration_id": self._calibration_id,
            "workflow_sha256": self._workflow_sha256,
            **({"task_setup_sha256": self._task_setup_sha256} if self._task_setup_sha256 else {}),
            "underlying_models": deepcopy(self._underlying_models),
            "runner_name": self.runner_name,
            "execution_mode": self.execution_mode,
            "graph_stage": self._stage,
        }

    def _check_cancelled(self):
        try:
            super()._check_cancelled()
        except RuntimeError as exc:
            raise RunEnded(str(exc)) from exc
        if self._stop.is_set():
            raise RunEnded("Graph-as-Policy stopped")

    def request_stop(self):
        self._stop.set()

    close_transport = request_stop

    @staticmethod
    def _lease(observation):
        return observation.get("episode_id"), observation.get("lease_id")

    def _fresh_state(self):
        self._check_cancelled()
        if self._observation is None:
            raise RuntimeError("Wait for admitted, settled YAM feedback")
        try:
            fresh = self.refresh_observation() if self.refresh_observation else self._observation
        except SessionAPIError as exc:
            if exc.status in (401, 403):
                raise RunEnded(str(exc)) from exc
            raise
        except RuntimeError as exc:
            # The native refresh callback raises when the live session,
            # readiness or cursor no longer matches the active run.
            raise RunEnded(str(exc)) from exc
        if self._lease(fresh) != self._identity or fresh.get("step_id") != self._observation["step_id"]:
            raise RunEnded("YAM feedback changed lease or command cursor")
        self._control.observe(fresh)
        self._observation = deepcopy(fresh)
        return self._observation

    def _state(self, observation):
        return {**self._control.pose_summary(observation), "step_id": observation["step_id"]}

    def read_state(self) -> YAMState:
        return self._state(self._fresh_state())

    def read_task_setup(self) -> BoxTaskSetup:
        self._check_cancelled()
        if self._task_setup is None or "box_interior" not in self._task_setup:
            raise ValueError("Configure reviewed box measurements before starting the workflow")
        return deepcopy(self._task_setup)

    def read_surface_setup(self, frame_id: str | None = None) -> ResolvedSurfaceSetup:
        self._check_cancelled()
        if self._task_setup is None or "placement_surface" not in self._task_setup:
            raise ValueError("Configure a reviewed placement surface before starting the workflow")
        setup = deepcopy(self._task_setup)
        setup["placement_tool_orientation"] = setup["tool_orientation"]
        if setup["placement_surface"] == OVERHEAD_KEYBOARD:
            if frame_id is None:
                frame_id = self.capture_overhead_rgbd()["frame_id"]
            snapshot = self._overhead_snapshot(frame_id)
            try:
                measured = measure_keyboard_surface(snapshot, setup["arm"])
                marker = locate_green_marker(snapshot, setup["arm"])
            except (MarkerNotFound, KeyboardNotFound) as exc:
                raise RunEnded(str(exc)) from exc
            setup["placement_tool_orientation"] = _keyboard_placement_orientation(
                marker, measured, setup["tool_orientation"], setup["minimum_margin_m"],
                setup.pop("placement_roll_rad", 0.),
            )
            try:
                if "pickup_pitch_limit_rad" in setup:
                    angle = resolve_pickup_pitch(self._control, setup, marker, self._check_cancelled)
                    self._report("executing_workflow", "Selected pickup pitch from the reviewed range.",
                                 pickup_pitch_rad=angle)
                targets = check_marker_targets(self._control, setup, marker, measured)
                # _overhead_snapshot just reconciled the measured state and frame.
                check_marker_route(self._control, self._observation, setup, targets, self._check_cancelled)
                require_depth_age(snapshot.age())
            except InputRejected as exc:
                self._report("local_validation", str(exc), dispatched=False)
                raise RunEnded(f"{exc}. No motion sent.") from exc
            self._observed_surface = deepcopy(measured)
            setup["placement_surface"] = measured
            self._report("executing_workflow", "Measured the keyboard landing area from overhead RGB-D.",
                         captured_at=snapshot.metadata["captured_at"], frame_id=frame_id, placement_surface=measured)
        return setup

    def plan_pose_step(self, arm: str, target_position_m: Vec3, offset_m: list[float] | None = None,
                       target_orientation: Quaternion | None = None) -> PoseStep:
        if arm not in ARMS:
            raise InputRejected("Choose left or right arm; no motion sent")
        target = _xyz(target_position_m, "target_position_m")
        if offset_m is not None:
            with np.errstate(over="ignore"):
                target += vector(offset_m, 3, "offset_m")
        lower, upper = self._control.bounds[ARMS.index(arm)]
        if not np.all(np.isfinite(target)) or np.any(target < lower) or np.any(target > upper):
            raise InputRejected("Requested end-effector target is outside the existing YAM workspace; no motion sent")

        observation = self._fresh_state()
        if not depth_robot_stopped(observation):
            raise RuntimeError("Pose planning requires settled hardware")
        current = self._state(observation)[arm]
        delta = target - current["position_m"]
        rotation = np.zeros(3)
        if target_orientation is not None:
            fields(target_orientation, "wxyz")
            quat = vector([target_orientation[axis] for axis in "xyzw"], 4, "target_orientation")
            if not np.isclose(float(np.hypot.reduce(quat)), 1, rtol=0, atol=1e-5):
                raise InputRejected("Expected a unit quaternion for target_orientation; no motion sent")
            goal = Rotation.from_quat(quat).as_matrix()
            rotation = Rotation.from_matrix(goal @ np.array(current["rotation_matrix"]).T).as_rotvec()

        distance = float(np.linalg.norm(delta))
        angle = float(np.linalg.norm(rotation))
        # Leave rounding room at the exact limits of the native packet builder.
        if distance >= .10:
            delta *= (.10 - 1e-12) / distance
        if angle >= .50:
            rotation *= (.50 - 1e-12) / angle
        return {
            "delta_m": delta.tolist(), "rotation_vector_rad": rotation.tolist(),
            "position_error_m": distance, "orientation_error_rad": angle,
            "at_target": distance <= .002 and angle <= .01,
        }

    def _require_stationary(self):
        observation = self._fresh_state()
        if not depth_robot_stopped(observation):
            raise RuntimeError("Overhead RGB-D requires settled hardware")
        return observation

    def capture_overhead_rgbd(self) -> OverheadFrame:
        self._overhead_frame = None
        self._require_stationary()
        if not depth_robot_stopped(self._settled_observation):
            raise RuntimeError("Overhead RGB-D requires a correlated settled Home or motion result")
        self._report("capturing_observation", "Reading fresh overhead RGB-D.")
        deadline = monotonic() + 2
        while True:
            try:
                snapshot = self._overhead.capture(
                    report=self._overhead_calibration,
                    cancelled=lambda: self._stop.is_set() or self.cancelled(),
                )
            except RuntimeError as exc:
                self._check_cancelled()
                cause = exc.__cause__
                if isinstance(cause, HTTPError) and cause.code in (401, 403):
                    raise RunEnded(f"Overhead RGB-D access denied (HTTP {cause.code})") from exc
                raise
            self._require_stationary()
            try:
                ApiDepthSet.require_post_settle({"top": snapshot}, self._settled_observation)
            except CameraUnavailable:
                if monotonic() >= deadline:
                    raise
                self._stop.wait(.05)
                continue
            require_depth_age(snapshot.age())
            break
        frame_id = uuid4().hex
        self._overhead_frame = (frame_id, snapshot)
        height, width = snapshot.depth.shape
        frame = {
            "frame_id": frame_id, "captured_at": snapshot.metadata["captured_at"],
            "calibration_id": self._calibration_id, "width": width, "height": height,
        }
        self._report("executing_workflow", "Captured fresh paired overhead RGB-D.", **frame)
        return frame

    def _overhead_snapshot(self, frame_id):
        if self._overhead_frame is None or self._overhead_frame[0] != frame_id:
            raise ValueError("Capture a current overhead RGB-D frame before using it")
        snapshot = self._overhead_frame[1]
        try:
            self._require_stationary()
            require_depth_age(snapshot.age())
        except Exception:
            self._overhead_frame = None
            raise
        return snapshot

    def project_overhead_pixel(self, frame_id: str, u: int, v: int, arm: str) -> SurfacePoint:
        surface = self._overhead_snapshot(frame_id).measure(u, v, arm=arm)
        return {key: surface[key] for key in SurfacePoint.__annotations__}

    def locate_overhead_object(self, frame_id: str, arm: str, object_name: str) -> LocatedObject:
        snapshot = self._overhead_snapshot(frame_id)
        self._report("perceiving_object", "Locating the requested object in calibrated overhead RGB-D.")
        try:
            if self._marker_rgbd:
                if object_name.strip().lower() not in MARKER_NAMES:
                    raise MarkerNotFound("This RGB-D detector is configured for the green marker")
                obb = locate_green_marker(snapshot, arm)
            else:
                obb = self._reference_perception.locate(reference_camera(snapshot, arm), object_name)
        except (ReferencePerceptionUnavailable, MarkerNotFound) as exc:
            self._check_cancelled()
            raise RunEnded(str(exc)) from exc
        observation = self._require_stationary()
        detection_id = uuid4().hex
        captured_at = snapshot.metadata["captured_at"]
        self._located[detection_id] = ObjectObservation(
            arm, object_name.strip(), frame_id, observation["step_id"], captured_at,
            deepcopy(obb), self._state(observation)[arm],
        )
        self._report("executing_workflow", "Perception returned a calibrated object box.")
        return {"detection_id": detection_id, "obb": obb, "arm": arm, "captured_at": captured_at}

    def _evidence_pair(self, prior_id: str, current_id: str) -> tuple[ObjectObservation, ObjectObservation]:
        prior, current = self._located.get(prior_id), self._located.get(current_id)
        if (prior is None or current is None or prior.arm != current.arm
                or prior.object_name != current.object_name):
            raise InputRejected("Evidence needs matched detections of the same object and arm")
        if prior.step_id >= current.step_id or prior.captured_at >= current.captured_at:
            raise InputRejected("Evidence needs a new detection after a settled movement")
        observation = self._require_stationary()
        if (self._overhead_frame is None or self._overhead_frame[0] != current.frame_id
                or observation["step_id"] != current.step_id):
            raise InputRejected("Evidence needs the current post-motion detection")
        return prior, current

    def verify_grasp(self, before_detection_id: str, lifted_detection_id: str, minimum_lift_m: float,
                     maximum_tracking_error_m: float, maximum_hand_distance_m: float,
                     maximum_closed_fraction: float) -> GraspEvidence:
        before, lifted = self._evidence_pair(before_detection_id, lifted_detection_id)
        minimum_lift = number(minimum_lift_m, "minimum_lift_m", np.finfo(float).tiny)
        maximum_error = number(maximum_tracking_error_m, "maximum_tracking_error_m", 0)
        maximum_distance = number(maximum_hand_distance_m, "maximum_hand_distance_m", np.finfo(float).tiny)
        closed_limit = number(maximum_closed_fraction, "maximum_closed_fraction", 0, 1)
        setup = self._task_setup
        if setup is not None and (
            lifted.arm != setup["arm"] or lifted.object_name != setup["object_name"]
            or minimum_lift != setup["minimum_lift_m"]
            or maximum_error != setup["maximum_tracking_error_m"]
            or maximum_distance != setup["maximum_grasp_hand_distance_m"]
            or closed_limit != setup["maximum_closed_fraction"]
        ):
            raise InputRejected("Grasp evidence must use the reviewed task object, arm and tolerances")
        center = _xyz(lifted.obb["center"], "lifted object center")
        object_motion = center - _xyz(before.obb["center"], "original object center")
        hand = np.asarray(lifted.pose["position_m"])
        hand_motion = hand - before.pose["position_m"]
        tracking_error = float(np.linalg.norm(object_motion - hand_motion))
        hand_distance = float(np.linalg.norm(center - hand))
        gripper = lifted.pose["gripper"]
        verified = bool(gripper < before.pose["gripper"] and gripper <= closed_limit
                        and object_motion[2] >= minimum_lift and hand_motion[2] >= minimum_lift
                        and tracking_error <= maximum_error and hand_distance <= maximum_distance)
        self._verified_grasps.pop(lifted.arm, None)
        if verified:
            self._verified_grasps[lifted.arm] = lifted_detection_id
        return {
            "route": "verified" if verified else "not_verified", "verified": verified,
            "object_lift_m": float(object_motion[2]), "hand_lift_m": float(hand_motion[2]),
            "tracking_error_m": tracking_error, "hand_distance_m": hand_distance,
            "gripper_fraction": gripper,
        }

    def _placement_pair(self, grasp_detection_id: str, released_detection_id: str):
        self._placement_verified_step = None
        grasp, released = self._evidence_pair(grasp_detection_id, released_detection_id)
        if self._verified_grasps.get(grasp.arm) != grasp_detection_id:
            raise InputRejected("Placement evidence needs a verified grasp from this run")
        return grasp, released

    @staticmethod
    def _release_evidence(grasp, released, object_center, open_required, distance_required):
        hand_distance = float(np.linalg.norm(object_center - released.pose["position_m"]))
        gripper = released.pose["gripper"]
        released_from_hand = (gripper > grasp.pose["gripper"] and gripper >= open_required
                              and hand_distance >= distance_required)
        return released_from_hand, hand_distance, gripper

    def verify_placement(self, grasp_detection_id: str, released_detection_id: str,
                         box_interior: OrientedBoundingBox, minimum_margin_m: float,
                         minimum_open_fraction: float, minimum_hand_distance_m: float) -> PlacementEvidence:
        grasp, released = self._placement_pair(grasp_detection_id, released_detection_id)
        margin_required = number(minimum_margin_m, "minimum_margin_m", 0)
        open_required = number(minimum_open_fraction, "minimum_open_fraction", 0, 1)
        distance_required = number(minimum_hand_distance_m, "minimum_hand_distance_m", np.finfo(float).tiny)
        fields(box_interior, ("center", "extent", "orientation"))
        setup = self._task_setup
        if setup is not None and (
            box_interior != setup.get("box_interior") or margin_required != setup["minimum_margin_m"]
            or open_required != setup["minimum_open_fraction"]
            or distance_required != setup["minimum_placement_hand_distance_m"]
        ):
            raise InputRejected("Placement evidence must use the reviewed task box and tolerances")
        half_size = _xyz(box_interior["extent"], "box interior half-extents")
        if np.any(half_size <= 0):
            raise InputRejected("Box interior needs three positive half-extents")
        center, local_center, envelope = _placement_geometry(
            released.obb, box_interior["center"], box_interior["orientation"],
        )
        margin = float(np.min(half_size - np.abs(local_center) - envelope))
        released_from_hand, hand_distance, gripper = self._release_evidence(
            grasp, released, center, open_required, distance_required,
        )
        verified = released_from_hand and margin >= margin_required
        if verified:
            self._placement_verified_step = released.step_id
        return {
            "route": "verified" if verified else "not_verified", "verified": verified,
            "interior_margin_m": margin, "hand_distance_m": hand_distance, "gripper_fraction": gripper,
        }

    def verify_surface_placement(self, grasp_detection_id: str,
                                 released_detection_id: str) -> SurfacePlacementEvidence:
        grasp, released = self._placement_pair(grasp_detection_id, released_detection_id)
        setup = self._task_setup
        if setup is None or "placement_surface" not in setup:
            raise InputRejected("Surface placement evidence requires a reviewed surface")
        surface = setup["placement_surface"]
        if surface == OVERHEAD_KEYBOARD:
            if self._observed_surface is None:
                raise InputRejected("Surface placement evidence needs a measured keyboard landing area")
            surface = self._observed_surface
        center, local_center, envelope = _placement_geometry(released.obb, surface["center"], surface["orientation"])
        half_size = np.asarray(surface["half_extents_m"])
        margin = float(np.min(half_size - np.abs(local_center[:2]) - envelope[:2]))
        bottom_height = float(local_center[2] - envelope[2])
        released_from_hand, hand_distance, gripper = self._release_evidence(
            grasp, released, center, setup["minimum_open_fraction"], setup["minimum_placement_hand_distance_m"],
        )
        verified = (released_from_hand and margin >= setup["minimum_margin_m"]
                    and abs(bottom_height) <= surface["contact_tolerance_m"])
        if verified:
            self._placement_verified_step = released.step_id
        return {
            "route": "verified" if verified else "not_verified", "verified": verified,
            "footprint_margin_m": margin, "bottom_height_m": bottom_height,
            "hand_distance_m": hand_distance, "gripper_fraction": gripper,
        }

    def adjust_pose(self, arm: str, delta_m: list[float], rotation_vector_rad: list[float]) -> YAMState:
        return self._send({
            "kind": "adjust_pose", "arm": arm, "delta_m": delta_m,
            "rotation_vector_rad": rotation_vector_rad,
        })

    def set_gripper(self, arm: str, fraction: float) -> YAMState:
        return self._send({"kind": "gripper", "arm": arm, "value": fraction})

    def _send(self, command):
        try:
            if self._task_setup is not None and command["arm"] != self._task_setup["arm"]:
                raise InputRejected("Motion must use the reviewed task arm; no motion sent")
            observation = self._fresh_state()
            packet = self._control.build(command, observation, observation["step_id"])
        except InputRejected as exc:
            self._report("local_validation", str(exc), dispatched=False)
            raise
        self._overhead_frame = None
        self._placement_verified_step = None
        self._report("waiting_for_motion", "Packet validated. Waiting for measured motion completion.")
        measured = self._execute(packet)
        self._observation = measured
        self._settled_observation = measured
        self._report("executing_workflow", "Motion completed with matched, settled feedback.")
        return self._state(measured)

    def _run_graph(self):
        try:
            self._report("executing_workflow", "Starting the validated Graph-as-Policy workflow.",
                         workflow_sha256=self._workflow_sha256)
            execute_workflow(self._workflow, self.registry, self._recordings / "gap-trace")
            self._check_cancelled()
            if self._task_setup is None:
                self._report("graph_complete", "Graph execution reached its success node.")
            else:
                verified_step = self._placement_verified_step
                if verified_step is None or self._require_stationary()["step_id"] != verified_step:
                    raise PipelineError("The reviewed task requires a verified placement at the final command cursor.")
                self._check_cancelled()
                self._report("graph_complete", "Graph execution completed with verified placement.",
                             placement_step_id=verified_step)
        except Exception as exc:
            self._worker_error = exc
            if not self._stop.is_set() and not self.cancelled():
                self._report("graph_failed", str(exc))
        finally:
            self._overhead_frame = None
            self._located.clear()
            self._verified_grasps.clear()
            self._placement_verified_step = None
            try:
                if self._overhead is not None:
                    self._overhead.connection.close()
            finally:
                self._finished.set()

    def build_trajectory(self, prompt, observation, first_step_id):
        self._check_cancelled()
        identity = self._lease(observation)
        if (not all(isinstance(value, str) and value for value in identity)
                or type(first_step_id) is not int or observation.get("step_id") != first_step_id
                or self._pending is not None):
            raise RuntimeError("Expected settled feedback for the current lease and cursor")
        if self._identity is None:
            if first_step_id != 0:
                raise RuntimeError("Graph-as-Policy requires confirmed startup Home")
            self._control.observe(observation)
            self._identity = identity
            self._observation = deepcopy(observation)
            self._settled_observation = self._observation
            self._report(
                "home_feedback_confirmed", "Received matched, settled Home feedback.",
                observed_at=observation["observed_at"], step_id=first_step_id,
            )
            if self.home_feedback_sink is not None:
                self.home_feedback_sink({
                    "episode_id": identity[0], "lease_id": identity[1], "robot_id": self._control.robot_id,
                    "observed_at": observation["observed_at"], "step_id": first_step_id,
                })
            self._thread = Thread(target=self._run_graph, name="graph-as-policy", daemon=True)
            self._thread.start()
        else:
            if (identity != self._identity or self._completed is None
                    or self._completed["step_id"] != first_step_id):
                raise RuntimeError("Wait for correlated, measured completion of the previous packet")
            self._control.observe(observation)
            self._completed = None
            self._replies.put_nowait(deepcopy(observation))

        while True:
            self._check_cancelled()
            try:
                points = self._packets.get(timeout=.05)
            except Empty:
                if not self._finished.is_set():
                    continue
                if self._worker_error is not None:
                    raise self._worker_error
                if self._stage != "graph_complete":
                    raise RuntimeError("Graph-as-Policy worker ended without a success result")
                raise PolicyComplete("Graph-as-Policy workflow finished") from None
            self._check_cancelled()
            if not points or points[0]["step_id"] != first_step_id:
                raise RuntimeError("Packet does not match the current YAM command cursor")
            self._pending = {"waypoint_count": len(points), "last_step_id": points[-1]["step_id"]}
            return points

    def trajectory_completed(self, observation, waypoint_count):
        self._check_cancelled()
        if self._pending is None or self._pending["waypoint_count"] != waypoint_count:
            raise RuntimeError("Measured completion has no matching Graph-as-Policy packet")
        self._control.confirm_completed_trajectory(
            observation, first_step_id=self._pending["last_step_id"] + 1 - waypoint_count,
            waypoint_count=waypoint_count,
        )
        super().trajectory_completed(observation, waypoint_count)

    def trajectory_failed(self, code, message, *_args, **_kwargs):
        self._failure = f"YAM trajectory failed ({code}): {message}"
        raise RunEnded(self._failure)


def yam_tools(policy: GraphAsPolicy | None = None, *, overhead: bool, reference: bool,
              task_setup: bool = False, surface_setup: bool = False) -> ToolRegistry:
    """Register live implementations or schema-only descriptors for authoring."""
    tools = {
        "read_state": "Read fresh settled dual-arm YAM state in calibrated arm frames.",
        "plan_pose_step": "Compute a bounded adjustment towards a target in one YAM arm base.",
        "adjust_pose": "Adjust one YAM tool by at most 0.10 m and 0.5 rad.",
        "set_gripper": "Set one normalized YAM gripper fraction from 0 to 1.",
    }
    if surface_setup:
        tools["read_surface_setup"] = "Read the operator-reviewed pickup and placement surface geometry."
    elif task_setup:
        tools["read_task_setup"] = "Read the operator-reviewed pick-and-place geometry and tolerances."
    if overhead:
        tools["capture_overhead_rgbd"] = "Capture a fresh paired RGB-D frame after settled motion."
        tools["project_overhead_pixel"] = "Measure an overhead surface point in one YAM arm base."
    if reference:
        if not overhead:
            raise ValueError("Object perception needs the calibrated overhead RGB-D camera")
        tools["locate_overhead_object"] = "Locate a named object as a 3D box in a selected YAM arm base."
        tools["verify_grasp"] = "Check that a detected object moved with the closing and lifting hand."
        if surface_setup:
            tools["verify_surface_placement"] = "Check the released object's observed footprint and height at the reviewed surface."
        else:
            tools["verify_placement"] = "Check the released object's observed envelope against a reviewed box interior."

    registry = ToolRegistry()
    for method, summary in tools.items():
        name = f"yam.{method}"
        if policy is None:
            schema = extract_schema(SimpleNamespace(run=getattr(GraphAsPolicy, method)))
            registry.register_rpc(name, client=None, summary=summary, schema=schema)
        else:
            registry.register_callable(name, getattr(policy, method), summary=summary)
    return registry
