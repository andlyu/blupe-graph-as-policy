"""Exercise parsed GaP workflows through the actual YAM packet generator and serializer."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import gc
import hashlib
import io
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
import json
import math
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.error import HTTPError

import numpy as np
from scipy.spatial.transform import Rotation
from gap_core.errors import GraphValidationError, NodeExecutionError, PipelineError
from gap.skills import SkillsRegistry
from gap_core.tools import ToolRegistry
from gap_core.types import pose_to_matrix
from remote_yam.api_depth import ApiDepth, DepthSnapshot
from remote_yam.controller import RunnerController
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.rgbd_native import encode, reconstruct
from remote_yam.roboharness_control import MAX_JOINT_STEP_RAD
from remote_yam.session import MAX_WAYPOINTS_PER_PACKET, SCHEMA_VERSION, SessionAPIError
from remote_yam.providers import PolicyComplete

from blupe_gap.author import (
    MODEL, REGION, UNBOUND_SETUP, bind_candidate, main as author_main, tool_catalog, write_candidate,
)
from blupe_gap.marker_reach import _pad_heights, check_marker_route, describe_reach
from blupe_gap.marker_rgbd import MARKER_RGBD, MarkerNotFound, locate_green_marker
from blupe_gap.policy import GraphAsPolicy, ObjectObservation, yam_tools
from blupe_gap.reference_perception import ReferencePerception, ReferencePerceptionUnavailable, SKILLS_REVISION
from blupe_gap.task_setup import OVERHEAD_KEYBOARD, task_setup_snapshot, validate_task_setup
from blupe_gap.transport import GaPSessionAPI

FIXTURES = Path(__file__).resolve().parents[1] / ".deps/blupe/codex-runner/tests/fixtures"
REFERENCE_SKILLS = Path(__file__).resolve().parents[1] / ".deps/reference-skills"
STATIONS = {"yam-1": "yam1", "robot-ba8413962083809c": "robohouse"}
ARMS = ("left", "right")


def feedback(station):
    # Same encoder neighborhood as the pinned runner's indoor control fixture.
    joints = np.rad2deg([-.0311, .794, .6167, -.3748, -.0364, -.0246]).tolist()
    return {
        "source": "hardware", "jetson_id": station, "settled": True, "homed": True,
        "safety": {"ok": True}, "observed_at": time.time(),
        "episode_id": "ep_offline", "lease_id": "lease_offline", "step_id": 0,
        "left_gripper": .9992793312193716, "right_gripper": .9947321472782467,
        "left_joints_deg": joints, "right_joints_deg": joints.copy(),
    }


def tool(name, **inputs):
    return {"type": "tool", "tool": f"yam.{name}", "inputs": inputs}


def workflow(nodes):
    names = list(nodes)
    return {
        "version": 3,
        "nodes": {**nodes, "done": {"type": "end", "status": "success"}},
        "edges": list(map(list, zip(["START", *names], [*names, "done"]))),
    }


def reviewed_setup(station, calibration, *, arm="right", interior=None):
    # Synthetic numbers for offline contract tests only.
    identity = {"w": 1., "x": 0., "y": 0., "z": 0.}
    return {
        "robot_id": station, "calibration_id": calibration, "arm": arm, "object_name": "synthetic block",
        "approach_offset_m": [0., 0., .06], "grasp_offset_m": [0., 0., .02],
        "lift_offset_m": [0., 0., .06], "tool_orientation": identity, "closed_fraction": .3,
        "minimum_lift_m": .025, "maximum_tracking_error_m": .008,
        "maximum_grasp_hand_distance_m": .04, "maximum_closed_fraction": .5,
        "box_interior": interior or {
            "center": {"x": .3, "y": .2, "z": .15}, "extent": {"x": .04, "y": .03, "z": .02},
            "orientation": identity,
        },
        "release_offset_m": [0., 0., .03], "withdraw_offset_m": [0., 0., .08], "open_fraction": 1.,
        "minimum_margin_m": .004, "minimum_open_fraction": .85, "minimum_placement_hand_distance_m": .025,
    }


def overhead_bundle(report, captured_at, *, rgb=None, native=None, **metadata_changes):
    camera = report["cameras"]["top"]
    width, height = camera["image_size"]
    metadata = {
        "schema_version": 1, "robot_id": report["robot_id"], "camera": "top",
        "calibration_id": report["calibration_id"], "captured_at": captured_at,
        "color_captured_at": captured_at, "depth_captured_at": captured_at,
        "depth_units": "meters", "depth_aligned_to": "color", "depth_semantics": "optical_z",
        "depth_coordinate_frame": "color_optical", "sensor_serial": camera["depth_sensor_serial"],
        "factory_color_intrinsics": camera["depth_intrinsics"], "depth_scale_m": .001,
        "T_color_depth": {"rotation": np.eye(3).tolist(), "translation_m": [0, 0, 0]},
        **metadata_changes,
    }
    if rgb is None:
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
    if native is None:
        native = np.full((height, width), 600, dtype=np.uint16)
        native[:6, :6] = 0
    return encode(rgb, native, reconstruct(native, metadata), metadata)


def project(arm="left", *, u=320, v=185):
    return tool("project_overhead_pixel", frame_id={"$ref": "capture.frame_id"},
                u=u, v=v, arm=arm)


def recovery_workflow(observe):
    return {
        "version": 3,
        "nodes": {
            "observe": {"type": "subgraph", "ref": "sense"},
            "fallback": tool("set_gripper", arm="left", fraction=.5),
            "done": {"type": "end", "status": "success"},
        },
        "edges": [["START", "observe"], ["fallback", "done"]],
        "conditional_edges": {"observe": {"router_field": "_exit",
                                         "mapping": {"measured": "done", "unavailable": "fallback"}}},
        "subgraphs": {"sense": {
            "skill": "generic",
            "nodes": {"read": tool(observe), "measured": {"type": "noop"}},
            "edges": [["START", "read"], ["read", "measured"], ["measured", "END"]],
            "exit": {"router_field": None, "success_values": ["measured"]},
            "on_error": "unavailable",
        }},
    }


class ControlContract(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workflow_path = self.root / "workflow.json"
        self.sent = []

        def wire(req, **kwargs):
            self.assertEqual(req.full_url, "https://offline.invalid/v1/sessions/offline/trajectories")
            self.assertEqual(req.method, "POST")
            payload = json.loads(req.data)
            self.sent.append(payload)
            points = payload["waypoints"]
            receipt = {k: payload[k] for k in ("schema_version", "episode_id", "lease_id", "trajectory_id")}
            receipt.update(accepted=True, duplicate=False, session_id="offline", dispatched_at=time.time(),
                           first_step_id=points[0]["step_id"], last_step_id=points[-1]["step_id"],
                           waypoint_count=len(points))
            return io.BytesIO(json.dumps(receipt).encode())

        network = patch("remote_yam.session.request.urlopen", side_effect=wire)
        network.start()
        self.addCleanup(network.stop)
        self._policy_cleanup = self.enterContext(ExitStack())

    def policy(self, station, graph, *, overhead=None, reference_perception=None, task_setup=None,
               perception_mode=None, **report_changes):
        # Every fixture uses one policy at a time. Release the previous worker
        # and collect its tool bindings before loading another MuJoCo model.
        self._policy_cleanup.close()
        gc.collect()
        report = json.loads((FIXTURES / f"roboharness-{STATIONS[station]}-calibration.json").read_text())
        profile = workspace_for_robot(station)
        if profile.joint_offsets_rad is not None:
            # The older camera fixture predates the pinned controller profile.
            # Build matched synthetic feedback for the offline contract suite.
            binding = report["model_joint_calibration"]
            binding["calibration_id"] = profile.calibration_id
            binding["offsets_rad"] = {
                "left": list(profile.joint_offsets_rad[:6]),
                "right": list(profile.joint_offsets_rad[6:]),
            }
        expected_calibration = report["calibration_id"]
        report.update(report_changes)
        self.workflow_path.write_text(json.dumps(graph))
        policy = GraphAsPolicy(
            workflow_path=self.workflow_path, recording_root=self.root,
            robot_id=station, calibration_report=report, calibration_id=expected_calibration,
            overhead=overhead, reference_perception=reference_perception, task_setup=task_setup,
            perception_mode=perception_mode,
        )

        def stop_and_join():
            policy.request_stop()
            if policy._thread is not None:
                policy._thread.join(2)
                self.assertFalse(policy._thread.is_alive())

        self._policy_cleanup.callback(stop_and_join)
        return policy

    def api(self, station):
        api = GaPSessionAPI("https://offline.invalid", robot_id=station, supports_trajectories=True)
        api._session_capabilities["offline"] = "offline-only"
        return api

    def dispatch(self, policy, state):
        packet = policy.build_trajectory("offline fixture", state, state["step_id"])
        api = self.api(state["jetson_id"])
        api.submit_trajectory("offline", state["episode_id"], state["lease_id"],
                              "offline-trajectory", policy.trajectory_cadence_hz, packet)
        body = self.sent[-1]
        self.assertEqual(body["waypoints"], packet)
        self.assertEqual(body["cadence_hz"], 10)
        self.assertEqual(body["episode_id"], state["episode_id"])
        self.assertEqual(body["lease_id"], state["lease_id"])
        self.assertLessEqual(len(packet), MAX_WAYPOINTS_PER_PACKET)
        self.assertEqual([row["step_id"] for row in packet],
                         list(range(state["step_id"], state["step_id"] + len(packet))))
        final = {
            **state, **packet[-1], "step_id": packet[-1]["step_id"] + 1,
            "homed": False, "observed_at": time.time(),
        }
        policy.trajectory_completed(final, len(packet))
        return packet, final

    def complete(self, policy, state):
        with self.assertRaises(PolicyComplete):
            policy.build_trajectory("offline fixture", state, state["step_id"])
        self.assertEqual(policy.public_config()["graph_stage"], "graph_complete")
        self.assertTrue((policy._recordings / "gap-trace/dag_trace.json").is_file())

    def test_read_only_workflow_executes_upstream_with_trace(self):
        for station in STATIONS:
            with self.subTest(station=station):
                policy = self.policy(station, workflow({"measure": tool("read_state")}))
                initial = feedback(station)
                events = []
                policy.interaction_sink = lambda kind, message, **details: events.append((kind, details))
                self.complete(policy, initial)
                home = [details for kind, details in events if details["stage"] == "home_feedback_confirmed"]
                self.assertEqual(home, [{
                    "stage": "home_feedback_confirmed", "observed_at": initial["observed_at"], "step_id": 0,
                }])
                trace = json.loads((policy._recordings / "gap-trace/dag_trace.json").read_text())
                self.assertTrue(any(node["name"] == "measure" for node in trace["nodes"]))
        self.assertEqual(self.sent, [])

    def test_subgraph_output_selects_an_upstream_workflow_branch(self):
        graph = {
            "version": 3,
            "nodes": {"observe": {"type": "subgraph", "ref": "sense"},
                      "done": {"type": "end", "status": "success"},
                      "failed": {"type": "end", "status": "failure"}},
            "edges": [["START", "observe"]],
            "conditional_edges": {"observe": {"router_field": "_exit",
                                             "mapping": {"measured": "done", "unavailable": "failed"}}},
            "subgraphs": {"sense": {
                "skill": "generic",
                "nodes": {"read": tool("read_state"), "measured": {"type": "noop"}},
                "edges": [["START", "read"], ["read", "measured"], ["measured", "END"]],
                "exit": {"router_field": None, "success_values": ["measured"]},
                "on_error": "unavailable",
                "outputs": {"cursor": {"$ref": "read.step_id"}},
            }},
        }
        policy = self.policy("yam-1", graph)
        self.complete(policy, feedback("yam-1"))
        self.assertEqual(self.sent, [])

    def test_unbound_candidate_requires_the_later_reviewed_setup(self):
        station = "robot-ba8413962083809c"
        calibration = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_text())
        setup = reviewed_setup(station, calibration["calibration_id"])
        _, setup_sha256 = task_setup_snapshot(setup)
        registry = yam_tools(overhead=True, reference=True, task_setup=True)
        graph = workflow({"setup": tool("read_task_setup")})
        graph["meta"] = {"task_setup_sha256": UNBOUND_SETUP, "authoring_provider": "fixture"}
        template = self.root / "unbound/workflow.json"
        write_candidate(template, graph, registry, task_setup_sha256=UNBOUND_SETUP)
        with self.assertRaisesRegex(ValueError, "needs the reviewed task setup"):
            self.policy(station, graph, task_setup=setup)
        self.assertEqual(self.sent, [])

        output = self.root / "bound/workflow.json"
        checksum = bind_candidate(template, output, registry, task_setup_sha256=setup_sha256)
        candidate = json.loads(output.read_bytes())
        self.assertEqual(checksum, hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertEqual(candidate["nodes"], graph["nodes"])
        self.assertEqual(candidate["meta"]["task_setup_sha256"], setup_sha256)
        self.assertEqual(candidate["meta"]["authoring_candidate_sha256"],
                         hashlib.sha256(template.read_bytes()).hexdigest())
        self.assertEqual(candidate["meta"]["authoring_provider"], "fixture")
        self.policy(station, candidate, task_setup=setup)

    def test_json_authoring_uses_the_runtime_catalog_and_produces_a_runnable_candidate(self):
        registry = yam_tools(overhead=True, reference=True)
        topology = {
            "nodes": {"observe": {"type": "subgraph", "ref": "sense"},
                      "done": {"type": "end", "status": "success"},
                      "abort": {"type": "end", "status": "failure"}},
            "edges": [["START", "observe"]],
            "conditional_edges": {"observe": {"router_field": "_exit",
                                             "mapping": {"measured": "done", "unavailable": "abort"}}},
            "subgraphs": {"sense": {"inputs": {}, "outputs": {"cursor": "int"},
                                   "exit": {"success_values": ["measured"]}, "on_error": "unavailable"}},
        }
        subgraph = {
            "skill": "read-state", "inputs": {}, "outputs": {"cursor": {"$ref": "read.step_id"}},
            "nodes": {"read": tool("read_state"), "measured": {"type": "noop"}},
            "edges": [["START", "read"], ["read", "measured"], ["measured", "END"]],
            "exit": {"success_values": ["measured"]}, "on_error": "unavailable",
        }
        completion = AsyncMock(side_effect=[json.dumps(topology), json.dumps(subgraph)])
        llm_config = Mock()
        task = self.root / "task.txt"
        task.write_text("Read the current Robo-house state")
        output = self.root / "candidate/workflow.json"
        argv = ["blupe_gap.author", "generate", "--project-id", "fixture-vertex",
                "--task-file", str(task), "--output", str(output)]
        stdout = io.StringIO()
        with (patch("sys.argv", argv),
              patch.dict("sys.modules", {"gap.agent": SimpleNamespace(LlmConfig=llm_config, complete=completion)}),
              redirect_stdout(stdout)):
            author_main()
        llm_config.assert_called_once_with(provider="vertex", project_id="fixture-vertex", model=MODEL,
                                           region=REGION, temperature=.3)
        self.assertRegex(stdout.getvalue(), r"SHA-256 [0-9a-f]{64}")
        self.assertEqual(completion.await_count, 2)
        for call in completion.await_args_list:
            self.assertIn('"yam.locate_overhead_object"', call.kwargs["system"])
            self.assertNotIn("robot.get_observation", call.kwargs["system"])
        candidate = json.loads(output.read_text())
        self.assertEqual(candidate["meta"]["authoring_coordinator_model_requested"], MODEL)
        self.assertEqual(candidate["meta"]["authoring_subgraph_model_requested"], MODEL)
        with self.assertRaises(FileExistsError):
            write_candidate(output, candidate, registry)
        invalid = self.root / "invalid/workflow.json"
        for disallowed in ({"type": "tool", "tool": "robot.get_observation", "inputs": {}},
                           {"type": "script", "script": "unavailable.py", "inputs": {}}):
            with self.subTest(node=disallowed):
                candidate["subgraphs"]["sense"]["nodes"]["read"] = disallowed
                with self.assertRaises((ValueError, GraphValidationError)):
                    write_candidate(invalid, candidate, registry)
                self.assertFalse(invalid.exists())

        def vertex_response(body, version=MODEL):
            result = {"modelVersion": version,
                      "candidates": [{"content": {"parts": [{"text": json.dumps(body)}]}}]}
            transport_response = Mock(status=200)
            transport_response.read.return_value = json.dumps(result).encode()
            context = Mock()
            context.__enter__ = Mock(return_value=transport_response)
            context.__exit__ = Mock(return_value=False)
            return context

        station = "robot-ba8413962083809c"
        calibration_id = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_text())["calibration_id"]
        setup = reviewed_setup(station, calibration_id)
        setup_artifact, setup_sha256 = task_setup_snapshot(setup)
        setup_file = self.root / "task-setup.json"
        setup_file.write_bytes(setup_artifact)
        cli_output = self.root / "gcloud/workflow.json"
        cli_args = argv[:-1] + [str(cli_output), "--gcloud", "--max-subgraphs", "1", "--task-setup", str(setup_file)]
        setup_subgraph = {**subgraph,
                          "nodes": {"setup": tool("read_task_setup"), **subgraph["nodes"]},
                          "edges": [["START", "setup"], ["setup", "read"], *subgraph["edges"][1:]]}
        transport = Mock(side_effect=[vertex_response(topology), vertex_response(setup_subgraph)])
        with (patch("sys.argv", cli_args),
              patch("blupe_gap.author.google_cli_token", return_value="fixture-token") as token,
              patch("blupe_gap.vertex.urlopen", transport), redirect_stdout(io.StringIO())):
            author_main()
        token.assert_called_once()
        self.assertEqual(transport.call_count, 2)
        for call in transport.call_args_list:
            request = call.args[0]
            self.assertEqual(request.full_url,
                             f"https://aiplatform.googleapis.com/v1/projects/fixture-vertex/locations/global/"
                             f"publishers/google/models/{MODEL}:generateContent")
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")
            payload = json.loads(request.data)
            self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
            system = payload["systemInstruction"]["parts"][0]["text"]
            self.assertIn('"yam.read_task_setup"', system)
            self.assertIn('"yam.locate_overhead_object"', system)
            self.assertNotIn(setup["object_name"], json.dumps(payload))
        cli_candidate = json.loads(cli_output.read_text())
        self.assertEqual(json.loads(cli_candidate["meta"]["authoring_model_resolutions"]),
                         {"coordinator": MODEL, "subgraphs": {"sense": MODEL}})
        self.assertEqual(cli_candidate["meta"]["task_setup_sha256"], setup_sha256)

        rejected = self.root / "rejected/workflow.json"
        wrong_version = vertex_response(topology, "fixture-other-model")
        excessive_topology = {**topology, "subgraphs": {**topology["subgraphs"], "extra": {}}}
        for returned in (wrong_version, vertex_response(excessive_topology)):
            with (patch("sys.argv", argv[:-1] + [str(rejected), "--gcloud", "--max-subgraphs", "1"]),
                  patch("blupe_gap.author.google_cli_token", return_value="fixture-token"),
                  patch("blupe_gap.vertex.urlopen", return_value=returned) as rejected_transport,
                  redirect_stderr(io.StringIO()), self.assertRaises(SystemExit)):
                author_main()
            self.assertFalse(rejected.exists())
            self.assertEqual(rejected_transport.call_count, 1)

        policy = self.policy(station, cli_candidate,
                             task_setup=setup,
                             overhead=ApiDepth("https://offline.invalid", robot_id=station),
                             reference_perception=Mock(spec=ReferencePerception))
        self.assertEqual(tool_catalog(yam_tools(overhead=True, reference=True, task_setup=True)),
                         tool_catalog(policy.registry))
        with self.assertRaisesRegex(PipelineError, "requires a verified placement at the final command cursor"):
            self.dispatch(policy, feedback(station))
        self.assertEqual(self.sent, [])

    def test_upstream_call_guard_fails_run_instead_of_reporting_completion(self):
        station = "yam-1"
        policy = self.policy(station, recovery_workflow("read_state"))
        # Enable a limit only for this fixture. GaP resolves tool tags and
        # raises its own GuardLimitExceeded before invoking the read.
        descriptor = policy.registry.get("yam.read_state")
        with (patch.object(descriptor, "tags", ("perception",)),
              patch.dict("os.environ", {"GAP_MAX_PERCEPTION_CALLS": "0"}),
              self.assertRaisesRegex(RuntimeError, "perception call limit exceeded")):
            self.dispatch(policy, feedback(station))
        self.assertEqual(policy.public_config()["graph_stage"], "graph_failed")
        self.assertEqual(self.sent, [])

    def test_session_denial_and_lease_loss_bypass_subgraph_recovery(self):
        station = "yam-1"
        for issue in ("denial", "lease", "cursor", "native rejection"):
            with self.subTest(issue=issue):
                policy = self.policy(station, recovery_workflow("read_state"))
                initial = feedback(station)
                if issue == "denial":
                    first = SessionAPIError("Synthetic access denied", status=403)
                elif issue == "lease":
                    first = {**initial, "lease_id": "other"}
                elif issue == "cursor":
                    first = {**initial, "step_id": 1}
                else:
                    first = RuntimeError("Session changed before model retry")
                policy.refresh_observation = Mock(side_effect=[first, initial])
                with self.assertRaisesRegex(NodeExecutionError, "denied|lease or command cursor|Session changed"):
                    self.dispatch(policy, initial)
                self.assertEqual(policy.refresh_observation.call_count, 1)
                self.assertEqual(policy.public_config()["graph_stage"], "graph_failed")
        self.assertEqual(self.sent, [])

    def test_camera_access_denial_bypasses_subgraph_recovery(self):
        station = "yam-1"
        camera = ApiDepth("https://offline.invalid", robot_id=station)
        policy = self.policy(station, recovery_workflow("capture_overhead_rgbd"), overhead=camera)
        denial = HTTPError(camera.depth_url, 403, "Synthetic access denied", {}, None)
        self.addCleanup(denial.close)
        with (patch.object(camera, "read", side_effect=denial) as read,
              self.assertRaisesRegex(NodeExecutionError, "Overhead RGB-D access denied")):
            self.dispatch(policy, feedback(station))
        self.assertEqual(read.call_count, 1)
        self.assertEqual(policy.public_config()["graph_stage"], "graph_failed")
        self.assertEqual(self.sent, [])

    def test_overhead_native_bundle_and_projection_use_correlated_state(self):
        station = "yam-1"
        home_at = 1788600000.0
        captured_at = home_at + .05
        now = captured_at + .05
        camera = ApiDepth("https://offline.invalid", robot_id=station, clock=lambda: now)
        graph = workflow({"capture": tool("capture_overhead_rgbd"),
                          "left": project(), "right": project("right")})
        policy = self.policy(station, graph, overhead=camera)
        policy._control.clock = lambda: now
        initial = {**feedback(station), "observed_at": home_at}
        report = policy._overhead_calibration
        requests = []

        def read(suffix):
            requests.append(suffix)
            # The first color image predates Home even though the nominal
            # pair timestamp is newer. Only the next whole pair may be used.
            times = ({"color_captured_at": home_at - .01}
                     if len(requests) == 1 else {})
            return overhead_bundle(report, captured_at, **times)

        events = []
        policy.refresh_observation = lambda: {**initial, "observed_at": now}
        policy.interaction_sink = lambda kind, message, **fields: events.append(fields)
        # Control the synthetic clock rather than counting time spent encoding
        # fixtures or waiting for a CPU on the deployment host.
        with (patch.object(camera, "read", side_effect=read),
              patch.object(DepthSnapshot, "age", lambda frame: now - frame.metadata["captured_at"]),
              patch("blupe_gap.policy.monotonic", side_effect=[123.0, 123.05, 125.5])):
            self.complete(policy, initial)
        self.assertEqual(requests, ["/cameras/top.rgbd-native.zip"] * 2)
        captured = next(event for event in events if "frame_id" in event)
        self.assertEqual(captured["captured_at"], captured_at)
        self.assertGreater(captured["captured_at"], home_at)
        self.assertEqual((captured["width"], captured["height"]), (640, 360))
        trace = policy._recordings / "gap-trace"
        for arm in ARMS:
            output = json.loads((trace / "node_data" / arm / "output.json").read_text())
            top = report["cameras"]["top"]
            # This fixture's factory-aligned RGB has zero distortion. The
            # separate board-fit K is for a different image profile.
            factory = top["depth_intrinsics"]
            x = .6 * (320 - factory["ppx"]) / factory["fx"]
            y = .6 * (185 - factory["ppy"]) / factory["fy"]
            expected = np.asarray(top["T_base_camera"][arm]) @ [x, y, .6, 1]
            np.testing.assert_allclose(output["point_base_m"], expected[:3], atol=1e-7)
        self.assertFalse(any(path.suffix in {".zip", ".jpg", ".npz", ".png"}
                             for path in trace.rglob("*")))
        self.assertEqual(self.sent, [])

    def test_overhead_rejects_invalid_bundle_and_changed_lease(self):
        station = "yam-1"
        graph = workflow({"capture": tool("capture_overhead_rgbd")})
        for wrong_lease in (False, True):
            with self.subTest(wrong_lease=wrong_lease):
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                policy = self.policy(station, graph, overhead=camera)
                initial = feedback(station)
                fields = {} if wrong_lease else {"calibration_id": "other"}
                expected = "lease or command cursor" if wrong_lease else "identity/calibration"
                if wrong_lease:
                    updates = iter([initial, {**initial, "lease_id": "other"}])
                    policy.refresh_observation = lambda: next(updates)
                with (patch.object(camera, "read", side_effect=lambda _: overhead_bundle(
                          policy._overhead_calibration, time.time(), **fields)),
                      self.assertRaisesRegex(NodeExecutionError, expected)):
                    policy.build_trajectory("offline fixture", initial, 0)
                self.assertIsNone(policy._overhead_frame)
        self.assertEqual(self.sent, [])

    def test_reference_skill_receives_calibrated_pixels_and_returns_box_without_actuation(self):
        self.assertEqual((REFERENCE_SKILLS / "SOURCE_REVISION").read_text().strip(), SKILLS_REVISION)
        skills = SkillsRegistry()
        skills.discover(REFERENCE_SKILLS / "skills", only=["perceiving-objects"])
        spec = spec_from_file_location("reference_geometry_fixture", REFERENCE_SKILLS / "tools/geometry/_impl.py")
        geometry = module_from_spec(spec)
        spec.loader.exec_module(geometry)

        calls = []
        first = {"x1": 318., "y1": 183., "x2": 323., "y2": 188.}
        second = {"x1": 80., "y1": 105., "x2": 85., "y2": 110.}

        def detect(image, query, box_threshold, text_threshold):
            calls.append("dino")
            self.assertEqual(query, "object.")
            return {"detections": [
                {"box": first, "label": "object", "score": .9},
                {"box": second, "label": "object", "score": .8},
            ]}

        def compare(prompt, image):
            calls.append("vlm")
            self.assertIn("block", prompt)
            return {"text": "A"}

        def segment(image, box):
            calls.append("sam3")
            self.assertEqual(box, first)
            mask = np.zeros(image.shape[:2], dtype=np.uint8)
            mask[183:187, 318:322] = 255
            return {"masks": [mask], "scores": [.95]}

        def project_mask(mask, depth, intrinsics, camera_pose):
            calls.append("projection")
            return {"points": {"points": geometry.mask_to_world_points(
                mask > 0, depth, intrinsics, pose_to_matrix(camera_pose),
            )}}

        def fit_box(points):
            calls.append("obb")
            xyz = points["points"]
            return {"obb": {
                "center": dict(zip("xyz", xyz.mean(axis=0))),
                "extent": dict(zip("xyz", np.ptp(xyz, axis=0) / 2)),
                "orientation": {"w": 1., "x": 0., "y": 0., "z": 0.},
            }}

        tools = ToolRegistry()
        for name, fn in {
            "grounding-dino.detect": detect, "vlm.query": compare, "sam3.segment_box": segment,
            "geometry.mask_to_world_points": project_mask, "geometry.filter_and_compute_obb": fit_box,
        }.items():
            tools.register_callable(name, fn, summary="Offline fixture")

        station = "robot-ba8413962083809c"
        now = 1788600000.2
        captured_at = now - .05
        camera = ApiDepth("https://offline.invalid", robot_id=station, clock=lambda: now)
        graph = workflow({
            "capture": tool("capture_overhead_rgbd"),
            "locate": tool("locate_overhead_object", object_name="block", arm="right",
                           frame_id={"$ref": "capture.frame_id"}),
        })
        policy = self.policy(station, graph, overhead=camera,
                             reference_perception=ReferencePerception(skills, tools))
        policy._control.clock = lambda: now
        initial = {**feedback(station), "observed_at": now - .1}
        bundle = overhead_bundle(policy._overhead_calibration, captured_at)
        with (patch.object(camera, "read", return_value=bundle),
              patch.object(DepthSnapshot, "age", return_value=.05)):
            self.complete(policy, initial)
        self.assertEqual(calls, ["dino", "vlm", "sam3", "projection", "obb"])
        output = json.loads((policy._recordings / "gap-trace/node_data/locate/output.json").read_text())
        self.assertEqual(output["arm"], "right")
        self.assertEqual(output["captured_at"], captured_at)
        top = policy._overhead_calibration["cameras"]["top"]
        factory = top["depth_intrinsics"]
        expected = np.asarray(top["T_base_camera"]["right"]) @ [
            .6 * (319.5 - factory["ppx"]) / factory["fx"],
            .6 * (184.5 - factory["ppy"]) / factory["fy"],
            .6, 1,
        ]
        np.testing.assert_allclose(list(output["obb"]["center"].values()), expected[:3], atol=1e-7)
        self.assertEqual(self.sent, [])

    def test_reference_perception_failure_or_lost_lease_cannot_trigger_fallback_motion(self):
        station = "yam-1"
        now = 1788600000.2
        graph = recovery_workflow("capture_overhead_rgbd")
        sense = graph["subgraphs"]["sense"]
        sense["nodes"]["locate"] = tool("locate_overhead_object", arm="left", object_name="block",
                                       frame_id={"$ref": "read.frame_id"})
        sense["edges"] = [["START", "read"], ["read", "locate"], ["locate", "measured"], ["measured", "END"]]
        for deny in (False, True):
            with self.subTest(deny=deny):
                camera = ApiDepth("https://offline.invalid", robot_id=station, clock=lambda: now)
                reference = Mock(spec=ReferencePerception)
                policy = self.policy(station, graph, overhead=camera, reference_perception=reference)
                policy._control.clock = lambda: now
                state = {**feedback(station), "observed_at": now - .1}
                policy.refresh_observation = lambda: state.copy()

                def locate(*_args):
                    if deny:
                        raise ReferencePerceptionUnavailable("Synthetic model tool denied")
                    state["lease_id"] = "other"
                    return {}

                reference.locate.side_effect = locate
                bundle = overhead_bundle(policy._overhead_calibration, now - .05)
                expected = "model tool denied" if deny else "lease or command cursor"
                with (patch.object(camera, "read", return_value=bundle),
                      patch.object(DepthSnapshot, "age", return_value=.05),
                      self.assertRaisesRegex(NodeExecutionError, expected)):
                    self.dispatch(policy, state.copy())
                reference.locate.assert_called_once()
                self.assertEqual(policy.public_config()["graph_stage"], "graph_failed")
        self.assertEqual(self.sent, [])

    def test_overhead_stale_sample_and_motion_cannot_reuse_frame(self):
        station = "yam-1"
        for motion in (False, True):
            with self.subTest(motion=motion):
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                nodes = {"capture": tool("capture_overhead_rgbd")}
                if motion:
                    nodes["move"] = tool("set_gripper", arm="left", fraction=.5)
                nodes["project"] = project()
                policy = self.policy(station, workflow(nodes), overhead=camera)
                initial = feedback(station)
                captured = DepthSnapshot.age
                calls = 0

                def age(snapshot):
                    nonlocal calls
                    calls += 1
                    return 2. if not motion and calls > 1 else captured(snapshot)

                with (patch.object(DepthSnapshot, "age", age),
                      patch.object(camera, "read", side_effect=lambda _: overhead_bundle(
                          policy._overhead_calibration, time.time()))):
                    state = self.dispatch(policy, initial)[1] if motion else initial
                    expected = "current overhead RGB-D" if motion else "No image"
                    with self.assertRaisesRegex(NodeExecutionError, expected):
                        policy.build_trajectory("offline fixture", state, state["step_id"])
                self.assertIsNone(policy._overhead_frame)
                self.assertEqual(len(self.sent), int(motion))

    def test_overhead_rejects_invalid_pixel_and_missing_depth(self):
        for u, v, expected in ((-1, 185, "in-bounds"), (2, 2, "No measured depth")):
            with self.subTest(u=u, v=v):
                station = "yam-1"
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                policy = self.policy(station, workflow({
                    "capture": tool("capture_overhead_rgbd"), "project": project(u=u, v=v),
                }), overhead=camera)
                with (patch.object(camera, "read", side_effect=lambda _: overhead_bundle(
                          policy._overhead_calibration, time.time())),
                      self.assertRaisesRegex(NodeExecutionError, expected)):
                    policy.build_trajectory("offline fixture", feedback(station), 0)
        self.assertEqual(self.sent, [])

    def test_grippers_close_open_and_partial_for_each_station_and_arm(self):
        targets = (0, 1, .37, math.nextafter(0, 1), math.nextafter(1, 0))
        for station in STATIONS:
            for arm in ARMS:
                with self.subTest(station=station, arm=arm):
                    other = "left" if arm == "right" else "right"
                    nodes = {f"step_{i}": tool("set_gripper", arm=arm, fraction=target)
                             for i, target in enumerate(targets)}
                    policy = self.policy(station, workflow(nodes))
                    state = feedback(station)
                    for target in targets:
                        with self.subTest(target=target):
                            start = state.copy()
                            packet, state = self.dispatch(policy, state)
                            steps = len(packet)
                            for i, waypoint in enumerate(packet, 1):
                                actual = waypoint[f"{arm}_gripper"]
                                self.assertGreaterEqual(actual, 0)
                                self.assertLessEqual(actual, 1)
                                self.assertEqual(waypoint[f"{other}_gripper"], start[f"{other}_gripper"])
                                for side in ARMS:
                                    self.assertEqual(waypoint[f"{side}_joints_deg"], start[f"{side}_joints_deg"])
                                previous = start[f"{arm}_gripper"]
                                if i < steps:
                                    self.assertAlmostEqual(actual, previous + (target - previous) * i / steps)
                            self.assertEqual(packet[-1][f"{arm}_gripper"], target)
                    self.complete(policy, state)

    def test_cartesian_limits_and_interior_preserve_other_arm_and_grippers(self):
        cases = [
            ([.004, -.003, .012], [.015, .005, -.01]),
            ([-.1, 0, 0], [0, 0, 0]), ([.1, 0, 0], [0, 0, 0]),
            ([math.nextafter(.1, 0), 0, 0], [0, 0, 0]),
            ([0, 0, 0], [-.5, 0, 0]), ([0, 0, 0], [.5, 0, 0]),
            ([0, 0, 0], [math.nextafter(.5, 0), 0, 0]),
        ]
        for station, arm, (delta, rotation) in product(STATIONS, ARMS, cases):
            with self.subTest(station=station, arm=arm, delta=delta, rotation=rotation):
                other = "left" if arm == "right" else "right"
                policy = self.policy(station, workflow({
                    "move": tool("adjust_pose", arm=arm, delta_m=delta, rotation_vector_rad=rotation)
                }))
                state = feedback(station)
                start = policy._control.pose_summary(state)[arm]
                packet, final = self.dispatch(policy, state)
                self.assertGreaterEqual(len(packet), 3)
                previous = np.deg2rad(state[f"{arm}_joints_deg"])
                for waypoint in packet:
                    for side in ARMS:
                        self.assertEqual(waypoint[f"{side}_gripper"], state[f"{side}_gripper"])
                    self.assertEqual(waypoint[f"{other}_joints_deg"], state[f"{other}_joints_deg"])
                    joints = np.deg2rad(waypoint[f"{arm}_joints_deg"])
                    self.assertTrue(np.all(np.isfinite(joints)))
                    self.assertLessEqual(np.max(np.abs(joints - previous)), MAX_JOINT_STEP_RAD + 1e-12)
                    previous = joints
                end = policy._control.pose_summary(final)[arm]
                np.testing.assert_allclose(
                    np.subtract(end["position_m"], start["position_m"]), delta, atol=.002,
                )
                expected = Rotation.from_rotvec(rotation).as_matrix() @ start["rotation_matrix"]
                error = Rotation.from_matrix(np.array(end["rotation_matrix"]) @ expected.T).magnitude()
                self.assertLessEqual(error, .01)
                self.complete(policy, final)

    def test_invalid_commands_report_local_rejection_and_send_zero(self):
        for station in STATIONS:
            for arm in ARMS:
                cases = [
                    tool("set_gripper", arm=arm, fraction=fraction)
                    for fraction in (math.nextafter(0, -1), math.nextafter(1, 2), math.nan, math.inf, "0.1", True)
                ]
                cases += [
                    tool("adjust_pose", arm=arm, delta_m=delta, rotation_vector_rad=rotation)
                    for delta, rotation in (
                        ([math.nextafter(.1, 1), 0, 0], [0, 0, 0]),
                        ([0, 0, 0], [0, math.nextafter(.5, 1), 0]),
                        ([math.nan, 0, 0], [0, 0, 0]), ([0, 0], [0, 0, 0]),
                        ([0, 0, 0], [0, math.inf, 0]), ([0, 0, 0], "invalid"),
                    )
                ]
                cases.append(tool("set_gripper", arm="unknown", fraction=0))
                for node in cases:
                    with self.subTest(station=station, arm=arm, node=node):
                        policy = self.policy(station, workflow({"invalid": node}))
                        interactions = []
                        policy.interaction_sink = lambda *a, **kw: interactions.append(kw)
                        with self.assertRaises(NodeExecutionError) as result:
                            self.dispatch(policy, feedback(station))
                        self.assertIn("no motion sent", str(result.exception))
                        self.assertTrue(any(item.get("dispatched") is False for item in interactions))
        self.assertEqual(self.sent, [])

    def test_geometry_target_can_drive_a_bounded_cartesian_packet_from_a_tool_node(self):
        station = "robot-ba8413962083809c"
        arm = "right"
        camera = ApiDepth("https://offline.invalid", robot_id=station)
        reference = Mock(spec=ReferencePerception)
        calibration = self.policy(station, workflow({"read": tool("read_state")}))
        initial = feedback(station)
        current = calibration._control.pose_summary(initial)[arm]
        lower, upper = calibration._control.bounds[1]
        far = np.where(abs(lower - current["position_m"]) > abs(upper - current["position_m"]), lower, upper)
        center = np.add(current["position_m"], [.004, -.003, .006])
        offset = [0., 0., .006]
        orientation = Rotation.from_matrix(current["rotation_matrix"])
        target_rotation = Rotation.from_rotvec([.015, .005, -.01]) * orientation
        far_rotation = Rotation.from_rotvec([0., 1., 0.]) * orientation
        quaternion = dict(zip("xyzw", target_rotation.as_quat().tolist()))
        reference.locate.return_value = {
            "center": dict(zip("xyz", center.tolist())),
            "extent": {"x": .015, "y": .02, "z": .015},
            "orientation": quaternion,
        }
        plan = dict(
            arm={"$ref": "locate.arm"}, target_position_m={"$ref": "locate.obb.center"},
            offset_m=offset, target_orientation={"$ref": "locate.obb.orientation"},
        )
        graph = workflow({
            "far": tool("plan_pose_step", arm=arm, target_position_m=dict(zip("xyz", far.tolist())),
                        target_orientation=dict(zip("xyzw", far_rotation.as_quat().tolist()))),
            "capture": tool("capture_overhead_rgbd"),
            "locate": tool("locate_overhead_object", arm=arm, object_name="block",
                           frame_id={"$ref": "capture.frame_id"}),
            "plan": tool("plan_pose_step", **plan),
            "move": tool("adjust_pose", arm={"$ref": "locate.arm"}, delta_m={"$ref": "plan.delta_m"},
                         rotation_vector_rad={"$ref": "plan.rotation_vector_rad"}),
            "confirm": tool("plan_pose_step", **plan),
        })
        policy = self.policy(station, graph, overhead=camera, reference_perception=reference)
        initial["observed_at"] = time.time() - .10
        captured_at = initial["observed_at"] + .05
        bundle = overhead_bundle(policy._overhead_calibration, captured_at)
        with (patch.object(camera, "read", return_value=bundle),
              patch.object(DepthSnapshot, "age", return_value=.05)):
            packet, final = self.dispatch(policy, initial)
            self.complete(policy, final)
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(all(row["left_joints_deg"] == initial["left_joints_deg"] for row in packet))
        trace = policy._recordings / "gap-trace/node_data"
        far_step = json.loads((trace / "far/output.json").read_text())
        self.assertAlmostEqual(np.linalg.norm(far_step["delta_m"]), .10)
        self.assertAlmostEqual(np.linalg.norm(far_step["rotation_vector_rad"]), .50)
        self.assertFalse(far_step["at_target"])
        confirmed = json.loads((trace / "confirm/output.json").read_text())
        self.assertTrue(confirmed["at_target"])
        endpoint = policy._control.pose_summary(final)[arm]
        self.assertLessEqual(np.linalg.norm(np.subtract(endpoint["position_m"], center + offset)), .002)
        error = Rotation.from_matrix(endpoint["rotation_matrix"]) * target_rotation.inv()
        self.assertLessEqual(error.magnitude(), .01)

    def test_pose_planning_rejects_an_outside_target_or_nonunit_quaternion(self):
        station = "robot-ba8413962083809c"
        arm = "right"
        cases = (
            ({"x": .30, "y": 0., "z": 4.}, None, "outside the existing YAM workspace"),
            ({"x": .30, "y": 0., "z": .20}, {"w": 0., "x": 0., "y": 0., "z": 0.}, "unit quaternion"),
        )
        for position, orientation, message in cases:
            with self.subTest(position=position, orientation=orientation):
                inputs = {"arm": arm, "target_position_m": position}
                if orientation is not None:
                    inputs["target_orientation"] = orientation
                policy = self.policy(station, workflow({"plan": tool("plan_pose_step", **inputs)}))
                with self.assertRaisesRegex(NodeExecutionError, message):
                    self.dispatch(policy, feedback(station))
        self.assertEqual(self.sent, [])

    def test_fresh_grasp_and_placement_evidence_route_real_gap_graph(self):
        station = "robot-ba8413962083809c"
        arm = "right"
        baseline = self.policy(station, workflow({"read": tool("read_state")}))
        hand = np.asarray(baseline._control.pose_summary(feedback(station))[arm]["position_m"])
        calibration_id = baseline.public_config()["calibration_id"]
        del baseline
        start_center = hand + [0., 0., -.02]
        box_center = hand + [0., .02, .015]
        interior_rotation = Rotation.from_euler("z", 45, degrees=True)
        outside_center = box_center + interior_rotation.apply([.020, 0., 0.])

        def box(center):
            return {"center": dict(zip("xyz", center.tolist())),
                    "extent": {"x": .015, "y": .007, "z": .010},
                    "orientation": {"w": 1., "x": 0., "y": 0., "z": 0.}}

        interior = {
            "center": dict(zip("xyz", box_center.tolist())),
            "extent": {"x": .028, "y": .025, "z": .025},
            "orientation": dict(zip("xyzw", interior_rotation.as_quat().tolist())),
        }
        setup = reviewed_setup(station, calibration_id, arm=arm, interior=interior)
        setup_artifact, setup_sha256 = task_setup_snapshot(setup)

        def reviewed(field):
            return {"$ref": f"setup.{field}"}

        def detect(frame):
            return tool("locate_overhead_object", arm=reviewed("arm"), object_name=reviewed("object_name"),
                        frame_id={"$ref": f"{frame}.frame_id"})

        def translate(delta):
            return tool("adjust_pose", arm=reviewed("arm"), delta_m=delta, rotation_vector_rad=[0., 0., 0.])

        cases = {
            "success": 5, "empty grasp": 2, "outside interior": 5, "stale": 6,
            "false success": 5, "motion after placement": 6, "relaxed placement": 5,
            "wrong object": 2,
        }
        for case, n_packets in cases.items():
            with self.subTest(case=case):
                mock_stack = Mock(spec=ReferencePerception)
                lifted_center = start_center if case == "empty grasp" else start_center + [0., 0., .04]
                post_center = outside_center if case in ("outside interior", "false success") else box_center
                mock_stack.locate.side_effect = [box(start_center), box(lifted_center), box(post_center)]
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                graph = workflow({
                    "setup": tool("read_task_setup"),
                    "begin": tool("capture_overhead_rgbd"), "before": detect("begin"),
                    "grasp_plan": tool("plan_pose_step", arm=reviewed("arm"),
                                       target_position_m={"$ref": "before.obb.center"},
                                       offset_m=reviewed("grasp_offset_m"),
                                       target_orientation=reviewed("tool_orientation")),
                    "close": tool("set_gripper", arm=reviewed("arm"), fraction=reviewed("closed_fraction")),
                    "lift": translate([0., 0., .04]),
                    "after_lift": tool("capture_overhead_rgbd"), "lifted": detect("after_lift"),
                    "grasp_evidence": tool("verify_grasp", before_detection_id={"$ref": "before.detection_id"},
                                           lifted_detection_id={"$ref": "lifted.detection_id"},
                                           minimum_lift_m=reviewed("minimum_lift_m"),
                                           maximum_tracking_error_m=reviewed("maximum_tracking_error_m"),
                                           maximum_hand_distance_m=reviewed("maximum_grasp_hand_distance_m"),
                                           maximum_closed_fraction=reviewed("maximum_closed_fraction")),
                    "transfer": translate([0., .02, 0.]),
                    "release": tool("set_gripper", arm=reviewed("arm"), fraction=reviewed("open_fraction")),
                    "withdraw": translate([0., 0., .025]),
                    "after_release": tool("capture_overhead_rgbd"), "released": detect("after_release"),
                    **({"move_after_capture": translate([.005, 0., 0.])} if case == "stale" else {}),
                    "placement_evidence": tool(
                        "verify_placement", grasp_detection_id={"$ref": "lifted.detection_id"},
                        released_detection_id={"$ref": "released.detection_id"},
                        box_interior=reviewed("box_interior"), minimum_margin_m=reviewed("minimum_margin_m"),
                        minimum_open_fraction=reviewed("minimum_open_fraction"),
                        minimum_hand_distance_m=reviewed("minimum_placement_hand_distance_m")),
                })
                graph["meta"] = {"task_setup_sha256": setup_sha256}
                graph["nodes"]["abort"] = {"type": "end", "status": "failure"}
                graph["edges"] = [edge for edge in graph["edges"]
                                  if edge[0] not in ("grasp_evidence", "placement_evidence")]
                graph["conditional_edges"] = {
                    "grasp_evidence": {"router_field": "route", "mapping": {"verified": "transfer",
                                                                          "not_verified": "abort"}},
                    "placement_evidence": {"router_field": "route", "mapping": {"verified": "done",
                                                                              "not_verified": "abort"}},
                }
                placement_routes = graph["conditional_edges"]["placement_evidence"]["mapping"]
                if case == "false success":
                    placement_routes["not_verified"] = "done"
                elif case == "motion after placement":
                    graph["nodes"]["last_move"] = translate([.005, 0., 0.])
                    graph["edges"].append(["last_move", "done"])
                    placement_routes["verified"] = "last_move"
                elif case == "relaxed placement":
                    graph["nodes"]["placement_evidence"]["inputs"]["minimum_margin_m"] = 0.
                elif case == "wrong object":
                    for node in ("before", "lifted"):
                        graph["nodes"][node]["inputs"]["object_name"] = "different block"
                policy = self.policy(station, graph, overhead=camera, reference_perception=mock_stack,
                                     task_setup=setup)
                interactions = Mock()
                policy.interaction_sink = interactions
                self.assertEqual(policy.public_config()["task_setup_sha256"], setup_sha256)
                self.assertEqual((policy._recordings / "input/task-setup.json").read_bytes(), setup_artifact)

                def capture(*args):
                    settled_at = policy._settled_observation["observed_at"]
                    return overhead_bundle(policy._overhead_calibration, settled_at + .005)

                state = feedback(station)
                self.sent.clear()
                with (patch.object(camera, "read", side_effect=capture),
                      patch.object(DepthSnapshot, "age", return_value=.05)):
                    for _ in range(n_packets):
                        _, state = self.dispatch(policy, state)
                    if case == "success":
                        self.complete(policy, state)
                    elif case == "stale":
                        with self.assertRaisesRegex(NodeExecutionError, "current post-motion detection"):
                            self.dispatch(policy, state)
                    elif case in ("false success", "motion after placement"):
                        with self.assertRaisesRegex(PipelineError, "requires a verified placement at the final command cursor"):
                            self.dispatch(policy, state)
                    elif case in ("relaxed placement", "wrong object"):
                        with self.assertRaisesRegex(NodeExecutionError, "use the reviewed task"):
                            self.dispatch(policy, state)
                    else:
                        with self.assertRaises(PipelineError):
                            self.dispatch(policy, state)
                self.assertEqual(len(self.sent), n_packets)
                completion = [event.kwargs for event in interactions.call_args_list
                              if event.kwargs.get("stage") == "graph_complete"]
                if case == "success":
                    self.assertEqual(completion, [{"stage": "graph_complete", "placement_step_id": state["step_id"]}])
                else:
                    self.assertEqual(completion, [])
                path = policy._recordings / "gap-trace/node_data"
                plan = json.loads((path / "grasp_plan/output.json").read_text())
                self.assertAlmostEqual(plan["position_error_m"], 0.)
                if case != "wrong object":
                    grasp = json.loads((path / "grasp_evidence/output.json").read_text())
                    self.assertEqual(grasp["verified"], case != "empty grasp")
                if case in ("success", "outside interior", "false success", "motion after placement"):
                    placed = json.loads((path / "placement_evidence/output.json").read_text())
                    self.assertEqual(placed["verified"], case in ("success", "motion after placement"))
                    if case in ("outside interior", "false success"):
                        self.assertLess(placed["interior_margin_m"], 0)

    def test_marker_surface_evidence_requires_supported_placement_and_clear_hand(self):
        station = "robot-ba8413962083809c"
        calibration_id = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_text())["calibration_id"]
        setup = reviewed_setup(station, calibration_id, arm="left")
        setup.pop("box_interior")
        rotation = {"w": 1., "x": 0., "y": 0., "z": 0.}
        setup.update(object_name="fixture green marker", placement_surface={
            "center": {"x": .35, "y": .20, "z": .15}, "half_extents_m": [.08, .04],
            "orientation": rotation, "contact_tolerance_m": .004,
        })
        policy = self.policy(station, workflow({"read": tool("read_surface_setup")}), task_setup=setup)

        def detect(frame, cursor, center, fraction, hand):
            obb = {"center": dict(zip("xyz", center, strict=True)),
                   "extent": {"x": .035, "y": .007, "z": .007}, "orientation": rotation}
            return ObjectObservation("left", setup["object_name"], frame, cursor, float(cursor), obb, {
                "position_m": hand, "rotation_matrix": np.eye(3).tolist(), "gripper": fraction,
            })

        policy._located["grasp"] = detect("frame1", 1, [.28, .18, .21], .3, [.28, .18, .22])
        policy._verified_grasps["left"] = "grasp"
        policy._overhead_frame = ("frame2", None)
        cases = {
            "supported": ([.35, .20, .157], [.35, .20, .25], 1., True),
            "floating": ([.35, .20, .183], [.35, .20, .25], 1., False),
            "below surface": ([.35, .20, .140], [.35, .20, .25], 1., False),
            "overhanging": ([.41, .20, .157], [.35, .20, .25], 1., False),
            "still held nearby": ([.35, .20, .157], [.35, .20, .16], 1., False),
        }
        with patch.object(policy, "_require_stationary", return_value={"step_id": 2}):
            for case, (center, hand, fraction, expected) in cases.items():
                with self.subTest(case=case):
                    policy._located["released"] = detect("frame2", 2, center, fraction, hand)
                    result = policy.verify_surface_placement("grasp", "released")
                    self.assertEqual(result["verified"], expected)
                    self.assertEqual(policy._placement_verified_step, 2 if expected else None)
        self.assertEqual(self.sent, [])

    def test_published_marker_graph_drives_validated_packets_and_verifies_placement(self):
        station, arm = "robot-ba8413962083809c", "left"
        home = feedback(station)
        baseline = self.policy(station, workflow({"read": tool("read_state")}))
        home_pose = baseline._control.pose_summary(home)[arm]
        hand = np.asarray(home_pose["position_m"])
        tool_orientation = Rotation.from_matrix(home_pose["rotation_matrix"]).as_quat()
        calibration_id = baseline.public_config()["calibration_id"]
        del baseline
        marker = hand + [0., .01, -.025]
        landing_plane = marker + [0., .025, .001]
        identity = {"w": 1., "x": 0., "y": 0., "z": 0.}

        def position(values):
            return dict(zip("xyz", values.tolist(), strict=True))

        def observed_marker(center):
            return {"center": position(center), "extent": {"x": .035, "y": .007, "z": .007},
                    "orientation": identity}

        setup = reviewed_setup(station, calibration_id, arm=arm)
        del setup["box_interior"]
        setup.update(
            object_name="fixture green marker",
            tool_orientation=dict(zip("xyzw", tool_orientation.tolist(), strict=True)),
            placement_surface={"center": position(landing_plane), "half_extents_m": [.08, .04],
                               "orientation": identity, "contact_tolerance_m": .004},
        )
        _, digest = task_setup_snapshot(setup)
        definitions = yam_tools(overhead=True, reference=True, surface_setup=True)
        source = Path(__file__).resolve().parents[1] / "workflows/robohouse-marker-on-keyboard/workflow.json"
        bound = self.root / "bound" / "workflow.json"
        bind_candidate(source, bound, definitions, task_setup_sha256=digest)
        graph = json.loads(bound.read_bytes())
        for outcome in ("placed", "empty grasp", "off keyboard", "missing initial detection"):
            with self.subTest(outcome=outcome):
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                perception = Mock(spec=ReferencePerception)
                lifted = marker + [0., 0., 0. if outcome == "empty grasp" else .04]
                released = landing_plane + [.055 if outcome == "off keyboard" else 0., 0., .007]
                perception.locate.side_effect = list(map(observed_marker, (
                    marker, marker, lifted, released,
                )))
                if outcome == "missing initial detection":
                    perception.locate.side_effect = ReferencePerceptionUnavailable("Fixture marker not detected")
                policy = self.policy(station, graph, overhead=camera, reference_perception=perception,
                                     task_setup=setup)

                def capture(*args):
                    return overhead_bundle(policy._overhead_calibration,
                                           policy._settled_observation["observed_at"] + .005)

                self.sent.clear()
                state = feedback(station)
                if outcome == "missing initial detection":
                    with (patch.object(camera, "read", side_effect=capture),
                          patch.object(DepthSnapshot, "age", return_value=.05),
                          self.assertRaisesRegex(NodeExecutionError, "Fixture marker not detected")):
                        self.dispatch(policy, state)
                    self.assertEqual(self.sent, [])
                    continue
                expected_fractions = [1., 1., 1., .3, .3]
                if outcome != "empty grasp":
                    expected_fractions += [.3, 1., 1.]
                with (patch.object(camera, "read", side_effect=capture),
                      patch.object(DepthSnapshot, "age", return_value=.05)):
                    for _ in expected_fractions:
                        _, state = self.dispatch(policy, state)
                    if outcome == "placed":
                        self.complete(policy, state)
                    else:
                        with self.assertRaisesRegex(PipelineError, "abort.*failure"):
                            self.dispatch(policy, state)

                self.assertEqual(perception.locate.call_count, 3 if outcome == "empty grasp" else 4)
                endpoints = [body["waypoints"][-1] for body in self.sent]
                self.assertEqual([row["left_gripper"] for row in endpoints], expected_fractions)
                for body in self.sent:
                    for point in body["waypoints"]:
                        self.assertEqual(point["right_joints_deg"], home["right_joints_deg"])
                        self.assertEqual(point["right_gripper"], home["right_gripper"])

    def test_marker_rgbd_rejects_depth_bleed_and_ambiguous_layers(self):
        rgb = np.full((180, 320, 3), 155, dtype=np.uint8)
        rgb[49:58, 44:148] = (12, 145, 19)
        depth = np.full(rgb.shape[:2], .900, dtype=np.float32)
        depth[50:58, 44:148] = .865
        camera = {"depth_intrinsics": {"fx": 600., "fy": 600., "ppx": 160., "ppy": 90.,
                                      "coeffs": [0.] * 5},
                  "T_base_camera": {"left": [[1., 0., 0., 0.], [0., -1., 0., 0.],
                                             [0., 0., -1., .900], [0., 0., 0., 1.]]}}
        snapshot = DepthSnapshot(rgb, depth, {"camera": "top"}, {"cameras": {"top": camera}}, b"")
        # A fringe from a green contour can lie on the underlying surface.
        geometry = locate_green_marker(snapshot, "left")
        self.assertAlmostEqual(geometry["center"]["z"], .035, places=5)
        self.assertLess(geometry["extent"]["z"], .001)
        # With no dominant layer, the contour provides inadequate grasp evidence.
        depth[53:58, 44:148] = .900
        with self.assertRaisesRegex(MarkerNotFound, "depth layers"):
            locate_green_marker(snapshot, "left")

    def test_marker_rgbd_resolves_green_pixels_using_native_depth_and_rejects_ambiguity(self):
        station = "robot-ba8413962083809c"
        arm = "left"
        graph = workflow({
            "capture": tool("capture_overhead_rgbd"),
            "marker": tool("locate_overhead_object", frame_id={"$ref": "capture.frame_id"},
                           arm=arm, object_name="green pen"),
        })
        for scene in ("marker", "ambiguous", "missing depth", "square"):
            with self.subTest(scene=scene):
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                policy = self.policy(station, graph, overhead=camera, perception_mode=MARKER_RGBD)
                report = policy._overhead_calibration
                width, height = report["cameras"]["top"]["image_size"]
                rgb = np.full((height, width, 3), 40, dtype=np.uint8)
                native = np.full((height, width), 650, dtype=np.uint16)
                marker_columns = slice(240, 260 if scene == "square" else 340)
                rgb[300:320, marker_columns] = [50, 111, 44]
                native[300:320, marker_columns] = 0 if scene == "missing depth" else 650
                if scene == "ambiguous":
                    rgb[350:370, 240:340] = [50, 111, 44]
                home = feedback(station)
                captured_at = home["observed_at"] + .005
                frame = overhead_bundle(report, captured_at, rgb=rgb, native=native)
                with (patch.object(camera, "read", return_value=frame),
                      patch.object(DepthSnapshot, "age", return_value=.05)):
                    if scene == "marker":
                        self.complete(policy, home)
                    else:
                        with self.assertRaisesRegex(NodeExecutionError, {
                            "ambiguous": "one distinct green marker",
                            "missing depth": "too little measured depth",
                            "square": "expected marker shape",
                        }[scene]):
                            self.dispatch(policy, home)
                self.assertEqual(self.sent, [])
                if scene == "marker":
                    trace = policy._recordings / "gap-trace/node_data/marker/output.json"
                    estimate = json.loads(trace.read_bytes())["obb"]
                    expected = camera.decode(frame, report).measure(289, 309, arm=arm)["point_base_m"]
                    np.testing.assert_allclose([estimate["center"][axis] for axis in "xyz"], expected, atol=.002)
                    self.assertGreater(estimate["extent"]["x"], .035)

    def test_camera_keyboard_setup_resolves_before_the_first_packet(self):
        station = "robot-ba8413962083809c"
        report = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_bytes())
        top = report["cameras"]["top"]
        transform = np.array([[0., -1., 0., .367], [-1., 0., 0., -.23],
                              [0., 0., -1., .94], [0., 0., 0., 1.]])
        top["T_base_camera"]["left"] = transform.tolist()
        setup = reviewed_setup(station, report["calibration_id"], arm="left")
        del setup["box_interior"]
        setup.update(object_name="green marker", placement_surface=OVERHEAD_KEYBOARD,
                     tool_orientation={"x": 1., "y": 0., "z": 0., "w": 0.})
        graph = workflow({
            "capture": tool("capture_overhead_rgbd"),
            "setup": tool("read_surface_setup", frame_id={"$ref": "capture.frame_id"}),
            "locate": tool("locate_overhead_object", frame_id={"$ref": "capture.frame_id"},
                           arm={"$ref": "setup.arm"}, object_name={"$ref": "setup.object_name"}),
            "open": tool("set_gripper", arm={"$ref": "setup.arm"}, fraction={"$ref": "setup.open_fraction"}),
        })
        width, height = top["image_size"]
        for scene in ("keyboard", "unreachable approach", "missing keyboard", "obstructed keyboard",
                      "low pen", "pads above pen", "release outside workspace"):
            with self.subTest(scene=scene):
                # Retain the original unreachable approach as a rejection case.
                # The passing synthetic layout is closer with the opposite wrist yaw.
                transform[1, 3] = -.02 if scene == "keyboard" else -.23
                top["T_base_camera"]["left"] = transform.tolist()
                setup["tool_orientation"] = dict(x=0., y=1., z=0., w=0.) if scene == "keyboard" else dict(
                    x=1., y=0., z=0., w=0.)
                setup["grasp_offset_m"] = [0., 0., .020 if scene == "pads above pen" else .004]
                setup["release_offset_m"] = [0., -.2 if scene == "release outside workspace" else 0., .03]
                graph["meta"] = {"task_setup_sha256": task_setup_snapshot(setup)[1]}
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                policy = self.policy(station, graph, overhead=camera, perception_mode=MARKER_RGBD,
                                     task_setup=setup, cameras=report["cameras"])
                rgb = np.full((height, width, 3), 210, dtype=np.uint8)
                native = np.full((height, width), 900, dtype=np.uint16)
                rgb[299:385, 206:216] = [50, 111, 44]
                if scene in ("low pen", "pads above pen"):
                    # Measured top around 15 mm in the arm frame, 30 mm minimum TCP.
                    native[299:385, 206:216] = 925
                if scene != "missing keyboard":
                    rgb[204:300, 342:640] = [35, 37, 40]
                    # A narrow dark object touching the far edge must stay out
                    # of the extracted keyboard footprint.
                    rgb[292:430, 590:610] = [33, 33, 33]
                if scene == "obstructed keyboard":
                    native[229:260, 425:459] = 850
                state = feedback(station)
                frame = overhead_bundle(report, state["observed_at"] + .005, rgb=rgb, native=native)
                self.sent.clear()
                with (patch.object(camera, "read", return_value=frame),
                      patch.object(DepthSnapshot, "age", return_value=.05)):
                    if scene == "keyboard":
                        self.dispatch(policy, state)
                        surface = policy._observed_surface
                        self.assertAlmostEqual(surface["center"]["z"], .04, delta=.003)
                        self.assertGreater(surface["half_extents_m"][0], .13)
                        self.assertGreater(surface["half_extents_m"][1], .045)
                        trace = policy._recordings / "gap-trace/node_data/setup/output.json"
                        pose = json.loads(trace.read_bytes())["placement_tool_orientation"]
                        self.assertAlmostEqual(abs(pose["y"]), 2 ** -.5, places=3)
                        self.assertEqual(camera.read.call_count, 1)
                        self.assertEqual(len(self.sent), 1)
                    else:
                        with self.assertRaisesRegex(NodeExecutionError, {
                            "unreachable approach": "Cannot plan the approach",
                            "missing keyboard": "one keyboard-shaped region",
                            "obstructed keyboard": "obstruction",
                            "low pen": "grasp target is outside",
                            "pads above pen": "gripper pads",
                            "release outside workspace": "release target is outside",
                        }[scene]):
                            self.dispatch(policy, state)
                        self.assertEqual(self.sent, [])

    def run_marker_events(self, policy, state, *, lose_lease=False):
        """Drive the real controller with the two distinct sources of hardware feedback."""
        station = state["jetson_id"]
        api = self.api(station)
        runner = RunnerController(api, robot_id=station)
        runner._session_id, runner._provider = "offline", policy
        runner._run_duration_s = 60

        def event(kind, **payload):
            runner._handle_event({
                "schema_version": SCHEMA_VERSION, "session_id": "offline",
                "episode_id": state["episode_id"], "timestamp": time.time(),
                "type": kind, "payload": payload,
            })

        def monitor(*_):
            # The public monitor supplies safety and joint positions, never a lease.
            values = {k: v for k, v in state.items() if k not in ("episode_id", "lease_id", "step_id")}
            return {**values, "observed_at": time.time(), "mode": "API_ACTIVE",
                    "safety": {"ok": True, "estop_engaged": False, "contact_count": 0}}

        def observe():
            runner.update_monitor_observation(monitor())
            event("observation", **{k: v for k, v in state.items() if k not in ("safety", "source", "jetson_id")})

        def session(*_):
            return {"status": "running", "episode_id": state["episode_id"],
                    "lease_id": "new-lease" if lose_lease and state["step_id"] else state["lease_id"],
                    "latest_observation_step": state["step_id"], "active_trajectory": None}

        with (patch.object(api, "get_session", side_effect=session),
              patch.object(api, "get_robot_observation", side_effect=monitor),
              patch.object(runner, "stop") as stopped):
            event("queue_update", position=1)
            event("lifecycle", state="preparing", reason="jetson_leased")
            event("lifecycle", state="running", reason="first_observation", lease_id=state["lease_id"])
            observe()
            for index in range(32):
                if stopped.called:
                    break
                self.assertEqual(len(self.sent), index + 1)
                packet = self.sent[-1]
                self.assertEqual(packet["lease_id"], state["lease_id"])
                self.assertEqual(packet["episode_id"], state["episode_id"])
                self.assertEqual(packet["waypoints"][0]["step_id"], state["step_id"])
                trajectory = packet["trajectory_id"]
                event("trajectory_result", trajectory_id=trajectory, status="accepted", reported_at=time.time())
                for point in packet["waypoints"]:
                    event("trajectory_progress", trajectory_id=trajectory, step_id=point["step_id"],
                          executed_at=time.time())
                final = packet["waypoints"][-1]
                state.update(final)
                state.update(homed=False, step_id=final["step_id"] + 1, observed_at=time.time())
                observe()
                self.assertEqual(len(self.sent), index + 1, "Advanced before correlated completion")
                event("trajectory_result", trajectory_id=trajectory, status="completed",
                      reported_at=time.time(), step_id=final["step_id"])
            stopped.assert_called_once_with("policy_complete")
            self.assertEqual(runner._packets_submitted, len(self.sent))
            self.assertEqual(runner._run_metrics["confirmed_waypoints"], state["step_id"])

    def test_marker_route_checked_from_home_through_withdrawal_before_first_packet(self):
        station = "robot-ba8413962083809c"
        report = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_bytes())
        # Rounded Robo-house image geometry with synthetic alternate marker heights.
        marker = {"center": dict(x=.275, y=-.0753, z=.00745),
                  "extent": dict(x=.059, y=.0123, z=.00693),
                  "orientation": dict(x=0., y=0., z=.756973693, w=-.653445352)}
        keyboard = {"center": dict(x=.3497, y=-.46547, z=.02652),
                    "half_extents_m": [.1436, .06615], "contact_tolerance_m": .012,
                    "orientation": dict(x=-.00431987, y=-.00156847, z=-.69038127, w=.72343111)}
        definitions = yam_tools(overhead=True, reference=True, surface_setup=True)
        source = Path(__file__).resolve().parents[1] / "workflows/robohouse-marker-on-keyboard/workflow.json"
        for case, expected in (("table", "grasp target"), ("center", "release"),
                               ("short withdrawal", "withdraw"), ("overhang", "overhang"),
                               ("clearance", "gripper could intersect"), ("crooked", "misaligned"),
                               ("near edge", None), ("runner", None), ("lease changed", "Session changed"),
                               ("pitch", None), ("pitch reverse", "release"), ("pitch insufficient", "center"),
                               ("pitch support", "support"), ("pitch low", "center"),
                               ("pitch missed", "misaligned"), ("pitch thin", "opening"),
                               ("pitch deeper", None), ("pitch below workspace", "grasp target")):
            with self.subTest(case=case):
                setup = reviewed_setup(station, report["calibration_id"], arm="left")
                del setup["box_interior"]
                setup.update(object_name="green marker", placement_surface=OVERHEAD_KEYBOARD,
                             tool_orientation=dict(x=0.7569736930210205, y=0.6534453520181454, z=0., w=0.),
                             grasp_offset_m=[0., 0., .005], lift_offset_m=[0., 0., .075],
                             approach_offset_m=[0., 0., .075], open_fraction=.55, minimum_open_fraction=.5,
                             maximum_closed_fraction=.35, closed_fraction=.18)
                marker["center"]["z"] = .00745 if case == "table" else .04245
                setup["release_offset_m"] = [0., 0., .03]
                setup["withdraw_offset_m"] = [0., 0., .08]
                if case not in ("center", "table"):
                    setup["release_offset_m"][:2] = [-.04518, .07066]
                    setup["withdraw_offset_m"][:2] = [-.04518, .07066]
                    setup["placement_roll_rad"] = math.radians(-5 if case == "short withdrawal" else -15)
                    setup["release_offset_m"][2] = .020 if case == "clearance" else .035
                    if case == "overhang":
                        setup["release_offset_m"][1] = .11
                    if case == "crooked":
                        setup["tool_orientation"] = dict(x=1., y=0., z=0., w=0.)
                if case.startswith("pitch"):
                    # Below the 20.50 mm vertical floor. Model a thicker barrel on a flat support.
                    marker["center"]["z"] = .0204
                    marker["extent"].update(y=.0123, z=.0145)
                    setup.update(pickup_pitch_limit_rad=-.4, pickup_surface_max_z_m=.006,
                                 grasp_offset_m=[0., 0., .010])
                    setup["release_offset_m"][2] = .044
                    if case == "pitch reverse":
                        setup["pickup_pitch_limit_rad"] = .4
                    if case == "pitch insufficient":
                        setup["pickup_pitch_limit_rad"] = .1
                    if case == "pitch support":
                        setup["pickup_surface_max_z_m"] = .014
                    if case == "pitch low":
                        marker["center"]["z"] = .011
                        marker["extent"]["z"] = .00734
                        setup["grasp_offset_m"][2] = .020
                    if case == "pitch missed":
                        setup["placement_roll_rad"] = 0.
                        setup["tool_orientation"] = dict(x=1., y=0., z=0., w=0.)
                    if case == "pitch deeper":
                        marker["center"]["z"] = .019
                        marker["extent"].update(y=.0165, z=.017)
                        setup.update(pickup_pitch_limit_rad=-.5, pickup_surface_max_z_m=.0021,
                                     grasp_offset_m=[0., 0., .0112])
                        setup["release_offset_m"][2] = .052
                    if case == "pitch below workspace":
                        marker["center"]["z"] = .01999
                    if case == "pitch thin":
                        marker["extent"]["y"] = .004
                bound = self.root / case / "workflow.json"
                bind_candidate(source, bound, definitions, task_setup_sha256=task_setup_snapshot(setup)[1])
                graph = json.loads(bound.read_bytes())
                camera = ApiDepth("https://offline.invalid", robot_id=station)
                policy = self.policy(station, graph, overhead=camera, perception_mode=MARKER_RGBD, task_setup=setup)
                state = feedback(station)
                initial = np.radians(state["left_joints_deg"] + state["right_joints_deg"])
                events = []
                policy.interaction_sink = lambda kind, message, **details: events.append(details)
                self.sent.clear()

                def capture(*args):
                    return overhead_bundle(report, policy._settled_observation["observed_at"] + .005)

                # Synthetic detections only. The GaP graph and all motion planning, packet
                # serialization, measured-step correlation and outcome checks are real.
                lifted = {**marker, "center": {**marker["center"], "z": marker["center"]["z"]
                                               + setup["lift_offset_m"][2] - setup["grasp_offset_m"][2]}}
                placed = {**marker, "center": dict(x=.30452, y=-.39481, z=.02652 + marker["extent"]["z"]),
                          "orientation": keyboard["orientation"]}
                with (patch.object(camera, "read", side_effect=capture),
                      patch.object(DepthSnapshot, "age", return_value=.05),
                      patch("blupe_gap.policy.locate_green_marker", side_effect=[marker, marker, marker, lifted, placed]),
                      patch("blupe_gap.policy.measure_keyboard_surface", return_value=keyboard)):
                    if case == "lease changed":
                        with self.assertRaisesRegex(NodeExecutionError, expected):
                            self.run_marker_events(policy, state, lose_lease=True)
                        self.assertEqual(len(self.sent), 1)
                        self.assertEqual(events[-1]["stage"], "graph_failed")
                    elif expected:
                        with self.assertRaisesRegex(NodeExecutionError, expected):
                            self.run_marker_events(policy, state)
                        self.assertEqual(self.sent, [])
                        np.testing.assert_allclose(policy._control.ik.data.qpos[:12], initial, atol=1e-9)
                    else:
                        if case in ("runner", "pitch", "pitch deeper"):
                            self.run_marker_events(policy, state)
                            if case.startswith("pitch"):
                                chosen = next(e["pickup_pitch_rad"] for e in events if "pickup_pitch_rad" in e)
                                self.assertLess(chosen, 0.)
                                self.assertGreaterEqual(chosen, setup["pickup_pitch_limit_rad"])
                                # Reconstruct the actual serialized closing waypoint, independently
                                # of the requested pose. Both pads must span the observed center.
                                point = next(pt for p in self.sent for pt in p["waypoints"]
                                             if pt["left_gripper"] == setup["closed_fraction"])
                                control = policy._control
                                control.ik._forward(np.radians(point["left_joints_deg"] + point["right_joints_deg"]))
                                position, matrix = control.ik._poses()[0]
                                z = (position - control.bases[0])[2]
                                self.assertGreaterEqual(z, control.bounds[0][0, 2])
                                for low, high in _pad_heights(control, z, matrix, (point["left_gripper"],)):
                                    self.assertLess(low, marker["center"]["z"])
                                    self.assertGreater(high, marker["center"]["z"])
                        else:
                            for _ in range(32):
                                try:
                                    _, state = self.dispatch(policy, state)
                                except PolicyComplete:
                                    break
                            else:
                                self.fail("Marker workflow did not terminate")
                        self.assertEqual(policy.public_config()["graph_stage"], "graph_complete")
                        self.assertEqual(events[-1]["placement_step_id"], state["step_id"])
                        self.assertEqual(camera.read.call_count, 4)
                        points = [pt for packet in self.sent for pt in packet["waypoints"]]
                        self.assertEqual([pt["step_id"] for pt in points], list(range(len(points))))
                        self.assertTrue(all(pt["right_joints_deg"] == state["right_joints_deg"] and
                                            pt["right_gripper"] == state["right_gripper"] for pt in points))
                        self.assertEqual(min(pt["left_gripper"] for pt in points), .18)
                        self.assertEqual(points[-1]["left_gripper"], .55)

    def test_stop_during_route_check_restores_measured_seed(self):
        station = "robot-ba8413962083809c"
        policy = self.policy(station, workflow({"read": tool("read_state")}))
        state = feedback(station)
        control = policy._control
        original, _, poses = control.observe(state)
        origin, rotation = poses[0]
        setup = {"arm": "left",
                 "tool_orientation": dict(zip("xyzw", Rotation.from_matrix(rotation).as_quat(), strict=True))}
        targets = {"approach": origin - control.bases[0] + np.array([.02, 0., 0.])}
        checks = 0

        def check():
            nonlocal checks
            checks += 1
            if checks == 3:
                self.assertFalse(np.allclose(control.ik._poses()[0][0], origin))
                policy.request_stop()
            policy._check_cancelled()

        with self.assertRaisesRegex(RuntimeError, "stopped"):
            check_marker_route(control, state, setup, targets, check)
        np.testing.assert_allclose(control.ik.data.qpos[control.ik.qpos_indices], original)
        self.assertEqual(self.sent, [])

    def test_reach_summary_cannot_combine_one_arms_height_and_the_others_horizontal_range(self):
        left = {"centers_in_xy_bounds": True, "marker_top_m": .01834, "marker_center_m": {"z": .011},
                "vertical_pad_floor_m": .0205, "pad_midpoint_floor_m": .014269, "pitch_center_floor_m": .0176}
        right = {**left, "centers_in_xy_bounds": False, "marker_top_m": .04, "marker_center_m": {"z": .029}}
        reason, message = describe_reach({"left": left, "right": right})
        self.assertEqual(reason, "below_center_reach")
        self.assertIn("left arm", message)
        self.assertIn("6.6 mm", message)
        self.assertIn("Neither arm", describe_reach({"left": left, "right": left})[1])
        raised = {**left, "marker_center_m": {"z": .019}, "marker_top_m": .028}
        self.assertEqual(describe_reach({"left": raised, "right": right})[0], "tilted_grasp_review")
        self.assertEqual(describe_reach({"left": right, "right": right})[0], "horizontal_bounds")
        right["centers_in_xy_bounds"] = True
        self.assertEqual(describe_reach({"left": left, "right": right})[0], "missing_grasp")

    def test_keyboard_roll_is_explicit_finite_bounded_and_setup_bound(self):
        station = "robot-ba8413962083809c"
        calibration = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_bytes())["calibration_id"]
        setup = reviewed_setup(station, calibration, arm="left")
        with self.assertRaises(ValueError):
            validate_task_setup({**setup, "placement_roll_rad": .1}, robot_id=station, calibration_id=calibration)
        del setup["box_interior"]
        setup["placement_surface"] = OVERHEAD_KEYBOARD
        original = task_setup_snapshot(setup)[1]
        for roll in (-.5, -.1, 0., .1, .5):
            rolled = {**setup, "placement_roll_rad": roll}
            validate_task_setup(rolled, robot_id=station, calibration_id=calibration)
            self.assertNotEqual(task_setup_snapshot(rolled)[1], original)
        for roll in (-.50000001, .50000001, None, True, "0", float("nan"), float("inf")):
            with self.subTest(roll=roll), self.assertRaises(ValueError):
                validate_task_setup({**setup, "placement_roll_rad": roll}, robot_id=station, calibration_id=calibration)

    def test_pitch_range_requires_centered_keyboard_setup_and_reviewed_support(self):
        station = "robot-ba8413962083809c"
        calibration = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_bytes())["calibration_id"]
        setup = reviewed_setup(station, calibration)
        extras = dict(pickup_pitch_limit_rad=.4, pickup_surface_max_z_m=.006, placement_roll_rad=0.)
        with self.assertRaises(ValueError):
            validate_task_setup({**setup, **extras}, robot_id=station, calibration_id=calibration)
        del setup["box_interior"]
        setup.update(placement_surface=OVERHEAD_KEYBOARD, **extras)
        digest = task_setup_snapshot(setup)[1]
        for angle in (-.5, -.001, 0., .001, .5):
            candidate = {**setup, "pickup_pitch_limit_rad": angle}
            validate_task_setup(candidate, robot_id=station, calibration_id=calibration)
            self.assertNotEqual(task_setup_snapshot(candidate)[1], digest)
        for key in extras:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_task_setup({k: v for k, v in setup.items() if k != key},
                                    robot_id=station, calibration_id=calibration)
        for key, bad in (("pickup_pitch_limit_rad", [-.50000001, .50000001, None, True, "0", math.nan, math.inf]),
                         ("pickup_surface_max_z_m", [None, False, "0", math.nan, -math.inf]),
                         ("grasp_offset_m", [[0., .001, .01], [.001, 0., .01]])):
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate_task_setup({**setup, key: value}, robot_id=station, calibration_id=calibration)

    def test_reviewed_setup_rejects_motion_on_the_other_arm(self):
        station = "yam-1"
        calibration_id = json.loads((FIXTURES / "roboharness-yam1-calibration.json").read_text())["calibration_id"]
        setup = reviewed_setup(station, calibration_id, arm="right")
        graph = workflow({"setup": tool("read_task_setup"),
                          "move": tool("set_gripper", arm="left", fraction=.3)})
        policy = self.policy(station, graph, task_setup=setup)
        with self.assertRaisesRegex(NodeExecutionError, "must use the reviewed task arm"):
            self.dispatch(policy, feedback(station))
        self.assertEqual(self.sent, [])

    def test_leased_home_requires_independent_station_safety_before_gap_dispatch(self):
        # Robo-house sends the matched Home event and station safety separately.
        # Exercise the pinned runner's reconciliation, not a synthetic merge.
        station = "robot-ba8413962083809c"
        for issue in ("missing", "stale", "estop", "contact", "lease changed", "ready"):
            with self.subTest(issue=issue):
                policy = self.policy(station, workflow({"open": tool("set_gripper", arm="left", fraction=1.)}))
                homes = []
                policy.home_feedback_sink = homes.append
                leased = feedback(station)
                for key in ("safety", "source", "jetson_id"):
                    leased.pop(key)
                monitor = {**feedback(station), "mode": "API_ACTIVE",
                           "safety": {"ok": True, "estop_engaged": False, "contact_count": 0}}
                for key in ("lease_id", "episode_id", "step_id"):
                    monitor.pop(key)
                if issue == "missing":
                    monitor.pop("safety")
                elif issue == "stale":
                    monitor["observed_at"] = leased["observed_at"] - .1
                elif issue == "estop":
                    monitor["safety"]["estop_engaged"] = True
                elif issue == "contact":
                    monitor["safety"]["contact_count"] = 1
                api = self.api(station)
                runner = RunnerController(api, robot_id=station)
                runner._status, runner._session_id, runner._provider = "running", "offline", policy
                runner._episode_id, runner._lease_id = leased["episode_id"], leased["lease_id"]
                runner.update_monitor_observation(monitor)
                session = {"status": "running", "episode_id": runner._episode_id,
                           "lease_id": "changed" if issue == "lease changed" else runner._lease_id,
                           "latest_observation_step": 0, "active_trajectory": None}
                with patch.object(api, "get_session", return_value=session), \
                     patch.object(api, "get_robot_observation", return_value=monitor), \
                     patch("remote_yam.controller.FEEDBACK_WAIT_S", .2):
                    if issue in ("missing", "stale", "estop", "contact"):
                        with self.assertRaisesRegex(RuntimeError, "Hardware feedback blocked"):
                            runner._observation({}, leased)
                        self.assertEqual(homes, [])
                        self.assertIsNone(policy._thread)
                    elif issue == "lease changed":
                        with self.assertRaisesRegex(NodeExecutionError, "Session changed"):
                            runner._observation({}, leased)
                    else:
                        runner._observation({}, leased)
                        self.assertEqual(runner._packets_submitted, 1)
                        self.assertEqual(len(homes), 1)
                        self.assertEqual(homes[0]["observed_at"], leased["observed_at"])
                        self.assertEqual(len(self.sent), 1)
                        packet = self.sent.pop()
                        self.assertEqual(packet["lease_id"], leased["lease_id"])
                        self.assertEqual(packet["episode_id"], leased["episode_id"])
                        self.assertEqual(packet["waypoints"][-1]["left_gripper"], 1.)
                self.assertEqual(self.sent, [])

    def test_requires_fresh_admitted_matched_home_and_calibration(self):
        for station in STATIONS:
            graph = workflow({"close": tool("set_gripper", arm="left", fraction=0)})
            with self.assertRaisesRegex(ValueError, "calibration ID"):
                self.policy(station, graph, calibration_id="incorrect")
            if station != "yam-1":
                old_report = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_text())
                with self.assertRaisesRegex(ValueError, "calibration does not match the saved profile"):
                    self.policy(station, graph, model_joint_calibration=old_report["model_joint_calibration"])
            for bad in (
                {"source": "simulation"}, {"observed_at": time.time() - 3},
                {"settled": False}, {"homed": False}, {"safety": {"ok": False}},
                {"lease_id": None}, {"episode_id": None}, {"jetson_id": "other"},
                {"left_joints_deg": [0] * 5}, {"right_gripper": None},
            ):
                with self.subTest(station=station, bad=bad):
                    policy = self.policy(station, graph)
                    with self.assertRaises((ValueError, RuntimeError)):
                        self.dispatch(policy, {**feedback(station), **bad})
        self.assertEqual(self.sent, [])

    def test_unsafe_or_invalid_workflow_rejected_before_any_tool_runs(self):
        station = "yam-1"
        cases = [
            (workflow({"unsupported": tool("not_registered")}), ValueError),
            (workflow({"bad_input": tool("set_gripper", arm="left")}), ValueError),
            (workflow({"script": {"type": "script", "script": "../untrusted.py"}}), ValueError),
            ({"version": 3, "nodes": {"done": {"type": "end", "status": "success"}}, "edges": []},
             GraphValidationError),
        ]
        for graph, error in cases:
            with self.subTest(graph=graph), self.assertRaises(error):
                self.policy(station, graph)
        self.assertEqual(self.sent, [])

    def test_wrong_completion_stop_and_timeout_cannot_dispatch_next_packet(self):
        station = "yam-1"
        graph = workflow({
            "first": tool("set_gripper", arm="left", fraction=0),
            "second": tool("set_gripper", arm="right", fraction=0),
        })
        state = feedback(station)
        policy = self.policy(station, graph)
        packet = policy.build_trajectory("offline fixture", state, 0)
        with self.assertRaisesRegex(ValueError, "lease/cursor"):
            policy.trajectory_completed({**state, "lease_id": "other", "step_id": len(packet)}, len(packet))
        with self.assertRaisesRegex(RuntimeError, "cursor"):
            policy.build_trajectory("offline fixture", state, 0)
        with self.assertRaisesRegex(RuntimeError, "joint_settle_timeout"):
            policy.trajectory_failed("joint_settle_timeout", "synthetic failure")
        with self.assertRaisesRegex(RuntimeError, "joint_settle_timeout"):
            policy.build_trajectory("offline fixture", state, 0)
        self.assertEqual(self.sent, [])

        stopped = self.policy(station, graph)
        stopped.request_stop()
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            stopped.build_trajectory("offline fixture", state, 0)

    def test_transport_writes_are_single_attempt_even_on_timeout_or_bad_response(self):
        station = "yam-1"
        state = feedback(station)
        policy = self.policy(station, workflow({"close": tool("set_gripper", arm="left", fraction=0)}))
        packet = policy.build_trajectory("offline fixture", state, 0)
        for reply in (TimeoutError("synthetic transport timeout"), io.BytesIO(b"not JSON")):
            with self.subTest(reply=reply):
                api = self.api(station)
                runner = RunnerController(api, robot_id=station)
                runner._status = "running"
                runner._provider = policy
                runner._session_id = "offline"
                runner._episode_id = state["episode_id"]
                runner._lease_id = state["lease_id"]
                with patch("remote_yam.session.request.urlopen",
                           side_effect=[reply, AssertionError("repeated motion POST")]) as wire:
                    with self.assertRaises(SessionAPIError):
                        runner._dispatch_trajectory(
                            lambda *_: packet, policy, "offline fixture", state, "offline",
                            state["episode_id"], state["lease_id"], 0,
                        )
                    self.assertEqual(wire.call_count, 1)


if __name__ == "__main__":
    unittest.main()
