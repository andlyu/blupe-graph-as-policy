"""Run the pinned marker graph on live RGB-D with no actuator implementation."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from gap_core.errors import NodeExecutionError
from gap_core.tools import ToolRegistry
from remote_yam.api_depth import ApiDepth
from remote_yam.roboharness_replay import API

from . import APPROACH
from .keyboard_rgbd import KeyboardNotFound
from .marker_reach import inspect_marker_scene
from .marker_rgbd import MarkerNotFound, MARKER_RGBD
from .policy import RunEnded, station_control, yam_tools
from .workflow import UNBOUND_SETUP, execute_workflow, prepare_workflow


MARKER_GRAPH = Path(__file__).resolve().parents[1] / "workflows/robohouse-marker-on-keyboard/workflow.json"
MARKER_SHA256 = "c7105357a95dd2dcb6bd4c4bf3f8a25515174502614d73312df2d25b87debeb2"


def camera_artifact(path, robot_id, task):
    data = path.read_bytes()
    if (robot_id != "robot-ba8413962083809c" or hashlib.sha256(data).hexdigest() != MARKER_SHA256
            or json.loads(data)["meta"]["description"] != task):
        raise ValueError("Camera runs require the exact Robo-house marker workflow and task")
    return data


class CameraTools:
    """Read the actual initial scene, then terminate at the unbound grasp step."""

    bundle_name = "blupe-live-camera"

    def __init__(self, robot_id, calibration_id):
        self.robot_id = robot_id
        self.calibration_id = calibration_id
        self.frame = None
        self.frame_id = None
        self.scene = None
        self.stop = None

    def halt(self, node, reason, detail):
        self.stop = {"node": node, "reason": reason, "detail": detail}
        raise RunEnded(detail)

    def call(self, name, **inputs):
        if name == "yam.capture_overhead_rgbd" and not inputs and self.frame is None:
            camera = ApiDepth(API, robot_id=self.robot_id, timeout=5)
            try:
                report = json.loads(camera.read("/calibration", 256_000))
                self.control = station_control(self.robot_id, report, self.calibration_id)
                self.frame = camera.capture(report=report)
            except (ValueError, RuntimeError, OSError):
                self.halt("capture_initial", "camera_unavailable",
                          "No fresh frame with matching calibration. Check the camera and run again.")
            finally:
                camera.connection.close()
            self.frame_id = uuid4().hex
            height, width = self.frame.depth.shape
            return {"frame_id": self.frame_id, "captured_at": self.frame.metadata["captured_at"],
                    "calibration_id": self.calibration_id, "width": width, "height": height}
        if (name == "yam.read_surface_setup" and self.frame is not None
                and inputs == {"frame_id": self.frame_id}):
            try:
                self.scene = inspect_marker_scene(self.control, self.frame, self.calibration_id)
            except (KeyboardNotFound, MarkerNotFound) as exc:
                self.halt("setup", "scene_unresolved", f"{exc}. Check the overhead view and run again.")
            except (ValueError, RuntimeError):
                self.halt("setup", "depth_unavailable", "Depth check failed. Check the top camera and run again.")
            arms = list(self.scene["arms"].values())
            if all(arm["below_vertical_reach"] for arm in arms):
                gap = 1000 * min(arm["vertical_pad_floor_m"] - arm["marker_top_m"] for arm in arms)
                shortfall = f"about {gap:.0f}" if gap >= 1 else "less than 1"
                self.halt("setup", "below_vertical_reach",
                          f"Pen and keyboard found. The pen appears {shortfall} mm too low for a "
                          "straight-down grasp on either arm. Raise it on a stable surface and run again.")
            if all(not arm["centers_in_xy_bounds"] for arm in arms):
                self.halt("setup", "horizontal_bounds",
                          "Neither arm covers both centers. Bring the pen and keyboard closer together.")
            self.halt("setup", "missing_grasp",
                      "Pen and keyboard found. Physical motion needs a verified arm and grasp configuration.")
        # Never satisfy a motion node with fake feedback, even on a changed route.
        raise RunEnded("No actuator or other tool is available in a camera-only run")


def run_camera_graph(path, robot_id, calibration_id, task, runner, root):
    artifact = camera_artifact(path, robot_id, task)
    started = time.time()
    run_id = uuid4().hex
    client = CameraTools(robot_id, calibration_id)
    registry = ToolRegistry()
    schemas = yam_tools(overhead=True, reference=True, surface_setup=True)
    for name, descriptor in schemas.runtime_tools().items():
        registry.register_rpc(name, client, schema=descriptor.schema)
    # The sole camera client above has no session, lease, bridge or actuator API.
    # The physical runner still rejects every unbound graph.
    with TemporaryDirectory() as directory:
        snapshot = Path(directory) / "workflow.json"
        snapshot.write_bytes(artifact)
        graph = prepare_workflow(snapshot, registry, task_setup_sha256=UNBOUND_SETUP)
        trace = Path(directory) / "trace"
        try:
            execute_workflow(graph, registry, trace)
        except NodeExecutionError as exc:
            if not client.stop or not isinstance(exc.cause, RunEnded):
                raise
        else:
            raise RuntimeError("An unbound task cannot report placement success")
        nodes = json.loads((trace / "dag_trace.json").read_bytes())["nodes"]
        steps = [{field: node[field] for field in ("id", "name", "status", "duration_ms")}
                 for node in nodes if node["started_at"] > 0]
    meta = json.loads(artifact)["meta"]
    receipt = {
        "run_id": run_id, "runner_name": runner, "model": APPROACH, "execution_mode": "camera_only",
        "robot_id": robot_id, "task": task, "workflow_sha256": MARKER_SHA256,
        "started_at": started, "finished_at": time.time(), "status": "stopped", "steps": steps,
        "stop": client.stop, "scene": client.scene, "motion_sent": False, "placement_verified": False,
        "underlying_models": {
            "graph_generation": {"provider": meta["authoring_provider"],
                                 "requested": meta["authoring_coordinator_model_requested"],
                                 "resolved": json.loads(meta["authoring_model_resolutions"]),
                                 "settings": meta["authoring_temperature"], "method": meta["authoring_method"]},
            "perception": {"method": MARKER_RGBD, "processor": "CPU", "model": None},
        },
    }
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = root / (run_id + ".tmp")
    temp.write_text(json.dumps(receipt, allow_nan=False, indent=2) + "\n")
    temp.replace(root / (run_id + ".json"))
    return receipt
