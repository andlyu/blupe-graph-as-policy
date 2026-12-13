"""Plug the provider into the native BluPe playground with a configured workflow."""

import json
from pathlib import Path

from gap_core.errors import PipelineError
from playground import HostedRunner, RequestError
from remote_yam.api_depth import ApiDepth
from remote_yam.controller_workspace import workspace_for_robot

from . import APPROACH, PROVIDER
from .policy import GraphAsPolicy
from .transport import GaPSessionAPI


class GaPPlayground(HostedRunner):
    def __init__(self, *, workflow_path: Path, task: str, calibration_id: str,
                 underlying_models: dict, session_api: str, robot_id: str, **kwargs):
        if not session_api or not workspace_for_robot(robot_id):
            raise ValueError("A supported BluPe YAM station and session backend are required")
        if not workflow_path.is_file() or not task.strip() or not calibration_id:
            raise ValueError("Configure the reviewed workflow, task and station calibration")
        self.workflow_path = workflow_path
        self.task_prompt = task.strip()
        self.calibration_id = calibration_id
        self.underlying_models = underlying_models.copy()
        self.depth = ApiDepth(kwargs.get("camera_origin") or session_api, robot_id=robot_id)
        super().__init__(
            session_api=session_api, robot_id=robot_id,
            api_factory=lambda: GaPSessionAPI(session_api, robot_id=robot_id, supports_trajectories=True),
            extra_providers={PROVIDER: self.make_provider}, default_provider=PROVIDER, **kwargs,
        )

    def make_provider(self, model, directory):
        if model != APPROACH:
            raise RequestError(400, "Choose Graph-as-Policy")
        try:
            report = json.loads(self.depth.read("/calibration", 256_000))
            return GraphAsPolicy(
                workflow_path=self.workflow_path, recording_root=directory,
                robot_id=self.robot_id, calibration_report=report, calibration_id=self.calibration_id,
                underlying_models=self.underlying_models,
            )
        except (ValueError, RuntimeError, OSError, PipelineError) as exc:
            raise RequestError(503, "Graph-as-Policy needs a valid workflow and station calibration.") from exc

    def validate_launch(self, visitor, payload, paid):
        super().validate_launch(visitor, payload, paid)
        if payload.get("provider") != PROVIDER or payload.get("model") != APPROACH:
            raise RequestError(400, "Choose Graph-as-Policy")
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or prompt.strip() != self.task_prompt:
            raise RequestError(400, "Use the task configured for this workflow")
        name, email = payload.get("runner_name"), payload.get("email")
        if not isinstance(name, str) or name.strip().lower() in {"", "anonymous", "automated", "autonomous"}:
            raise RequestError(400, "Confirm your name before joining")
        if (not isinstance(email, str) or email.count("@") != 1
                or not all(email.split("@")) or len(email) > 200 or any(c.isspace() for c in email)):
            raise RequestError(400, "Confirm your email before joining")
        if payload.get("execution_mode", "interactive") not in {"interactive", "automated_verification"}:
            raise RequestError(400, "Choose an explicit supported execution mode")
        if any(payload.get(key) for key in ("api_key", "endpoint", "executor", "email_run_video")):
            raise RequestError(400, "Use the configured Graph-as-Policy runner")

    def launch(self, visitor, payload, *, paid=False, provider_transform=None):
        def set_run_context(provider):
            provider.runner_name = payload["runner_name"].strip()
            provider.execution_mode = payload.get("execution_mode", "interactive")
            return provider_transform(provider) if provider_transform else provider

        return super().launch(visitor, payload, paid=paid, provider_transform=set_run_context)

    async def session_extension(self, cookies, visitor):
        data, headers = await super().session_extension(cookies, visitor)
        return {**data, "configured_providers": {PROVIDER: {
            "label": APPROACH, "model": APPROACH, "task": self.task_prompt,
            "underlying_models": self.underlying_models,
        }}}, headers
