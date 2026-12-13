"""Execute BluPe's saved marker placement graph with simulated motion and RGB-D."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import time
from uuid import uuid4

import numpy as np
from scipy.spatial.transform import Rotation

from gap_core.tools import ToolRegistry
from robosimstudio.robots.embodiments.yam_i2rt import grasp_site_quat

from .author import bind_candidate
from .camera_run import MARKER_GRAPH
from .keyboard_rgbd import measure_keyboard_surface
from .marker_rgbd import locate_green_marker
from .policy import GraphAsPolicy, RunEnded, _keyboard_placement_orientation, yam_tools
from .sim_probe import SIM_CALIBRATION, TASK, SimulationCamera
from .sim_scene import STATION, build_scene
from .task_setup import task_setup_snapshot, validate_task_setup
from .workflow import execute_workflow, prepare_workflow


def quaternion(angle):
    return dict(zip("xyzw", grasp_site_quat(angle).tolist(), strict=True))


def provisional_setup(keyboard, arm, pickup_yaw_deg, pickup_offset_m, release_height_m, withdraw_height_m):
    axis = Rotation.from_euler("z", pickup_yaw_deg, degrees=True).apply([pickup_offset_m, 0., 0.])

    def pickup(z):
        return [float(axis[0]), float(axis[1]), z]

    return {
        "robot_id": STATION, "calibration_id": SIM_CALIBRATION, "arm": arm,
        "object_name": "green marker",
        "tool_orientation": quaternion(pickup_yaw_deg + 90),
        "placement_surface": deepcopy(keyboard),
        "approach_offset_m": pickup(.075),
        "grasp_offset_m": pickup(-.002),
        "lift_offset_m": pickup(.11),
        "release_offset_m": [0., 0., release_height_m],
        "withdraw_offset_m": [0., 0., withdraw_height_m],
        "open_fraction": 1., "closed_fraction": 0., "maximum_closed_fraction": .45,
        "minimum_lift_m": .035, "maximum_tracking_error_m": .025,
        "maximum_grasp_hand_distance_m": .06, "minimum_margin_m": .006,
        "minimum_open_fraction": .85, "minimum_placement_hand_distance_m": .06,
    }


class SimulationTools:
    """Expose the same typed graph tools using exclusively local simulation I/O."""

    # These methods operate on observations and task geometry. Simulation
    # supplies the observations; the live provider retains its own lease checks.
    plan_pose_step = GraphAsPolicy.plan_pose_step
    project_overhead_pixel = GraphAsPolicy.project_overhead_pixel
    locate_overhead_object = GraphAsPolicy.locate_overhead_object
    verify_grasp = GraphAsPolicy.verify_grasp
    verify_surface_placement = GraphAsPolicy.verify_surface_placement
    _evidence_pair = GraphAsPolicy._evidence_pair
    _placement_pair = GraphAsPolicy._placement_pair
    _release_evidence = staticmethod(GraphAsPolicy._release_evidence)

    def __init__(self, camera, setup, marker, withdraw_retraction_m):
        self.camera = camera
        self.sim = camera.sim
        self.output = camera.output
        self._control = camera.control
        self._task_setup = setup
        self._marker_rgbd = True
        self._overhead_frame = None
        self._located = {}
        self._verified_grasps = {}
        self._placement_verified_step = None
        self._step = 0
        self._capture_count = 0
        self._events = []
        self.motion = []
        self._start = time.monotonic()
        self._marker = marker
        self._withdraw_retraction_m = withdraw_retraction_m
        self._arms = tuple(self.sim.scene.embodiment.iks)
        self._bases = {arm: self.camera.camera.world_matrix[:3, 3]
                       - np.array(self.camera.calibration["cameras"]["top"]["T_base_camera"][arm])[:3, 3]
                       for arm in self._arms}

    def _check_cancelled(self):
        if time.monotonic() - self._start > 150:
            raise RunEnded("Local simulation rollout reached its time budget")
        if not self.sim.state_is_finite():
            raise RunEnded("Local simulator state is non-finite")

    def _report(self, stage, message):
        self._events.append({"stage": stage, "message": message, "command_count": self._step})

    def _fresh_state(self):
        self._check_cancelled()
        return {"step_id": self._step, "settled": True, "mode": "simulation"}

    _require_stationary = _fresh_state

    def _state(self, observation):
        result = {"step_id": observation["step_id"]}
        joint_q = self.sim.state.joint_q.numpy()
        for arm in self._arms:
            xyz, quat = self.sim.arm(arm).ee_pose(self.sim.state)
            handle = self.sim.handles.arm(arm)
            opened, closed = map(np.asarray, (handle.gripper_open_q, handle.gripper_closed_q))
            measured = joint_q[list(handle.gripper_coords)]
            fraction = float(np.clip(np.mean((measured - closed) / (opened - closed)), 0, 1))
            result[arm] = {"position_m": (xyz - self._bases[arm]).tolist(),
                           "rotation_matrix": Rotation.from_quat(quat).as_matrix().tolist(),
                           "gripper": fraction}
        return result

    def read_state(self):
        return self._state(self._fresh_state())

    def call(self, name, **inputs):
        return getattr(self, name.removeprefix("yam."))(**inputs)

    def capture_overhead_rgbd(self):
        self._check_cancelled()
        self._capture_count += 1
        directory = self.output / f"frame-{self._capture_count:02d}"
        directory.mkdir()
        self.camera.output = directory
        snapshot = self.camera.capture()
        frame_id = uuid4().hex
        self._overhead_frame = (frame_id, snapshot)
        return {"frame_id": frame_id, "captured_at": snapshot.metadata["captured_at"],
                "calibration_id": SIM_CALIBRATION, "width": self.camera.camera.width,
                "height": self.camera.camera.height}

    def _overhead_snapshot(self, frame_id):
        self._check_cancelled()
        if self._overhead_frame is None or self._overhead_frame[0] != frame_id:
            raise RunEnded("Need the current simulated overhead observation")
        return self._overhead_frame[1]

    def read_surface_setup(self, frame_id=None):
        setup = deepcopy(self._task_setup)
        snapshot = self._overhead_snapshot(frame_id)
        keyboard = measure_keyboard_surface(snapshot, setup["arm"])
        marker = locate_green_marker(snapshot, setup["arm"])
        setup["placement_surface"] = keyboard
        orientation = _keyboard_placement_orientation(
            marker, keyboard, setup["tool_orientation"], setup["minimum_margin_m"],
        )
        setup["placement_tool_orientation"] = orientation
        pickup = Rotation.from_quat([setup["tool_orientation"][axis] for axis in "xyzw"])
        placement = Rotation.from_quat([orientation[axis] for axis in "xyzw"])
        # The grasp is offset along the marker. Place its center above the
        # keyboard by carrying the horizontal offset through the wrist turn.
        offset = setup["grasp_offset_m"][:2] + [0.]
        shift = (placement * pickup.inv()).apply(offset)
        for key in ("release_offset_m", "withdraw_offset_m"):
            setup[key] = (np.asarray(setup[key]) + shift).tolist()
        landing_xy = np.array([keyboard["center"]["x"], keyboard["center"]["y"]]) + shift[:2]
        retract = self._withdraw_retraction_m / np.linalg.norm(landing_xy)
        setup["withdraw_offset_m"][:2] = (shift[:2] - retract * landing_xy).tolist()
        self._task_setup["placement_surface"] = keyboard
        return setup

    def _move(self, arm, target, orientation, gripper):
        self._check_cancelled()
        if self._step >= 64:
            raise RunEnded("Local simulation rollout reached its command budget")
        if arm != self._task_setup["arm"]:
            raise RunEnded("Simulation command does not use the bound arm")
        action = self.sim.idle_action("ee_pose_abs")
        index = self._arms.index(arm) * 8
        action[index:index + 8] = [*target, *orientation.as_quat(), 1 - gripper]
        self.sim.apply_action(action, "ee_pose_abs")
        self.sim.run(28).sync()
        self._step += 1
        self._overhead_frame = None
        self._placement_verified_step = None
        measured = self.read_state()
        self.motion.append({"arm": arm, "step_id": self._step, "target_world_m": target.tolist(),
                            "requested_gripper": gripper, "measured": measured[arm],
                            "marker_pose_world_m": [float(value) for value in self._marker.pose]})
        return measured

    def adjust_pose(self, arm, delta_m, rotation_vector_rad):
        position, quat = self.sim.arm(arm).ee_pose(self.sim.state)
        target = position + np.asarray(delta_m)
        orientation = Rotation.from_rotvec(rotation_vector_rad) * Rotation.from_quat(quat)
        requested_gripper = 1 - self.sim.gripper(arm).command
        return self._move(arm, target, orientation, requested_gripper)

    def set_gripper(self, arm, fraction):
        if not 0 <= fraction <= 1:
            raise RunEnded("Expected a normalized gripper fraction")
        position, quat = self.sim.arm(arm).ee_pose(self.sim.state)
        return self._move(arm, position, Rotation.from_quat(quat), fraction)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reach_report", type=Path)
    parser.add_argument("--runner", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arm", choices=("left", "right"), default="left")
    parser.add_argument("--support-height-m", type=float, default=.025)
    parser.add_argument("--split-support", action="store_true")
    parser.add_argument("--marker-length-m", type=float, default=.135)
    parser.add_argument("--marker-yaw-deg", type=float, default=0.)
    parser.add_argument("--keyboard-x-offset-m", type=float, default=0.)
    parser.add_argument("--keyboard-y-offset-m", type=float, default=0.)
    parser.add_argument("--pickup-offset-m", type=float, default=0.)
    parser.add_argument("--release-height-m", type=float, default=.025)
    parser.add_argument("--withdraw-height-m", type=float, default=.105)
    parser.add_argument("--withdraw-retraction-m", type=float, default=0.)
    parser.add_argument("--camera-x-offset-m", type=float, default=0.)
    parser.add_argument("--camera-height-m", type=float, default=.73)
    parser.add_argument("--camera-report", type=Path, help="Use provisional Robo-house top camera geometry")
    args = parser.parse_args()
    if not args.runner.strip():
        parser.error("runner name is required")
    if not np.isfinite(args.camera_x_offset_m) or abs(args.camera_x_offset_m) > .10:
        parser.error("simulated camera offset must be within 0.10 m of the nominal viewpoint")
    if not .6 <= args.camera_height_m <= 1.1:
        parser.error("simulated camera height must be in [0.6, 1.1] metres")
    if args.camera_report and (args.camera_x_offset_m != 0. or args.camera_height_m != .73):
        parser.error("choose the camera report or manual camera geometry")
    if not 0. < args.release_height_m < args.withdraw_height_m <= .18:
        parser.error("release height must lie between the keyboard and a withdrawal of at most 0.18 m")
    if not 0. <= args.withdraw_retraction_m <= .10:
        parser.error("withdrawal retraction must lie between 0 and 0.10 m")
    keyboard_offset = (args.keyboard_x_offset_m, args.keyboard_y_offset_m)
    if not all(-.10 <= value <= .10 for value in keyboard_offset):
        parser.error("each keyboard offset must be within 0.10 m of the measured position")
    args.output.mkdir(parents=True, exist_ok=False)
    source = json.loads(args.reach_report.read_text())
    geometry = source.get("data", source)
    camera_report = json.loads(args.camera_report.read_text()) if args.camera_report else None
    if camera_report is not None:
        camera_report = camera_report.get("data", camera_report)
    scene, marker = build_scene(geometry, marker_length_m=args.marker_length_m,
                                marker_yaw_deg=args.marker_yaw_deg, keyboard_yaw_deg=90.,
                                support_height_m=args.support_height_m,
                                split_support=args.split_support, keyboard_offset_m=keyboard_offset)
    sim = scene.build(device="cpu", control_mode="ee_pose_abs")
    try:
        sim.run(100).sync()
        initial_object_pose = [float(value) for value in marker.pose]
        camera = SimulationCamera(sim, geometry, args.output, camera_x_offset_m=args.camera_x_offset_m,
                                  camera_height_m=args.camera_height_m, camera_report=camera_report)
        initial = camera.capture()
        setup = provisional_setup(measure_keyboard_surface(initial, args.arm), args.arm,
                                  args.marker_yaw_deg, args.pickup_offset_m,
                                  args.release_height_m, args.withdraw_height_m)
        validate_task_setup(setup, robot_id=STATION, calibration_id=SIM_CALIBRATION)
        setup_bytes, setup_id = task_setup_snapshot(setup)
        (args.output / "simulation-task-setup.json").write_bytes(setup_bytes)
        tools = SimulationTools(camera, setup, marker, args.withdraw_retraction_m)
        registry = ToolRegistry()
        schema = yam_tools(overhead=True, reference=True, surface_setup=True)
        for name, descriptor in schema.runtime_tools().items():
            if callable(getattr(tools, name.removeprefix("yam."), None)):
                registry.register_rpc(name, tools, schema=descriptor.schema)
        bound = args.output / "workflow.json"
        bind_candidate(MARKER_GRAPH, bound, registry, task_setup_sha256=setup_id)
        graph = prepare_workflow(bound, registry, task_setup_sha256=setup_id)
        error = None
        try:
            execute_workflow(graph, registry, args.output / "trace")
        except Exception as exc:
            error = str(exc)
        receipt = {
            "execution_mode": "simulation_rollout", "runner_name": args.runner.strip(), "task": TASK,
            "model": "Graph-as-Policy", "candidate_workflow_sha256": graph.meta["authoring_candidate_sha256"],
            "arm": args.arm,
            "support_height_m": args.support_height_m, "split_support": args.split_support,
            "marker_length_m": args.marker_length_m,
            "marker_yaw_deg": args.marker_yaw_deg, "pickup_offset_m": args.pickup_offset_m,
            "keyboard_offset_m": list(keyboard_offset),
            "release_height_m": args.release_height_m,
            "withdraw_height_m": args.withdraw_height_m,
            "withdraw_retraction_m": args.withdraw_retraction_m,
            "camera_x_offset_m": args.camera_x_offset_m,
            "camera_height_m": args.camera_height_m if camera_report is None else None,
            "camera_report_id": camera_report["calibration_id"] if camera_report else None,
            "simulated_commands": tools._step,
            "verified_grasp": bool(tools._verified_grasps),
            "verified_placement": error is None and tools._placement_verified_step == tools._step,
            "initial_object_pose_world_m": initial_object_pose,
            "final_object_pose_world_m": [float(x) for x in marker.pose],
            "simulated_seconds": sim.time, "graph_error": error, "events": tools._events,
            "motion": tools.motion,
            "hardware_motion_sent": False,
        }
        (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
        print(json.dumps({k: v for k, v in receipt.items() if k not in {"events", "motion"}}))
        return 0 if receipt["verified_placement"] else 1
    finally:
        sim.close()


if __name__ == "__main__":
    raise SystemExit(main())
