"""Exercise parsed GaP workflows through the actual YAM packet generator and serializer."""
import io
from itertools import product
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation
from gap_core.errors import GraphValidationError, NodeExecutionError
from remote_yam.controller import RunnerController
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.roboharness_control import MAX_JOINT_STEP_RAD
from remote_yam.session import MAX_WAYPOINTS_PER_PACKET, SessionAPIError
from remote_yam.providers import PolicyComplete

from blupe_gap.policy import GraphAsPolicy
from blupe_gap.transport import GaPSessionAPI

FIXTURES = Path(__file__).resolve().parents[1] / ".deps/blupe/codex-runner/tests/fixtures"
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
            self.sent.append(json.loads(req.data))
            return io.BytesIO(b'{"accepted":true}')

        network = patch("remote_yam.session.request.urlopen", side_effect=wire)
        network.start()
        self.addCleanup(network.stop)

    def policy(self, station, graph, **report_changes):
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
        )

        def stop_and_join():
            policy.request_stop()
            if policy._thread is not None:
                policy._thread.join(2)
                self.assertFalse(policy._thread.is_alive())

        self.addCleanup(stop_and_join)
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
