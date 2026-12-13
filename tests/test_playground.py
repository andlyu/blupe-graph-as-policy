"""Exercise the native playground routes without a robot or provider connection."""

from contextlib import contextmanager, ExitStack, redirect_stderr
import hashlib
import io
from itertools import product
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch

from gap.skills import SkillsRegistry
from gap_core.tools import ToolRegistry
import numpy as np
from PIL import Image
from remote_yam.cameras import CameraFrame
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.providers import PolicyComplete
from remote_yam.roboharness_replay import MAX_STORAGE_BYTES, StreamingCameraEncoder
from remote_yam.submission_log import LoggedEvents

from blupe_gap import APPROACH, PROVIDER
from blupe_gap.__main__ import main, read_config
from blupe_gap.camera_run import MARKER_GRAPH
from blupe_gap.marker_rgbd import MARKER_RGBD
from blupe_gap.playground import GaPPlayground
from blupe_gap.reference_perception import ReferencePerception
from blupe_gap.simulation_review import REVIEW_PATH, matches_marker_workflow
from blupe_gap.task_setup import task_setup_snapshot

from test_control_contract import FIXTURES, REFERENCE_SKILLS, feedback, overhead_bundle, reviewed_setup, tool, workflow


ORIGIN = "https://gap.invalid"
TASK = "Inspect the fixture state"


