"""Plug the provider into the native BluPe playground with a configured workflow."""

import asyncio
import json
import logging
import re
import sqlite3
import subprocess
import time
from functools import partial
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import playground as native_playground
from gap_core.errors import PipelineError
from playground import HostedRunner, RequestError
from remote_yam.api_depth import ApiDepth
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.integration_runs import IntegrationRuns
from remote_yam.roboharness_replay import API as PUBLIC_CAMERA_ORIGIN

from . import APPROACH, PROVIDER
from .camera_run import camera_artifact, run_camera_graph
from .keyboard_rgbd import KeyboardNotFound
from .marker_reach import inspect_marker_scene
from .marker_rgbd import MARKER_NAMES, MARKER_RGBD, MarkerNotFound
from .policy import GraphAsPolicy, station_control
from .replay import GaPCameraReplay
from .simulation_review import REVIEW_PATH, matches_marker_workflow, review_asset
from .task_setup import TaskSetup, validate_task_setup
from .transport import GaPSessionAPI
from .workflow import UNBOUND_SETUP


logger = logging.getLogger(__name__)


def _retain_home_feedback(controller, receipt):
    with controller._lock:
        if (controller._episode_id, controller._lease_id) != (receipt["episode_id"], receipt["lease_id"]):
            return
        session_id = controller._session_id
        submission_id = controller._session_api.submission_id
    if not session_id or not submission_id:
        return
    # Keep the IDs from the matched run even if the visitor starts a new one.
    try:
        controller._session_api.journal.record(submission_id, "gap_home_feedback", receipt, session_id)
    except (sqlite3.Error, OSError):
        logger.warning("Could not retain settled Home timing in the submission journal")


def _native_script() -> bytes:
    # Native operator contact includes personal contact text. Use the native
    # request/notification flow with an application-level status message.
    source = (Path(native_playground.__file__).parent / "static/hosted.js").read_bytes()
    start = source.index(b"    if ($('message').querySelector(", source.index(b"  function operatorContact()"))
    end = source.index(b"\n  }\n  function applicationContext()", start)
    source = source[:start] + b"    message('Operator attention needed. Check the station status for updates.');" + source[end:]
    changes = (
        (b"    const readOnly = $('runForm').dataset?.readOnly === 'true';",
         b"    const readOnly = $('runForm').dataset?.readOnly === 'true';\n"
         b"    const cameraRun = window.yamApplication?.cameraRun === true;"),
        (b"    $('run').disabled = readOnly ||", b"    $('run').disabled = (readOnly && !cameraRun) ||"),
        (b"    $('openLocalRun').disabled = readOnly ||",
         b"    $('openLocalRun').disabled = (readOnly && !cameraRun) ||"),
        (b"    window.yamRunnerIdentity.remember();",
         b"    window.yamRunnerIdentity.remember();\n"
         b"    if (window.yamApplication?.cameraRun) {\n"
         b"      submitting = true; buttons(); $('localRunDialog').close();\n"
         b"      try { await window.yamApplication.runCamera(applicationContext()); }\n"
         b"      finally { submitting = false; buttons(); }\n"
         b"      return;\n"
         b"    }"),
        (b"    send.setAttribute('aria-label', steering ?",
         b"    send.setAttribute('aria-label', window.yamApplication?.cameraRun ? quickLabel : steering ?"),
        (b"    const quickLabel = steering ?", b"    const quickLabel = running && window.yamApplication?.cameraRun "
         b"? 'Running...' : steering ?"),
        (b"historyModels = [], historyView = 'cloud'", b"historyModels = [], historyView = 'table'"),
        (b"  try { historyView = localStorage.getItem('yam-past-runs-view') === 'table' ? 'table' : 'cloud'; } catch (_) {}\n",
         b""),
        (b"else showInlineRunStage(state.status);", b"else showInlineRunStage(state.status, false, state);"),
        (b"    const provisional = {task:",
         b"    const browserRunSubmittedAt = (performance.timeOrigin + event.timeStamp) / 1000;\n"
         b"    const provisional = {task:"),
        (b"    const state = await api('/api/run', payload);",
         b"    payload.browser_run_submitted_at = browserRunSubmittedAt;\n"
         b"    const state = await api('/api/run', payload);"),
        ("message('Reviewing your prompt…');".encode(),
         b"message('Checking replay recording, the workflow and station calibration before queue entry.');"),
        ("submitting = true; buttons(); message(['codex', 'claude'].includes(payload.provider) "
         "? 'Checking your subscription connection…' : 'Joining the robot queue…');".encode(),
         b"submitting = true; buttons();"),
        (b"message(launchVersion === null ? error.message : '', launchVersion === null);",
         b"message(error.message, true);"),
        (b"'Reviewing prompt'", b"'Checking run setup'"),
        (b"'Read-only local preview. Relaunch without --read-only to run tasks.'",
         b"session.gap_launch_notice || 'Read-only playground. Robot runs are disabled.'"),
        (b"  function render(state) {",
         b"  function render(state) {\n    window.yamApplication?.observeRunTiming?.(state, $);"),
        (b"function showInlineRunStage(status, initial = false)",
         b"function showInlineRunStage(status, initial = false, state = null)"),
        (b"inlineRunStage = ['queued', 'preparing', 'running'].includes(status) ? $('queueGuidance').textContent : '';",
         b"inlineRunStage = window.yamApplication?.inlineRunStage?.(state) || "
         b"(['queued', 'preparing', 'running'].includes(status) ? $('queueGuidance').textContent : '');"),
    )
    for original, replacement in changes:
        if source.count(original) != 1:
            raise RuntimeError("The pinned BluPe browser hooks changed")
        source = source.replace(original, replacement)
    source = source.replace("Reviewing your prompt…".encode(), "Checking run setup…".encode())
    return source


