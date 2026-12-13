"""Exercise the generated workflow against non-actuating, deterministic tool fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gap_core.errors import PipelineError
from gap_core.tools import ToolRegistry

from blupe_gap.author import bind_candidate
from blupe_gap.policy import yam_tools
from blupe_gap.task_setup import task_setup_snapshot
from blupe_gap.workflow import execute_workflow, prepare_workflow

CANDIDATE = Path(__file__).resolve().parents[1] / "workflows/robohouse-block-in-box/workflow.json"
MARKER_CANDIDATE = CANDIDATE.parent.parent / "robohouse-marker-on-keyboard/workflow.json"
CENTER = {"x": .35, "y": -.03, "z": .21}
BOX_CENTER = {"x": .34, "y": .06, "z": .20}
TIP = {"w": 1., "x": 0., "y": 0., "z": 0.}
SETUP = {
    "robot_id": "robot-ba8413962083809c", "calibration_id": "synthetic-fixture", "arm": "right",
    "object_name": "fixture block", "approach_offset_m": [0.,0.,.035], "grasp_offset_m": [0.,0.,.005],
    "lift_offset_m": [0.,0.,.075], "tool_orientation": TIP, "closed_fraction": .05, "open_fraction": 1.,
    "minimum_lift_m": .02, "maximum_tracking_error_m": .005, "maximum_grasp_hand_distance_m": .02,
    "maximum_closed_fraction": .10, "release_offset_m": [0.,0.,.06], "withdraw_offset_m": [0.,0.,.09],
    "box_interior": {"center": BOX_CENTER, "extent": {"x":.04,"y":.03,"z":.025},"orientation":TIP},
    "minimum_margin_m": .003, "minimum_open_fraction": .80, "minimum_placement_hand_distance_m": .02,
}
MARKER_SETUP = {
    **{key: value for key, value in SETUP.items() if key != "box_interior"},
    "object_name": "fixture green marker",
    "placement_surface": {
        "center": BOX_CENTER, "half_extents_m": [.08, .04], "orientation": TIP,
        "contact_tolerance_m": .005,
    },
}
PHASES = {
    tuple(SETUP["approach_offset_m"]): "approach",
    tuple(SETUP["grasp_offset_m"]): "grasp",
    tuple(SETUP["lift_offset_m"]): "lift",
    tuple(SETUP["release_offset_m"]): "release",
    tuple(SETUP["withdraw_offset_m"]): "withdraw",
}


def check(bound, digest, rejected_by, *, marker=False):
    task_setup = MARKER_SETUP if marker else SETUP
    tools = ToolRegistry()
    definitions = yam_tools(overhead=True, reference=True, task_setup=True, surface_setup=marker)
    events = []
    adjustment_count = {phase: 0 for phase in PHASES.values()}
    active_phase = None
    current_capture = None
    captures = []

    def setup(frame_id=None):
        if marker:
            assert frame_id == current_capture and frame_id is not None
        events.append("setup")
        return {**task_setup, "placement_tool_orientation": task_setup["tool_orientation"]} if marker else task_setup

    def capture():
        nonlocal current_capture
        current_capture = "frame-" + str(len(captures))
        captures.append(current_capture)
        events.append("capture")
        return {"frame_id": current_capture}

    def locate(frame_id, arm, object_name):
        assert (frame_id, arm, object_name) == (current_capture, task_setup["arm"], task_setup["object_name"])
        events.append("locate")
        return {"detection_id": frame_id, "arm": arm, "obb": {"center": CENTER}}

    def plan(arm, target_position_m, offset_m, target_orientation):
        nonlocal active_phase
        assert arm == SETUP["arm"] and target_orientation == TIP
        active_phase = PHASES[tuple(offset_m)]
        wanted = BOX_CENTER if active_phase in ("release", "withdraw") else CENTER
        assert target_position_m == wanted
        return {"delta_m": [.01, 0., 0.], "rotation_vector_rad": [0., 0., 0.],
                "at_target": adjustment_count[active_phase] >= 2}

    def adjust(arm, delta_m, rotation_vector_rad):
        assert arm == SETUP["arm"] and delta_m == [.01,0.,0.] and rotation_vector_rad == [0.,0.,0.]
        adjustment_count[active_phase] += 1
        events.append(active_phase)
        return {}

    def gripper(arm, fraction):
        assert arm == SETUP["arm"] and fraction in (.05, 1.)
        events.append("close" if fraction == .05 else "open")
        return {}

    def verify_grasp(before_detection_id, lifted_detection_id, minimum_lift_m,
                     maximum_tracking_error_m, maximum_hand_distance_m, maximum_closed_fraction):
        assert before_detection_id == captures[-2] and lifted_detection_id == captures[-1]
        assert minimum_lift_m == SETUP["minimum_lift_m"]
        assert maximum_tracking_error_m == SETUP["maximum_tracking_error_m"]
        assert maximum_hand_distance_m == SETUP["maximum_grasp_hand_distance_m"]
        assert maximum_closed_fraction == SETUP["maximum_closed_fraction"]
        events.append("verify_grasp")
        return {"route": "not_verified" if rejected_by == "grasp" else "verified"}

    def verify_placement(grasp_detection_id, released_detection_id, box_interior, minimum_margin_m,
                         minimum_open_fraction, minimum_hand_distance_m):
        assert grasp_detection_id == captures[-2] and released_detection_id == captures[-1]
        assert box_interior == SETUP["box_interior"] and minimum_margin_m == SETUP["minimum_margin_m"]
        assert minimum_open_fraction == SETUP["minimum_open_fraction"]
        assert minimum_hand_distance_m == SETUP["minimum_placement_hand_distance_m"]
        events.append("verify_placement")
        return {"route": "not_verified" if rejected_by == "placement" else "verified"}

    def verify_surface_placement(grasp_detection_id, released_detection_id):
        assert grasp_detection_id == captures[-2] and released_detection_id == captures[-1]
        events.append("verify_placement")
        return {"route": "not_verified" if rejected_by == "placement" else "verified"}

    implementations = {
        "capture_overhead_rgbd": capture, "locate_overhead_object": locate,
        "plan_pose_step": plan, "adjust_pose": adjust, "set_gripper": gripper,
        "verify_grasp": verify_grasp,
    }
    if marker:
        implementations.update(read_surface_setup=setup, verify_surface_placement=verify_surface_placement)
    else:
        implementations.update(read_task_setup=setup, verify_placement=verify_placement)

    class FixtureClient:
        bundle_name = "local-fixture"

        def call(self, name, **inputs):
            return implementations[name.removeprefix("yam.")](**inputs)

    client = FixtureClient()
    for name in implementations:
        tool = "yam." + name
        tools.register_rpc(tool, client, schema=definitions.get(tool).schema)

    graph = prepare_workflow(bound, tools, task_setup_sha256=digest)
    failure = None
    try:
        execute_workflow(graph, tools, bound.parent / (rejected_by or "success"))
    except PipelineError as exc:
        failure = str(exc)
    if rejected_by is None and failure:
        raise RuntimeError(failure)
    if rejected_by and failure != "workflow terminated at end node 'abort' (failure)":
        raise RuntimeError(f"Expected a safe {rejected_by} failure, got {failure}")
    first_steps = (["capture", "setup", "locate", "open"] if marker
                   else ["setup", "open", "capture", "locate"])
    required = [*first_steps, "approach","approach","grasp","grasp",
                "capture","locate","close","lift","lift","capture","locate","verify_grasp"]
    if rejected_by != "grasp":
        required += ["release","release","open","withdraw","withdraw","capture","locate","verify_placement"]
    if events != required:
        raise RuntimeError(f"Unexpected {rejected_by or 'success'} route: {events}")


class GeneratedWorkflowTest(unittest.TestCase):
    def test_candidate_requires_setup_and_checks_grasp_and_placement(self):
        definitions = yam_tools(overhead=True, reference=True, task_setup=True)
        _, digest = task_setup_snapshot(SETUP)
        with self.assertRaisesRegex(ValueError, "needs the reviewed task setup"):
            prepare_workflow(CANDIDATE, definitions, task_setup_sha256=digest)
        with TemporaryDirectory() as root:
            bound = Path(root) / "workflow.json"
            bind_candidate(CANDIDATE, bound, definitions, task_setup_sha256=digest)
            for scenario in (None, "grasp", "placement"):
                with self.subTest(case=scenario or "success"):
                    check(bound, digest, scenario)

    def test_marker_candidate_runs_and_stops_on_failed_checks(self):
        definitions = yam_tools(overhead=True, reference=True, surface_setup=True)
        _, digest = task_setup_snapshot(MARKER_SETUP)
        with self.assertRaisesRegex(ValueError, "needs the reviewed task setup"):
            prepare_workflow(MARKER_CANDIDATE, definitions, task_setup_sha256=digest)
        with TemporaryDirectory() as root:
            bound = Path(root) / "workflow.json"
            bind_candidate(MARKER_CANDIDATE, bound, definitions, task_setup_sha256=digest)
            for scenario in (None, "grasp", "placement"):
                with self.subTest(case=scenario or "success"):
                    check(bound, digest, scenario, marker=True)