class PlaygroundRoutes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.workflow_path = self.root / "workflow.json"
        self.workflow_path.write_text(json.dumps(workflow({"read": tool("read_state")})))
        self.calibration = (FIXTURES / "roboharness-yam1-calibration.json").read_text()
        self.config = {
            "workflow_path": "workflow.json", "state_root": "state",
            "task": TASK, "calibration_id": json.loads(self.calibration)["calibration_id"],
            "session_api": "https://queue.invalid", "robot_id": "yam-1",
            "public_origin": ORIGIN, "underlying_models": {},
        }
        self.config_path = self.root / "test-config.json"
        self.config_path.write_text(json.dumps(self.config))
        self.app = GaPPlayground(**read_config(self.config_path), hardware_control=True)
        self.addCleanup(shutil.rmtree, self.app.root, True)
        self.cookie = None
        self.csrf = None

        # Any HTTP connection is a bug in this suite. The admission test stubs
        # the controller seam before it can create a real robot session.
        network = patch("urllib.request.urlopen", side_effect=AssertionError("unexpected network I/O"))
        self.wire = network.start()
        self.addCleanup(network.stop)

    async def request(self, method, path, *, payload=None, headers=()):
        path, _, query = path.partition("?")
        env = [(b"host", b"gap.invalid"), *headers]
        if self.cookie:
            env.append((b"cookie", self.cookie))
        if method == "POST":
            env.extend([(b"origin", ORIGIN.encode()), (b"content-type", b"application/json")])
            if self.csrf:
                env.append((b"x-yam-runner-token", self.csrf.encode()))
        messages = []

        async def receive():
            return {"type": "http.request", "body": json.dumps(payload or {}).encode()}

        async def send(message):
            messages.append(message)

        await self.app(
            {"type": "http", "method": method, "path": path, "query_string": query.encode(), "headers": env},
            receive, send,
        )
        return messages[0]["status"], dict(messages[0]["headers"]), messages[1]["body"]

    async def connect(self):
        status, headers, session = await self.request("POST", "/api/session")
        self.assertEqual(status, 200, session)
        self.cookie = headers[b"set-cookie"].split(b";")[0]
        data = json.loads(session)
        self.csrf = data["csrf"]
        return data

    def payload(self, **updates):
        return {
            "provider": PROVIDER, "model": APPROACH, "prompt": TASK,
            "runner_name": "Synthetic test runner", "email": "fixture@example.invalid",
            "email_run_video": False, "run_duration_s": 60, **updates,
        }

    async def test_browser_serves_application_hooks_and_configured_method(self):
        status, _, html = await self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertLess(html.index(b"/static/graph-as-policy.js"), html.index(b"/static/hosted.js"))
        self.assertIn(b'id="pastRunsCloudView" hidden disabled', html)
        self.assertIn(b'id="gapRunTiming" hidden open', html)
        self.assertIn(b'id="gapRecorderStatus" role="status"', html)
        self.assertIn(b'href="https://github.com/andlyu/blupe-graph-as-policy"', html)
        status, _, js = await self.request("GET", "/static/hosted.js")
        self.assertEqual(status, 200)
        self.assertNotRegex(js, rb"mailto:|tel:\+")
        self.assertIn(b"inlineRunStage?.(state)", js)
        self.assertIn(b"payload.browser_run_submitted_at = browserRunSubmittedAt", js)
        status, _, integration = await self.request("GET", "/static/graph-as-policy.js")
        self.assertEqual(status, 200)
        self.assertIn(b"Waiting for robot admission", integration)
        self.assertIn(b"Replay ready with gaps", integration)
        self.assertIn(b"Recording or playback preparation failed", integration)
        self.assertIn(b"$('email').required = true", integration)
        session = await self.connect()
        self.assertEqual(list(session["configured_providers"]), [PROVIDER])
        self.assertEqual(session["configured_providers"][PROVIDER]["model"], APPROACH)
        self.assertEqual(session["configured_providers"][PROVIDER]["task"], TASK)
        self.assertEqual(session["default_provider"], PROVIDER)
        self.wire.assert_not_called()

    async def test_standalone_history_does_not_schedule_model_indexing(self):
        with patch.object(self.app.task_cloud, "schedule") as schedule:
            status, _, body = await self.request("GET", "/api/run-catalog?view=cloud")
        self.assertEqual(status, 400)
        self.assertIn(b"runs table", body)
        schedule.assert_not_called()
        self.wire.assert_not_called()

    async def test_route_requires_session_token_and_valid_operator_fields(self):
        status, _, _ = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 401)
        await self.connect()
        self.csrf = "wrong"
        status, _, _ = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 403)
        self.csrf = next(iter(self.app.visitors.values())).csrf
        with patch.object(self.app.replays, "ready", return_value=True):
            for bad in ({"runner_name": "Automated"}, {"email": ""}, {"prompt": ""},
                        {"model": "Other"}, {"email_run_video": True}, {"execution_mode": []}):
                with self.subTest(bad=bad):
                    status, _, _ = await self.request("POST", "/api/run", payload=self.payload(**bad))
                    self.assertEqual(status, 400)
        self.assertFalse(self.app.run_names.path.exists())
        self.wire.assert_not_called()

    async def test_validated_session_routes_identity_separately_and_starts_recorder(self):
        await self.connect()
        visitor = next(iter(self.app.visitors.values()))
        browser_submitted_at = time.time() - .15
        queue_calls = []
        with (patch.object(self.app.replays, "ready", return_value=True),
              patch.object(self.app.replays, "check_recording"),
              patch.object(self.app.replays, "start") as recorder,
              patch("blupe_gap.playground.ApiDepth.read", return_value=self.calibration),
              patch.object(visitor.controller, "join_and_run",
                           side_effect=lambda *_args, **_kwargs: queue_calls.append(time.time())) as admission):
            status, _, result = await self.request(
                "POST", "/api/run", payload=self.payload(
                    execution_mode="automated_verification", browser_run_submitted_at=browser_submitted_at,
                ),
            )
        self.assertEqual(status, 200, result)
        self.assertTrue(json.loads(result)["ok"])
        provider, prompt = admission.call_args.args
        self.assertEqual(prompt, TASK)
        self.assertEqual(admission.call_args.kwargs["run_duration_s"], 60)
        self.assertEqual(provider.public_config()["model"], APPROACH)
        self.assertEqual(provider.public_config()["runner_name"], "Synthetic test runner")
        self.assertEqual(provider.public_config()["execution_mode"], "automated_verification")
        self.assertNotIn("email", provider.public_config())
        self.assertEqual(visitor.controller._session_api.queue_identity, {
            "runner_name": "Synthetic test runner", "email": "fixture@example.invalid", "model": APPROACH,
        })
        events = visitor.controller._interactions.snapshot()["events"]
        timing = next(event["details"] for event in events if event["kind"] == "gap_run_submission")
        self.assertEqual(timing["browser_submitted_at"], browser_submitted_at)
        self.assertGreaterEqual(timing["server_received_at"], browser_submitted_at)
        self.assertGreaterEqual(timing["workflow_ready_at"], timing["server_received_at"])
        self.assertEqual(len(queue_calls), 1)
        self.assertLessEqual(timing["workflow_ready_at"], queue_calls[0])
        self.assertEqual(set(timing), {"browser_submitted_at", "server_received_at", "workflow_ready_at"})
        recorder.assert_called_once_with(visitor.controller)
        self.wire.assert_not_called()

    async def test_bad_calibration_fails_before_queue_entry(self):
        await self.connect()
        visitor = next(iter(self.app.visitors.values()))
        mismatched = json.loads(self.calibration)
        mismatched["calibration_id"] = "wrong-calibration"
        with (patch.object(self.app.replays, "ready", return_value=True),
              patch.object(self.app.replays, "check_recording"),
              patch.object(self.app.replays, "start") as recorder,
              patch("blupe_gap.playground.ApiDepth.read", return_value=json.dumps(mismatched)) as read,
              patch.object(visitor.controller, "join_and_run") as admission):
            status, _, result = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 503)
        self.assertIn(b"valid workflow and station calibration", result)
        read.assert_called_once_with("/calibration", 256_000)
        admission.assert_not_called()
        recorder.assert_not_called()
        self.wire.assert_not_called()

    async def test_invalid_or_changed_reviewed_task_setup_never_reaches_the_queue(self):
        setup_file = self.root / "task-setup.json"
        setup = reviewed_setup(self.config["robot_id"], self.config["calibration_id"])
        self.config_path.write_text(json.dumps({**self.config, "task_setup_path": setup_file.name}))
        setup_file.write_text(json.dumps({**setup, "tool_orientation": {"w": 0, "x": 0, "y": 0, "z": 0}}))
        with self.assertRaisesRegex(ValueError, "unit quaternion"):
            read_config(self.config_path)
        setup_file.write_text(json.dumps({**setup, "calibration_id": "other-calibration"}))
        with self.assertRaisesRegex(ValueError, "must match the configured station"):
            GaPPlayground(**read_config(self.config_path), hardware_control=True)

        graph = workflow({"setup": tool("read_task_setup")})
        graph["meta"] = {"task_setup_sha256": task_setup_snapshot(setup)[1]}
        self.workflow_path.write_text(json.dumps(graph))
        setup_file.write_text(json.dumps({**setup, "minimum_lift_m": .03}))
        self.app = GaPPlayground(**read_config(self.config_path), hardware_control=True)
        self.addCleanup(shutil.rmtree, self.app.root, True)
        await self.connect()
        visitor = next(iter(self.app.visitors.values()))
        with (patch.object(self.app.replays, "ready", return_value=True),
              patch.object(self.app.replays, "check_recording"),
              patch.object(self.app.replays, "start") as recorder,
              patch("blupe_gap.playground.ApiDepth.read", return_value=self.calibration),
              patch.object(visitor.controller, "join_and_run") as admission):
            status, _, body = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 503, body)
        admission.assert_not_called()
        recorder.assert_not_called()
        self.wire.assert_not_called()

    def test_private_lifecycle_log_retains_only_matched_source_timing(self):
        owner = Mock()
        stream = Mock()
        event = {
            "type": "lifecycle", "session_id": "sess_offline", "episode_id": "ep_offline",
            "timestamp": 1788600000.125,
            "payload": {"state": "preparing", "reason": "jetson_leased", "lease_id": "private"},
        }
        stream.receive.side_effect = [event, {**event, "session_id": "sess_other"}]
        events = LoggedEvents(stream, owner, "sess_offline")
        self.assertIs(events.receive(), event)
        self.assertEqual(owner.note.call_args.args, ("lifecycle", {
            "state": "preparing", "reason": "jetson_leased", "episode_id": "ep_offline",
            "reported_at": 1788600000.125,
        }, "sess_offline"))
        events.receive()
        self.assertNotIn("reported_at", owner.note.call_args.args[1])

    async def test_matched_home_receipt_is_retained_for_timing_review(self):
        await self.connect()
        visitor = next(iter(self.app.visitors.values()))
        controller = visitor.controller
        observed = feedback("yam-1")
        with (patch.object(self.app.replays, "ready", return_value=True),
              patch.object(self.app.replays, "check_recording"),
              patch.object(self.app.replays, "start"),
              patch("blupe_gap.playground.ApiDepth.read", return_value=self.calibration),
              patch.object(controller, "join_and_run") as admit):
            status, _, body = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 200, body)
        provider = admit.call_args.args[0]
        receipt = {key: observed[key] for key in ("episode_id", "lease_id", "observed_at", "step_id")}
        receipt["robot_id"] = observed["jetson_id"]
        with controller._lock:
            controller._session_id = "sess_offline"
            controller._episode_id = observed["episode_id"]
            controller._lease_id = observed["lease_id"]
        provider.home_feedback_sink({**receipt, "lease_id": "lease_other"})
        with self.assertRaises(PolicyComplete):
            provider.build_trajectory(TASK, observed, first_step_id=0)
        with sqlite3.connect(self.app.submission_log.path) as journal:
            retained = journal.execute(
                "SELECT session_id, submission_id, details FROM submissions WHERE event = ?",
                ("gap_home_feedback",),
            ).fetchall()
        retained = [(session_id, submission_id, json.loads(details)) for session_id, submission_id, details in retained]
        self.assertEqual(retained, [("sess_offline", controller._session_api.submission_id, receipt)])
        self.wire.assert_not_called()

    async def test_known_recorder_failure_prevents_admission(self):
        await self.connect()
        visitor = next(iter(self.app.visitors.values()))
        for cause in ("quota", "unwritable", "encoder"):
            with self.subTest(cause=cause), TemporaryDirectory() as root:
                visitor.last_launch = 0.  # Exercise each failure independently of the launch cooldown.
                destination = Path(root) / "replays"
                if cause == "unwritable":
                    destination.write_text("occupied")
                size = MAX_STORAGE_BYTES if cause == "quota" else 0
                with (patch.object(self.app.replays, "root", destination),
                      patch.object(self.app.replays, "ready", return_value=True),
                      patch.object(self.app.replays, "_storage_size", return_value=size),
                      patch.object(StreamingCameraEncoder, "__init__", side_effect=OSError("private diagnostic")),
                      patch("blupe_gap.playground.ApiDepth.read", return_value=self.calibration) as read,
                      patch.object(self.app.replays, "start") as record,
                      patch.object(visitor.controller, "join_and_run") as admission):
                    status, _, result = await self.request("POST", "/api/run", payload=self.payload())
                    self.assertEqual(status, 503, result)
                    self.assertIn(b"Replay recording is unavailable", result)
                    self.assertNotIn(b"private diagnostic", result)
                    record.assert_not_called()
                    admission.assert_not_called()
                    read.assert_not_called()
                if destination.is_dir():
                    self.assertFalse(list(destination.iterdir()))
        self.wire.assert_not_called()

    def test_recovery_rejects_stale_or_absent_capture_time_before_encoding(self):
        for captured in (None, True, "999", float("nan"), 1001., 997.99):
            with self.subTest(captured=captured), self.assertRaisesRegex(ValueError, "fresh camera timestamp"):
                self.app.replays.publish(self.root, "ep_fixture", [
                    {"actual_image": True, "received_at": 1000., "source_captured_at": captured},
                ], partial=False, started_at=1000., ended_at=1001.)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Needs the physical deployment recorder")
    async def test_no_camera_images_must_not_be_recovered_as_a_replay(self):
        recorder = self.app.replays
        episode = "ep_offline_missing_images"
        self.app.run_names.remember(episode, "Synthetic test runner")
        self.app.run_names.remember_metadata(
            episode, "yam-1", TASK, time.time(), {"model": APPROACH, "provider": PROVIDER},
        )
        self.app.past_runs.archive.page = lambda **kwargs: {"runs": [], "stale": False}
        clock = [1000.]
        controller = Mock()
        controller.status.side_effect = lambda: {
            "episode_id": episode, "attempt_id": "test",
            "status": "running" if clock[0] < 1002 else "stopped",
        }
        with patch.object(recorder.source, "fetch", side_effect=OSError("no camera")) as fetch:
            recorder.follow(controller, "test", clock=lambda: clock[0],
                            sleep=lambda dt: clock.__setitem__(0, clock[0] + dt))
        self.assertGreater(fetch.call_count, 1)
        self.assertFalse((recorder.root / (episode + ".json")).exists())
        self.assertEqual(recorder.recover_pending(), [])
        self.assertFalse((recorder.root / (episode + ".json")).exists())
        status, _, body = await self.request("GET", "/api/past-runs?episode_id=" + episode)
        self.assertEqual(status, 200)
        row = json.loads(body)["runs"][0]
        self.assertNotEqual(row["video_status"], "ready")
        self.assertIsNone(row["video_url"])
        self.wire.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "Needs the physical deployment recorder")
    async def test_streamed_and_recovered_capture_decode_through_public_history(self):
        recorder = self.app.replays
        self.app.past_runs.archive.page = lambda **kwargs: {"runs": [], "stale": False}
        recorder.check_recording()
        self.assertEqual(list(recorder.root.iterdir()), [])
        for recover in (False, True):
            with self.subTest(recover=recover):
                episode = "ep_fixture_recovery" if recover else "ep_fixture_streaming"
                self.app.run_names.remember(episode, "Synthetic test runner")
                self.app.run_names.remember_metadata(
                    episode, "yam-1", TASK, time.time(), {"model": APPROACH, "provider": PROVIDER},
                )
                clock = [1000.]
                controller = Mock()
                controller.status.side_effect = lambda: {
                    "episode_id": episode, "attempt_id": "test",
                    "status": "running" if clock[0] < 1002 else "stopped",
                }

                def capture(*_):
                    if clock[0] == 1000.5:
                        raise OSError("single dropped frame")
                    image = io.BytesIO()
                    color = "red" if clock[0] < 1001. else "blue"
                    Image.new("RGB", (64, 48), color).save(image, "JPEG")
                    return CameraFrame("top", image.getvalue(), clock[0], source_captured_at=clock[0])

                with patch.object(recorder.source, "fetch", side_effect=capture), ExitStack() as stack:
                    if recover:
                        stack.enter_context(patch.object(recorder, "publish", side_effect=OSError("interrupted")))
                    recorder.follow(controller, "test", clock=lambda: clock[0],
                                    sleep=lambda dt: clock.__setitem__(0, clock[0] + dt))
                if recover:
                    self.assertFalse((recorder.root / (episode + ".json")).exists())
                    self.assertEqual(recorder.recover_pending(), [episode])
                self.assertFalse(list(recorder.root.glob(".pending-*")))
                meta = json.loads((recorder.root / (episode + ".json")).read_bytes())
                self.assertEqual(meta["preview"]["encoder_mode"], "recovered_batch" if recover else "streaming")
                self.assertTrue(meta["capture_partial"])
                self.assertTrue(any(not f["actual_image"] for f in meta["frames"]))
                for query in ("episode_id=" + episode, "model=Graph-as-Policy"):
                    status, _, body = await self.request("GET", "/api/past-runs?" + query)
                    self.assertEqual(status, 200)
                    row = next(r for r in json.loads(body)["runs"] if r["episode_id"] == episode)
                    self.assertTrue(row["capture_partial"])
                    self.assertEqual(row["video_status"], "ready")
                    self.assertEqual(row["model"], APPROACH)
                    self.assertEqual(row["runner_name"], "Synthetic test runner")
                status, _, clip = await self.request("GET", row["video_url"])
                self.assertEqual(status, 200)
                self.assertEqual(hashlib.sha256(clip).hexdigest(), meta["preview"]["sha256"])
                status, _, part = await self.request("GET", row["video_url"], headers=[(b"range", b"bytes=512-1023")])
                self.assertEqual(status, 206)
                self.assertEqual(part, clip[512:1024])
                pixels = subprocess.run(
                    ["ffmpeg", "-v", "error", "-i", "pipe:0", "-vf", "crop=2:2:320:240,scale=1:1",
                     "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                    input=clip, capture_output=True, timeout=10, check=True,
                ).stdout
                self.assertGreaterEqual(len(pixels), 12)
                self.assertGreater(pixels[0], 200)
                self.assertGreater(pixels[-1], 200)
        self.wire.assert_not_called()

    async def test_replay_readiness_stops_launch_before_session_creation(self):
        await self.connect()
        with patch.object(self.app.replays, "ready", return_value=False):
            status, _, body = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 503)
        self.assertIn(b"Replay recording is unavailable", body)
        self.wire.assert_not_called()

    async def test_read_only_launcher_serves_without_ffmpeg_and_refuses_run(self):
        args = ["blupe_gap", "--config", str(self.config_path), "--port", "8081", "--read-only",
                "--reference-skills", "/unused/reference-skills"]
        with (patch("sys.argv", args),
              patch("remote_yam.roboharness_replay.PublicCameraReplay.ready", return_value=False),
              patch("blupe_gap.__main__.open_reference_perception") as workers,
              patch("blupe_gap.__main__.uvicorn.run") as serve):
            main()
        workers.assert_not_called()
        serve.assert_called_once()
        self.app = serve.call_args.args[0]
        self.addCleanup(shutil.rmtree, self.app.root, True)
        self.assertEqual(serve.call_args.kwargs["host"], "127.0.0.1")
        self.assertEqual(serve.call_args.kwargs["port"], 8081)
        session = await self.connect()
        self.assertTrue(session["read_only"])
        self.assertNotIn("gap_launch_notice", session)
        visitor = next(iter(self.app.visitors.values()))
        with patch.object(visitor.controller, "join_and_run") as admit:
            status, _, body = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 503)
        self.assertIn(b"playground is read-only", body)
        admit.assert_not_called()
        self.wire.assert_not_called()

    async def test_read_only_playground_explains_unbound_workflow(self):
        candidate = Path(__file__).resolve().parents[1] / "workflows/robohouse-block-in-box/workflow.json"
        shutil.copyfile(candidate, self.workflow_path)
        self.app.hardware_control = False
        session = await self.connect()
        self.assertTrue(session["read_only"])
        self.assertIn("needs a reviewed setup", session["gap_launch_notice"])
        status, _, script = await self.request("GET", "/static/hosted.js")
        self.assertEqual(status, 200)
        self.assertIn(b"session.gap_launch_notice", script)
        self.wire.assert_not_called()

    def marker_frame(self):
        station = "robot-ba8413962083809c"
        report = json.loads((FIXTURES / "roboharness-robohouse-calibration.json").read_bytes())
        profile = workspace_for_robot(station)
        report["model_joint_calibration"].update(calibration_id=profile.calibration_id, offsets_rad={
            "left": list(profile.joint_offsets_rad[:6]), "right": list(profile.joint_offsets_rad[6:]),
        })
        top = report["cameras"]["top"]
        for arm, y in (("left", -.23), ("right", .39)):
            top["T_base_camera"][arm] = [[0., -1., 0., .367], [-1., 0., 0., y],
                                        [0., 0., -1., .94], [0., 0., 0., 1.]]
        width, height = top["image_size"]
        rgb = np.full((height, width, 3), 210, dtype=np.uint8)
        rgb[299:385, 206:216] = [50, 111, 44]
        rgb[204:300, 342:640] = [35, 37, 40]
        return station, report, rgb, width, height

    async def test_simulation_review_matches_the_saved_marker_workflow_and_is_public(self):
        self.assertEqual((await self.request("GET", REVIEW_PATH))[0], 401)
        station, report, *_ = self.marker_frame()
        marker = json.loads(MARKER_GRAPH.read_bytes())
        task = marker["meta"]["description"]
        self.config_path.write_text(json.dumps({**self.config, "robot_id": station, "task": task,
            "workflow_path": str(MARKER_GRAPH), "perception_mode": MARKER_RGBD,
            "calibration_id": report["calibration_id"]}))
        cfg = read_config(self.config_path)
        self.app = GaPPlayground(**cfg, hardware_control=False, camera_runs=True)
        self.addCleanup(shutil.rmtree, self.app.root, True)

        self.assertIn(REVIEW_PATH.encode(), (await self.request("GET", "/"))[2])
        status, _, default = await self.request("GET", REVIEW_PATH)
        self.assertEqual(status, 200)
        self.assertIn(b'/raised-nominal" aria-current="page"', default)
        for slug, height, duration, commands in (
            ("raised-nominal", b"35", b"10.40 s", b"15"), ("raised-angled", b"35", b"9.84 s", b"14"),
            ("nominal", b"25", b"10.40 s", b"15"), ("angled", b"25", b"9.84 s", b"14"),
        ):
            status, headers, body = await self.request("GET", f"{REVIEW_PATH}/{slug}")
            self.assertEqual(status, 200)
            self.assertEqual(headers[b"content-type"], b"text/html; charset=utf-8")
            self.assertIn(b"Marker placement simulation", body)
            self.assertIn(f'/{slug}" aria-current="page"'.encode(), body)
            self.assertIn(b"two " + height + b" mm supports", body)
            self.assertEqual(b"/staging-evidence.json" in body, slug.startswith("raised-"))
            self.assertIn(duration, body)
            self.assertIn(b"<dd>" + commands + b"</dd>", body)
            for index in range(1, 5):
                path = f"{REVIEW_PATH}/{slug}-{index}.webp"
                self.assertIn(path.encode(), body)
                status, headers, frame = await self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertEqual(headers[b"content-type"], b"image/webp")
                with Image.open(io.BytesIO(frame)) as image:
                    self.assertEqual(image.size, (640, 480))
                    image.load()
        status, _, raw = await self.request("GET", f"{REVIEW_PATH}/results.json")
        self.assertEqual(status, 200)
        results = json.loads(raw)
        self.assertEqual({r["simulation_id"] for r in results["simulated_rollouts"]},
                         {"nominal", "angled", "raised-nominal", "raised-angled"})
        self.assertTrue(all(run["verified_placement"] and not run["hardware_motion_sent"]
                            for run in results["simulated_rollouts"]))
        status, _, staging = await self.request("GET", f"{REVIEW_PATH}/staging-evidence.json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(staging)["staging_candidate"]["end_support_height_m"], .035)
        self.assertEqual((await self.request("GET", f"{REVIEW_PATH}/missing.webp"))[0], 404)
        self.assertEqual((await self.request("POST", "/api/run"))[0], 401)
        session = await self.connect()
        self.assertTrue(session["read_only"] and session["gap_camera_run"])
        self.assertEqual((await self.request("POST", "/api/run", payload=self.payload()))[0], 503)
        self.wire.assert_not_called()

        marker["meta"]["authoring_candidate_sha256"] = hashlib.sha256(MARKER_GRAPH.read_bytes()).hexdigest()
        marker["meta"]["task_setup_sha256"] = "0" * 64
        self.workflow_path.write_text(json.dumps(marker))
        self.assertTrue(matches_marker_workflow(self.workflow_path, station, task))
        marker["nodes"].clear()
        self.workflow_path.write_text(json.dumps(marker))
        self.assertFalse(matches_marker_workflow(self.workflow_path, station, task))

    async def test_camera_run_stops_in_the_real_marker_graph_and_retains_no_private_fields(self):
        station, report, rgb, width, height = self.marker_frame()
        task = json.loads(MARKER_GRAPH.read_bytes())["meta"]["description"]
        self.config_path.write_text(json.dumps({**self.config, "robot_id": station, "task": task,
            "workflow_path": str(MARKER_GRAPH), "perception_mode": MARKER_RGBD,
            "calibration_id": report["calibration_id"]}))
        cfg = read_config(self.config_path)
        with self.assertRaises(ValueError):
            GaPPlayground(**cfg, hardware_control=True, camera_runs=True)
        with self.assertRaises(ValueError):
            GaPPlayground(**{**cfg, "workflow_path": self.workflow_path}, hardware_control=False, camera_runs=True)
        self.app = GaPPlayground(**cfg, hardware_control=False, camera_runs=True)
        self.addCleanup(shutil.rmtree, self.app.root, True)
        path = "/api/marker-run"
        self.assertEqual((await self.request("POST", path))[0], 401)
        session = await self.connect()
        self.assertTrue(session["gap_camera_run"] and session["read_only"])
        visitor = next(iter(self.app.visitors.values()))
        runner = {"runner_name": "Fixture Runner"}
        with (patch.object(visitor.controller, "join_and_run") as admit,
              patch.object(self.app.replays, "start") as recorder,
              patch("blupe_gap.camera_run.ApiDepth.read") as read,
              patch("blupe_gap.policy.RoboHarnessControl.build") as build):
            for body in ({}, {"runner_name": "Anonymous"}, {"runner_name": "x@example.invalid"},
                         {**runner, "email": "test@example.invalid"}, {**runner, "arm": "left"}):
                self.assertEqual((await self.request("POST", path, payload=body))[0], 400)
            read.assert_not_called()
            for depth, expected in ((930, "below_center_reach"), (921, "tilted_grasp_review"),
                                    (895, "missing_grasp"),
                                    (0, "scene_unresolved"), (None, "camera_unavailable")):
                self.app._next_scene_check = 0.
                native = np.full((height, width), 900, dtype=np.uint16)
                native[299:385, 206:216] = depth or 0
                frame = overhead_bundle(report, time.time() - .1, rgb=rgb, native=native)
                read.side_effect = [json.dumps(report), frame if depth is not None else OSError("private error")]
                status, _, body = await self.request("POST", path, payload=runner)
                self.assertEqual(status, 200, body)
                receipt = json.loads(body)
                self.assertEqual(receipt["runner_name"], runner["runner_name"])
                self.assertEqual(receipt["model"], APPROACH)
                self.assertEqual(receipt["execution_mode"], "camera_only")
                self.assertEqual(receipt["stop"]["reason"], expected)
                self.assertFalse(receipt["motion_sent"] or receipt["placement_verified"])
                self.assertEqual(receipt["status"], "stopped")
                self.assertEqual(len(receipt["steps"]), 1 if depth is None else 2)
                self.assertTrue(receipt["steps"][0]["name"].endswith("capture_initial"))
                if expected == "below_center_reach":
                    self.assertIn("14.3 mm", receipt["stop"]["detail"])
                    self.assertIn("20.5 mm", receipt["stop"]["detail"])
                    self.assertIn("arm base", receipt["stop"]["detail"])
                self.assertNotRegex(body, rb"email|private error|lease_id|session_id|csrf")
                cookie, self.cookie = self.cookie, None
                result = await self.request("GET", "/api/marker-runs/" + receipt["run_id"])
                self.cookie = cookie
                self.assertEqual(result[0], 200)
                self.assertEqual(json.loads(result[2]), receipt)
            self.assertEqual((await self.request("POST", "/api/run", payload=self.payload()))[0], 503)
        admit.assert_not_called()
        recorder.assert_not_called()
        build.assert_not_called()
        self.wire.assert_not_called()

    async def test_scene_check_uses_fresh_depth_on_both_arms_without_any_run(self):
        station, report, rgb, width, height = self.marker_frame()
        self.config_path.write_text(json.dumps({**self.config, "robot_id": station,
            "perception_mode": MARKER_RGBD, "calibration_id": report["calibration_id"]}))
        self.app = GaPPlayground(**read_config(self.config_path), hardware_control=False)
        self.addCleanup(shutil.rmtree, self.app.root, True)
        path = "/api/marker-scene"
        self.assertEqual((await self.request("POST", path))[0], 401)
        session = await self.connect()
        self.assertTrue(session["gap_scene_check"] and session["read_only"])
        visitor = next(iter(self.app.visitors.values()))
        self.csrf = "invalid"
        self.assertEqual((await self.request("POST", path))[0], 403)
        self.csrf = session["csrf"]
        self.assertEqual((await self.request("POST", path, payload={"arm": "left"}))[0], 400)
        with (patch.object(visitor.controller, "join_and_run") as admit,
              patch.object(self.app.replays, "start") as recorder,
              patch("blupe_gap.playground.ApiDepth.read") as read):
            for depth, age, expected in ((930, .1, 200), (921, .1, 200), (895, .1, 200), (895, 4., 503), (0, .1, 422)):
                with self.subTest(depth=depth, age=age):
                    self.app._next_scene_check = 0.
                    native = np.full((height, width), 900, dtype=np.uint16)
                    native[299:385, 206:216] = depth
                    frame = overhead_bundle(report, time.time() - age, rgb=rgb, native=native)
                    read.side_effect = [json.dumps(report), frame]
                    status, _, body = await self.request("POST", path)
                    self.assertEqual(status, expected, body)
                    if expected == 200:
                        result = json.loads(body)
                        self.assertEqual(result["scope"], "nominal_pad_reach_only")
                        self.assertEqual(set(result["arms"]), {"left", "right"})
                        for side, arm in result["arms"].items():
                            self.assertAlmostEqual(arm["vertical_pad_floor_m"], .0205, places=5)
                            self.assertEqual(arm["below_vertical_reach"], depth >= 921)
                            self.assertAlmostEqual(arm["pad_midpoint_floor_m"], .014269, places=6)
                            self.assertAlmostEqual(arm["pitch_center_floor_m"], .0176, delta=.0001)
                            self.assertEqual(arm["below_center_reach"], depth == 930)
                            # This fixture places the marker outside the right arm's Y limit.
                            self.assertEqual(arm["centers_in_xy_bounds"], side == "left")
                        self.assertNotIn("rgb", result)
                    self.assertEqual((await self.request("POST", path))[0], 429)
            self.app._next_scene_check = 0.
            read.side_effect = [json.dumps({**report, "calibration_id": "different"})]
            self.assertEqual((await self.request("POST", path))[0], 503)
            self.assertEqual((await self.request("POST", "/api/run", payload=self.payload()))[0], 503)
        admit.assert_not_called()
        recorder.assert_not_called()
        self.wire.assert_not_called()

    async def test_scene_check_does_not_open_a_camera_for_other_workflows(self):
        session = await self.connect()
        self.assertFalse(session["gap_scene_check"])
        with patch("blupe_gap.playground.ApiDepth") as camera:
            self.assertEqual((await self.request("POST", "/api/marker-scene"))[0], 404)
            camera.assert_not_called()
        status, _, html = await self.request("GET", "/")
        self.assertIn(b'type="button" id="gapCheckScene"', html)
        self.assertEqual((await self.request("GET", "/static/graph-as-policy.css"))[0], 200)

    async def test_marker_preview_reports_the_configured_cpu_perception(self):
        candidate = Path(__file__).resolve().parents[1] / "workflows/robohouse-marker-on-keyboard/workflow.json"
        config = {**self.config, "workflow_path": str(candidate), "perception_mode": MARKER_RGBD}
        self.config_path.write_text(json.dumps(config))
        self.app = GaPPlayground(**read_config(self.config_path), hardware_control=False)
        session = await self.connect()
        self.assertTrue(session["read_only"])
        self.assertIn("The top camera can locate the pen and keyboard", session["gap_launch_notice"])
        self.assertIn("Run needs a reviewed setup for the arm and grasp", session["gap_launch_notice"])
        method = session["configured_providers"][PROVIDER]["underlying_models"]["perception"]
        self.assertEqual(method, {
            "method": MARKER_RGBD, "input": "paired overhead RGB-D", "processor": "CPU", "model": None,
        })
        self.wire.assert_not_called()

    def test_command_enabled_launcher_requires_recorder_before_serving(self):
        args = ["blupe_gap", "--config", str(self.config_path)]
        errors = io.StringIO()
        with (patch("sys.argv", args),
              patch("blupe_gap.__main__.GaPPlayground", return_value=self.app) as make_app,
              patch.object(self.app.replays, "ready", return_value=False),
              patch("blupe_gap.__main__.uvicorn.run") as serve,
              redirect_stderr(errors),
              self.assertRaises(SystemExit) as result):
            main()
        self.assertEqual(result.exception.code, 2)
        self.assertTrue(make_app.call_args.kwargs["hardware_control"])
        self.assertIn("Physical runs require FFmpeg", errors.getvalue())
        serve.assert_not_called()
        self.wire.assert_not_called()

    async def test_disconnected_perception_worker_prevents_queue_entry(self):
        await self.connect()
        worker = Mock()
        worker.workers_connected.return_value = False
        visitor = next(iter(self.app.visitors.values()))
        with (patch.object(self.app, "reference_perception", worker),
              patch.object(self.app.replays, "ready", return_value=True),
              patch.object(visitor.controller, "join_and_run") as admit):
            status, _, body = await self.request("POST", "/api/run", payload=self.payload())
        self.assertEqual(status, 503)
        self.assertIn(b"perception worker is disconnected", body)
        worker.workers_connected.assert_called_once()
        admit.assert_not_called()
        self.wire.assert_not_called()

    def test_reference_image_workers_finish_before_admission_or_are_closed_on_failure(self):
        skills = SkillsRegistry()
        skills.discover(REFERENCE_SKILLS / "skills", only=["perceiving-objects"])
        base_args = ["blupe_gap", "--config", str(self.config_path),
                     "--reference-skills", str(REFERENCE_SKILLS)]
        for host, fail in product((None, "fixture-worker"), (False, True)):
            args = [*base_args, "--reference-worker", host] if host else base_args
            with self.subTest(worker_host=host, fail=fail):
                events = []
                errors = io.StringIO()

                def detect(image, query):
                    events.append("dino")
                    self.assertEqual(image.dtype, np.uint8)
                    self.assertEqual(image.shape, (120, 160, 3))
                    self.assertEqual(query, "blue rectangle.")
                    return {"detections": []}

                def segment_box(image, box):
                    events.append("sam_box")
                    self.assertEqual(image[int(box["y1"]), int(box["x1"])].tolist(), [25, 100, 200])
                    return {} if fail else {"masks": []}

                def segment_text(image, query):
                    events.append("sam_text")
                    return {"masks": []}

                tools = ToolRegistry()
                for name, handler in (("grounding-dino.detect", detect), ("sam3.segment_box", segment_box),
                                      ("sam3.segment_text", segment_text)):
                    tools.register_callable(name, handler, summary="Synthetic startup fixture")
                perception = ReferencePerception(skills, tools)

                @contextmanager
                def workers(_checkout, *, worker_host):
                    self.assertEqual(worker_host, host)
                    try:
                        yield perception
                    finally:
                        events.append("close")

                def serve(app, **_kwargs):
                    self.assertIs(app.reference_perception, perception)
                    events.append("serve")

                with (patch("sys.argv", args),
                      patch("blupe_gap.__main__.GaPPlayground", return_value=self.app),
                      patch.object(self.app.replays, "ready", return_value=True),
                      patch("blupe_gap.__main__.open_reference_perception", side_effect=workers),
                      patch("blupe_gap.__main__.uvicorn.run", side_effect=serve), redirect_stderr(errors)):
                    if fail:
                        with self.assertRaises(SystemExit):
                            main()
                    else:
                        main()
                if fail:
                    self.assertEqual(events, ["dino", "sam_box", "close"])
                    self.assertIn("startup failed in sam3.segment_box", errors.getvalue())
                else:
                    self.assertEqual(events, ["dino", "sam_box", "sam_text", "serve", "close"])
                    receipt = json.loads(errors.getvalue().removeprefix("Reference image workers ready: "))
                    self.assertEqual(set(receipt), {"grounding-dino.detect", "sam3.segment_box", "sam3.segment_text"})
                    self.assertTrue(all(seconds >= 0 for seconds in receipt.values()))
        self.wire.assert_not_called()

    async def test_anonymous_replay_history_and_range_read_for_registered_episode(self):
        video = b"offline-only HTTP range fixture"
        digest = hashlib.sha256(video).hexdigest()
        episode = "ep_gap_offline"
        root = self.app.replays.root
        (root / episode).mkdir(parents=True)
        (root / episode / (digest + ".mp4")).write_bytes(video)
        (root / (episode + ".json")).write_text(json.dumps({
            "episode_id": episode, "robot_id": "yam-1", "model": self.app.replays.model,
            "bytes": len(video), "preview": {"sha256": digest, "duration_s": 1,
                                             "speed": 1, "camera_order": ["top"]},
        }))
        self.app.run_names.remember(episode, "Synthetic test runner")
        self.app.run_names.remember_metadata(
            episode, "yam-1", TASK, time.time(), {"model": APPROACH, "provider": PROVIDER},
        )
        self.app.past_runs.archive.page = lambda **kwargs: {"runs": [], "stale": False}
        for query in (f"episode_id={episode}", "model=Graph-as-Policy"):
            status, _, body = await self.request("GET", f"/api/past-runs?{query}")
            self.assertEqual(status, 200, body)
            row = json.loads(body)["runs"][0]
            self.assertEqual(row["model"], APPROACH)
            self.assertEqual(row["runner_name"], "Synthetic test runner")
            self.assertEqual(row["episode_id"], episode)
            self.assertEqual(row["video_status"], "ready")
        status, headers, body = await self.request("GET", row["video_url"], headers=[(b"range", b"bytes=2-7")])
        self.assertEqual(status, 206)
        self.assertEqual(headers[b"content-range"], f"bytes 2-7/{len(video)}".encode())
        self.assertEqual(body, video[2:8])
        self.wire.assert_not_called()