class GaPPlayground(HostedRunner):
    def __init__(self, *, workflow_path: Path, task: str, calibration_id: str,
                 underlying_models: dict, session_api: str, robot_id: str,
                 state_root: Path, reference_perception=None, task_setup: TaskSetup | None = None,
                 perception_mode: str | None = None, camera_runs: bool = False, **kwargs):
        parsed = urlsplit(session_api)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or not workspace_for_robot(robot_id)):
            raise ValueError("A supported BluPe YAM station and session backend are required")
        if not workflow_path.is_file() or not task.strip() or not calibration_id:
            raise ValueError("Configure the reviewed workflow, task and station calibration")
        if perception_mode not in (None, MARKER_RGBD):
            raise ValueError("Unknown Graph-as-Policy perception mode")
        if perception_mode == MARKER_RGBD and reference_perception is not None:
            raise ValueError("Select one perception method for the marker workflow")
        if task_setup is not None:
            validate_task_setup(task_setup, robot_id=robot_id, calibration_id=calibration_id)
            if perception_mode == MARKER_RGBD and (
                "placement_surface" not in task_setup or task_setup["object_name"].lower() not in MARKER_NAMES
            ):
                raise ValueError("Green-marker RGB-D requires the reviewed marker-and-surface setup")
        if camera_runs:
            if kwargs.get("hardware_control") or task_setup is not None or perception_mode != MARKER_RGBD:
                raise ValueError("Camera-only graph runs require the unbound read-only marker configuration")
            camera_artifact(workflow_path, robot_id, task.strip())
        self.camera_runs = camera_runs
        self.camera_run_root = state_root / "camera-runs"
        self.workflow_path = workflow_path
        self.task_setup = task_setup
        self.task_prompt = task.strip()
        self.marker_simulation_review = matches_marker_workflow(workflow_path, robot_id, self.task_prompt)
        self.calibration_id = calibration_id
        self.underlying_models = underlying_models.copy()
        self.reference_perception = reference_perception
        self.perception_mode = perception_mode
        self._checking_scene = asyncio.Lock()
        self._next_scene_check = 0.
        if perception_mode == MARKER_RGBD:
            self.underlying_models["perception"] = {
                "method": MARKER_RGBD, "input": "paired overhead RGB-D", "processor": "CPU", "model": None,
            }
        state_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.replays = GaPCameraReplay(
            state_root / "replays", robot_id=robot_id, origin=PUBLIC_CAMERA_ORIGIN, model=APPROACH,
            capture_preparation=True,
        )
        self._hosted_script = _native_script()
        super().__init__(
            session_api=session_api, robot_id=robot_id, camera_origin=PUBLIC_CAMERA_ORIGIN,
            metadata_root=state_root,
            api_factory=lambda: GaPSessionAPI(session_api, robot_id=robot_id, supports_trajectories=True),
            extra_providers={PROVIDER: self.make_provider}, default_provider=PROVIDER, **kwargs,
        )
        self.past_runs = IntegrationRuns(self.past_runs, [{
            "database": str(self.run_names.path), "replay_root": str(self.replays.root),
            "robot_id": self.robot_id,
        }])

    async def maintenance(self):
        await asyncio.to_thread(self.replays.recover_pending)
        await super().maintenance()

    def page(self):
        native = super().page()
        marker = b'<script src="/static/hosted.js?'
        status = b'<p id="message" role="status" aria-live="polite">Connecting to your browser session\xe2\x80\xa6</p>'
        source = (b'<a href="https://github.com/andlyu/blupe-remote-yam#run-the-blupe-playground-locally" '
                  b'target="_blank" rel="noopener noreferrer">Run locally')
        if native.count(marker) != 1 or native.count(status) != 1 or native.count(source) != 2:
            raise RuntimeError("The pinned BluPe playground asset hook changed")
        simulation_link = (
            f'<p class="gap-sim-entry"><a href="{REVIEW_PATH}">Review simulation runs</a></p>'.encode()
            if self.marker_simulation_review else b""
        )
        return native.replace(
            marker, b'<link rel="stylesheet" href="/static/graph-as-policy.css">\n  '
            b'<script src="/static/graph-as-policy.js" defer></script>\n  ' + marker,
        ).replace(
            status, status + b'<div id="gapCameraStatus" role="status" aria-live="polite" hidden></div>'
            b'<div id="gapRecorderStatus" role="status" aria-live="polite" hidden></div>'
            b'<div id="gapScene" hidden>'
            b'<button type="button" id="gapCheckScene">Check pen and keyboard</button>'
            b'<span id="gapSceneResult" role="status" aria-live="polite" aria-atomic="true">'
            b'Read the top camera without moving the arms.</span></div>'
            b'\n      <details id="gapRunTiming" hidden open>'
            b'<summary>Recorded run timing</summary><ul id="gapRunTimingItems"></ul></details>'
            + simulation_link,
        ).replace(
            b'<button id="pastRunsCloudView"', b'<button id="pastRunsCloudView" hidden disabled',
        ).replace(
            source, b'<a href="https://github.com/andlyu/blupe-graph-as-policy" '
                    b'target="_blank" rel="noopener noreferrer">GaP source code',
        )

    async def public_extension(self, scope, receive, send, headers):
        if scope["method"] == "GET":
            if self.marker_simulation_review and (
                scope["path"] == REVIEW_PATH or scope["path"].startswith(REVIEW_PATH + "/")
            ):
                asset = review_asset(scope["path"])
                if asset is None:
                    raise RequestError(404, "No simulation evidence at that address.")
                await self.respond(send, 200, *asset)
                return True
            match = re.fullmatch(r"/api/marker-runs/([0-9a-f]{32})", scope["path"])
            if match:
                try:
                    data = (self.camera_run_root / (match[1] + ".json")).read_bytes()
                except FileNotFoundError:
                    raise RequestError(404, "No camera run with that ID.") from None
                await self.respond(send, 200, data, "application/json; charset=utf-8")
                return True
            if scope["path"] == "/static/graph-as-policy.css":
                asset = Path(__file__).with_name("playground.css").read_bytes()
                await self.respond(send, 200, asset, "text/css; charset=utf-8")
                return True
            if scope["path"] == "/static/graph-as-policy.js":
                asset = Path(__file__).with_name("playground.js").read_bytes()
                await self.respond(send, 200, asset, "text/javascript; charset=utf-8")
                return True
            if scope["path"] == "/static/hosted.js":
                await self.respond(send, 200, self._hosted_script, "text/javascript; charset=utf-8")
                return True
            if scope["path"] == "/api/run-catalog":
                query = parse_qs(scope.get("query_string", b"").decode(errors="replace"))
                if "cloud" in query.get("view", []):
                    await self.json(send, 400, {"error": "Use the runs table to browse replays."})
                    return True
        return await super().public_extension(scope, receive, send, headers)

    def _inspect_scene(self):
        camera = ApiDepth(PUBLIC_CAMERA_ORIGIN, robot_id=self.robot_id, timeout=5)
        try:
            report = json.loads(camera.read("/calibration", 256_000))
            control = station_control(self.robot_id, report, self.calibration_id)
            return inspect_marker_scene(control, camera.capture(report=report), self.calibration_id)
        finally:
            camera.connection.close()

    async def action_extension(self, path, visitor, payload, cookies, send):
        run = path == "/api/marker-run"
        if run and (not self.camera_runs or self.hardware_control):
            raise RequestError(403, "Live camera-only runs are unavailable on this deployment.")
        if not run and path != "/api/marker-scene":
            return await super().action_extension(path, visitor, payload, cookies, send)
        if self.perception_mode != MARKER_RGBD:
            raise RequestError(404, "This workflow has no green pen detector.")
        if run:
            runner = payload.get("runner_name")
            if (set(payload) != {"runner_name"} or not isinstance(runner, str)
                    or not 1 <= len(runner.strip()) <= 32 or not runner.isprintable()
                    or runner.strip().lower() in {"anonymous", "automated", "autonomous", "guest"}
                    or "@" in runner or not any(c.isalpha() for c in runner)):
                raise RequestError(400, "Enter your public name without contact information.")
        elif payload:
            raise RequestError(400, "The check uses only the configured station and top camera.")
        if self._checking_scene.locked() or time.monotonic() < self._next_scene_check:
            raise RequestError(429, "The top camera is busy. Try again in a few seconds.")
        async with self._checking_scene:
            self._next_scene_check = time.monotonic() + 3
            try:
                if run:
                    result = await asyncio.to_thread(run_camera_graph, self.workflow_path, self.robot_id,
                                                     self.calibration_id, self.task_prompt, runner.strip(),
                                                     self.camera_run_root)
                else:
                    result = await asyncio.to_thread(self._inspect_scene)
            except (MarkerNotFound, KeyboardNotFound) as exc:
                raise RequestError(422, f"{exc}. Check the overhead view and try again.") from None
            except (ValueError, RuntimeError, OSError, PipelineError) as exc:
                if run:
                    raise RequestError(503, "The camera workflow failed. No arm commands were sent.") from None
                logger.warning("Scene inspection unavailable (%s)", type(exc).__name__)
                raise RequestError(503, "No fresh calibrated top frame. Check the camera and try again.") from None
        await self.json(send, 200, result)
        return True

    def make_provider(self, model, directory):
        if model != APPROACH:
            raise RequestError(400, "Choose Graph-as-Policy")
        try:
            self.replays.check_recording()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            logger.warning("Recorder check failed (%s)", type(exc).__name__)
            raise RequestError(503, "Replay recording is unavailable. Check storage and the FFmpeg H.264 "
                                    "encoder before joining the queue.") from None
        depth = ApiDepth(PUBLIC_CAMERA_ORIGIN, robot_id=self.robot_id)
        try:
            report = json.loads(depth.read("/calibration", 256_000))
            return GraphAsPolicy(
                workflow_path=self.workflow_path, recording_root=directory,
                robot_id=self.robot_id, calibration_report=report, calibration_id=self.calibration_id,
                underlying_models=self.underlying_models, overhead=depth,
                reference_perception=self.reference_perception, task_setup=self.task_setup,
                perception_mode=self.perception_mode,
            )
        except (ValueError, RuntimeError, OSError, PipelineError) as exc:
            raise RequestError(503, "Graph-as-Policy needs a valid workflow and station calibration. "
                                    "Check the reviewed task setup if configured.") from exc
        finally:
            depth.connection.close()

    def validate_launch(self, visitor, payload, paid):
        super().validate_launch(visitor, payload, paid)
        if not self.hardware_control:
            raise RequestError(503, "This Graph-as-Policy playground is read-only.")
        if not self.replays.ready():
            raise RequestError(503, "Replay recording is unavailable. Check that FFmpeg is installed.")
        if payload.get("provider") != PROVIDER or payload.get("model") != APPROACH:
            raise RequestError(400, "Choose Graph-as-Policy")
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or prompt.strip() != self.task_prompt:
            raise RequestError(400, "Use the task configured for this workflow")
        name, email = payload.get("runner_name"), payload.get("email")
        if not isinstance(name, str) or name.strip().lower() in {"", "anonymous", "automated", "autonomous", "guest"}:
            raise RequestError(400, "Confirm your name before joining")
        if (not isinstance(email, str) or email.count("@") != 1
                or not all(email.split("@")) or len(email) > 200 or any(c.isspace() for c in email)):
            raise RequestError(400, "Confirm your email before joining")
        if payload.get("execution_mode", "interactive") not in ("interactive", "automated_verification"):
            raise RequestError(400, "Choose an explicit supported execution mode")
        if any(payload.get(key) for key in ("api_key", "endpoint", "executor", "email_run_video")):
            raise RequestError(400, "Use the configured Graph-as-Policy runner")
        if self.reference_perception is not None and not self.reference_perception.workers_connected():
            raise RequestError(503, "The Graph-as-Policy perception worker is disconnected. "
                                    "The playground needs to reconnect it before a run can start.")

    def launch(self, visitor, payload, *, paid=False, provider_transform=None):
        timing = {"server_received_at": time.time()}
        browser_at = payload.get("browser_run_submitted_at")
        if type(browser_at) in (int, float) and 0 < browser_at < 253402300800:
            timing["browser_submitted_at"] = browser_at

        def set_run_context(provider):
            provider.runner_name = payload["runner_name"].strip()
            provider.execution_mode = payload.get("execution_mode", "interactive")
            configured = provider_transform(provider) if provider_transform else provider
            configured.home_feedback_sink = partial(_retain_home_feedback, visitor.controller)
            timing["workflow_ready_at"] = time.time()
            return configured

        result = super().launch(visitor, payload, paid=paid, provider_transform=set_run_context)
        visitor.controller._session_api.note("gap_run_submission", timing, visitor.runner_session_id)
        visitor.controller._interactions.add("gap_run_submission", "Run form submitted.", **timing)
        try:
            self.replays.start(visitor.controller)
        except Exception as exc:
            visitor.controller._interactions.add(
                "replay_failed", "Public recording could not start. Stop or follow the run live.",
                cause_type=type(exc).__name__,
            )
        return result

    async def session_extension(self, cookies, visitor):
        data, headers = await super().session_extension(cookies, visitor)
        data["gap_scene_check"] = self.perception_mode == MARKER_RGBD
        if not self.hardware_control:
            try:
                workflow = json.loads(self.workflow_path.read_bytes())
            except (OSError, ValueError):
                workflow = None
            meta = workflow.get("meta") if isinstance(workflow, dict) else None
            if isinstance(meta, dict) and meta.get("task_setup_sha256") == UNBOUND_SETUP:
                data["gap_launch_notice"] = (
                    "Read-only playground. This workflow needs a reviewed setup for the robot arm and work area."
                )
                if self.perception_mode == MARKER_RGBD:
                    data["gap_launch_notice"] = (
                        "Read-only playground. The top camera can locate the pen and keyboard. "
                        "Run needs a reviewed setup for the arm and grasp."
                    )
        if self.camera_runs:
            data["gap_camera_run"] = True
            data["gap_launch_notice"] = (
                "Run Graph-as-Policy on the live top camera. The graph stops before arm movement."
            )
        return {**data, "default_provider": PROVIDER,
                "read_only": not self.hardware_control, "configured_providers": {PROVIDER: {
            "label": APPROACH, "model": APPROACH, "task": self.task_prompt,
            "underlying_models": self.underlying_models,
            "help": "Executes a reviewed Graph-as-Policy workflow on the selected BluPe station.",
        }}}, headers
