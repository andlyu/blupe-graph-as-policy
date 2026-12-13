"""Replay the exact unbound marker graph against RoboSimStudio RGB-D."""

import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

from remote_yam.api_depth import DepthSnapshot
from remote_yam.camera_calibration import rigid
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.roboharness_control import RoboHarnessControl
from robosimstudio.core.cameras import CameraSpec
from robosimstudio.scene.registry import get_cell

from .camera_run import CameraTools, MARKER_GRAPH, camera_artifact, probe_marker_graph
from .sim_scene import CELL, MOUNT_X, STATION, build_scene


TASK = "Place the green marker onto the keyboard at Robo-house."
SIM_CALIBRATION = "robosimstudio-provisional-overhead-v1"


class SimulationCamera(CameraTools):
    """Read aligned simulation pixels with camera-to-arm-base transforms."""

    def __init__(self, sim, geometry, output, *, camera_x_offset_m=0., camera_height_m=.73,
                 camera_report=None):
        super().__init__(STATION, SIM_CALIBRATION)
        self.sim = sim
        self.output = output
        profile = workspace_for_robot(STATION)
        self.control = RoboHarnessControl(STATION, joint_offsets_rad=profile.joint_offsets_rad)
        origin = np.array(get_cell(CELL).surface_frame[:3])
        arms = geometry["arms"]
        spacing = arms["right"]["marker_center_m"]["y"] - arms["left"]["marker_center_m"]["y"]
        bases = {"left": origin + (MOUNT_X, spacing / 2, 0.),
                 "right": origin + (MOUNT_X, -spacing / 2, 0.)}
        transform = np.eye(4)
        transform[:3, :3] = [[0., -1., 0.], [-1., 0., 0.], [0., 0., -1.]]
        transform[:3, 3] = origin + (-.045 + camera_x_offset_m, -.04, camera_height_m)
        intrinsics = {"width": 640, "height": 480, "fx": 790., "fy": 790., "cx": 320., "cy": 240.}
        if camera_report is not None:
            if (camera_report["robot_id"] != STATION
                    or camera_report["calibration_id"] != geometry["calibration_id"]):
                raise ValueError("Camera report must match the archived reach report")
            top = camera_report["cameras"]["top"]
            optical = top["depth_intrinsics"]
            if any(optical["coeffs"]):
                raise ValueError("The simulated camera requires undistorted reported intrinsics")
            intrinsics = {key: optical[key] for key in ("width", "height", "fx", "fy")}
            intrinsics.update(cx=optical["ppx"], cy=optical["ppy"])
            left = rigid(top["T_base_camera"]["left"]).copy()
            right = rigid(top["T_base_camera"]["right"]).copy()
            left[:3, 3] += bases["left"]
            right[:3, 3] += bases["right"]
            if not np.allclose(left, right, rtol=0, atol=.001):
                raise ValueError("Reported camera does not share the simulation's arm-base frame")
            transform = left
        orientation = Rotation.from_matrix(transform[:3, :3]).as_quat()
        self.camera = CameraSpec(name="top", **intrinsics, xform=(*transform[:3, 3], *orientation),
                                 channels=("rgb", "depth"))
        transforms = {}
        for arm, base in bases.items():
            transform = self.camera.world_matrix.copy()
            transform[:3, 3] -= base
            transforms[arm] = transform.tolist()
        k = self.camera.intrinsics
        self.calibration = {
            "quality": {"status": "simulation_provisional"},
            "cameras": {"top": {
                "T_base_camera": transforms,
                "depth_intrinsics": {
                    "width": self.camera.width, "height": self.camera.height,
                    "fx": float(k[0, 0]), "fy": float(k[1, 1]),
                    "ppx": float(k[0, 2]), "ppy": float(k[1, 2]),
                    "coeffs": [0.] * 5, "model": "distortion.none",
                },
            }},
        }

    def capture(self):
        frame = self.sim.render(self.camera, channels=("rgb", "depth"))
        rgb, depth = frame["rgb"], frame["depth"]
        Image.fromarray(rgb).save(self.output / "overhead.png")
        np.save(self.output / "depth-optical-z-m.npy", depth, allow_pickle=False)
        return DepthSnapshot(rgb, depth,
                             {"camera": "top", "robot_id": STATION,
                              "calibration_id": SIM_CALIBRATION, "captured_at": time.time()},
                             self.calibration, b"")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reach_report", type=Path)
    parser.add_argument("--runner", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--support-height-m", type=float, default=0.)
    parser.add_argument("--marker-length-m", type=float, default=.135)
    parser.add_argument("--marker-yaw-deg", type=float, default=0.)
    parser.add_argument("--keyboard-yaw-deg", type=float, default=90.)
    args = parser.parse_args()
    if not args.runner.strip():
        parser.error("runner name is required")
    args.output.mkdir(parents=True, exist_ok=False)
    report = json.loads(args.reach_report.read_text())
    geometry = report.get("data", report)
    scene, marker = build_scene(geometry, marker_length_m=args.marker_length_m,
                                marker_yaw_deg=args.marker_yaw_deg,
                                keyboard_yaw_deg=args.keyboard_yaw_deg,
                                support_height_m=args.support_height_m)
    sim = scene.build(device="cpu")
    sim.run(100).sync()
    client = SimulationCamera(sim, geometry, args.output)
    artifact = camera_artifact(MARKER_GRAPH, STATION, TASK)
    steps = probe_marker_graph(artifact, client, args.output)
    receipt = {
        "execution_mode": "simulation_geometry_probe",
        "model": "Graph-as-Policy",
        "runner_name": args.runner.strip(),
        "task": TASK,
        "workflow_sha256": hashlib.sha256(artifact).hexdigest(),
        "support_height_m": args.support_height_m,
        "simulated_seconds": sim.time,
        "sim_object_pose_world_m": [float(v) for v in marker.position],
        "steps": steps,
        "stop": client.stop,
        "scene": client.scene,
        "placement_verified": False,
        "hardware_motion_sent": False,
    }
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
    print(json.dumps(client.stop))


if __name__ == "__main__":
    main()
