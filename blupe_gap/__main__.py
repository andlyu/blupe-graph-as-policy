"""Launch the standalone BluPe Graph-as-Policy playground."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys

import uvicorn

from .marker_rgbd import MARKER_RGBD
from .playground import GaPPlayground
from .reference_perception import open_reference_perception
from .reference_weights import checkpoint_revisions
from .task_setup import load_task_setup


def read_config(path: Path) -> dict:
    config = json.loads(path.read_text())
    text_fields = ("workflow_path", "state_root", "task", "calibration_id",
                   "session_api", "robot_id", "public_origin")
    required = {*text_fields, "underlying_models"}
    if not isinstance(config, dict) or not required <= set(config) <= required | {"task_setup_path", "perception_mode"}:
        raise ValueError("Set the playground configuration fields: " + ", ".join(sorted(required)))
    if any(not isinstance(config[field], str) or not config[field].strip() for field in text_fields):
        raise ValueError("Playground configuration paths and labels must be nonempty strings")
    if not isinstance(config["underlying_models"], dict):
        raise ValueError("Set underlying_models to an object containing public model provenance")
    for field in ("workflow_path", "state_root"):
        config[field] = (path.parent / config[field]).resolve()
    if "task_setup_path" in config:
        setup_path = config.pop("task_setup_path")
        if not isinstance(setup_path, str) or not setup_path.strip():
            raise ValueError("task_setup_path must be a nonempty path")
        config["task_setup"] = load_task_setup((path.parent / setup_path).resolve())
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path, help="Operator-owned playground JSON")
    parser.add_argument("--port", type=int, default=8080, help="Loopback port for the HTTPS reverse proxy")
    parser.add_argument("--read-only", action="store_true", help="Serve the playground without admitting robot runs")
    parser.add_argument("--camera-runs", action="store_true",
                        help="Run the unbound marker graph until its grasp check, with no hardware control")
    parser.add_argument("--reference-skills", type=Path, help="Pinned Open Robot Skills checkout with installed reference tool bundles")
    parser.add_argument("--reference-worker", help="OpenSSH host alias for private GPU perception")
    args = parser.parse_args()
    if args.camera_runs and not args.read_only:
        parser.error("Camera-only graph runs require --read-only")
    if args.reference_worker and not args.reference_skills:
        parser.error("--reference-worker requires --reference-skills")
    with ExitStack() as resources:
        try:
            config = read_config(args.config)
            if config.get("perception_mode") == MARKER_RGBD and args.reference_skills:
                parser.error("Use either green-marker RGB-D or the reference perception workers")
            app = GaPPlayground(**config, hardware_control=not args.read_only, camera_runs=args.camera_runs)
            if not args.read_only:
                if not app.replays.ready():
                    parser.error("Physical runs require FFmpeg for replay recording. Install FFmpeg or use --read-only.")
                if args.reference_skills:
                    perception = resources.enter_context(open_reference_perception(
                        args.reference_skills, worker_host=args.reference_worker))
                    timings = perception.warm_image_tools()
                    print("Reference image workers ready: " + json.dumps(timings), file=sys.stderr, flush=True)
                    app.underlying_models["verified_checkpoint_revisions"] = checkpoint_revisions()
                    app.reference_perception = perception
        except (ValueError, OSError, RuntimeError) as exc:
            parser.error(str(exc))
        uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
