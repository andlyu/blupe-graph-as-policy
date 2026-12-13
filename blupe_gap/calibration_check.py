"""Compare overhead RGB-D against surveyed points near the grasp and placement."""

import argparse
import json
import math
from pathlib import Path

from remote_yam.api_depth import ApiDepth, require_depth_age
from remote_yam.controller_workspace import workspace_for_robot
from remote_yam.roboharness_control import ARMS, fields, number, vector
from remote_yam.roboharness_replay import API as CAMERA_ORIGIN

from .task_setup import load_task_setup, task_setup_snapshot


LOCATIONS = ("grasp", "placement")


def load_references(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8"))
    fields(spec, ("robot_id", "calibration_id", "arm", "references"))
    if (not isinstance(spec["robot_id"], str) or workspace_for_robot(spec["robot_id"]) is None
            or spec["arm"] not in ARMS):
        raise ValueError("Identify a supported YAM station and one arm")
    if not isinstance(spec["calibration_id"], str) or not spec["calibration_id"].strip():
        raise ValueError("Identify the calibration selected on the station")
    references = spec["references"]
    fields(references, LOCATIONS)
    for label in LOCATIONS:
        point = references[label]
        fields(point, ("pixel", "surveyed_base_m", "maximum_error_m"))
        pixel = point["pixel"]
        if not isinstance(pixel, list) or len(pixel) != 2 or any(type(v) is not int or v < 0 for v in pixel):
            raise ValueError(f"{label} pixel needs integer u and v in the native RGB-D frame")
        vector(point["surveyed_base_m"], 3, f"{label} surveyed point")
        if number(point["maximum_error_m"], f"{label} maximum error") <= 0:
            raise ValueError(f"{label} maximum error must be positive")
    grasp, placement = (references[label] for label in LOCATIONS)
    if grasp["pixel"] == placement["pixel"] or grasp["surveyed_base_m"] == placement["surveyed_base_m"]:
        raise ValueError("Supply two separate surveyed points")
    return spec


def compare(snapshot, spec: dict) -> dict:
    if (snapshot.metadata["camera"] != "top" or snapshot.metadata["robot_id"] != spec["robot_id"]
            or snapshot.metadata["calibration_id"] != spec["calibration_id"]):
        raise ValueError("Overhead frame does not match the surveyed station and calibration")
    frame_age = snapshot.age()
    require_depth_age(frame_age)
    results = {}
    for label in LOCATIONS:
        reference = spec["references"][label]
        measured = snapshot.measure(*reference["pixel"], arm=spec["arm"])
        distance = math.dist(measured["point_base_m"], reference["surveyed_base_m"])
        results[label] = {
            **reference,
            "measured_base_m": measured["point_base_m"],
            "error_m": distance,
            "patch_spread_m": measured["patch_spread_m"],
            "valid_samples": measured["valid_samples"],
            "within_tolerance": distance <= reference["maximum_error_m"],
        }
    return {
        "robot_id": spec["robot_id"], "calibration_id": spec["calibration_id"], "arm": spec["arm"],
        "captured_at": snapshot.metadata["captured_at"], "frame_age_s": frame_age,
        "calibration_status": snapshot.calibration["quality"].get("status"),
        "references": results, "within_tolerance": all(point["within_tolerance"] for point in results.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("references", type=Path, help="Independently surveyed references for this scene")
    parser.add_argument("--task-setup", type=Path, help="Reviewed setup for the same station, calibration and arm")
    parser.add_argument("--camera-origin", default=CAMERA_ORIGIN, help="BluPe RGB-D origin")
    args = parser.parse_args()
    setup_sha256 = None
    try:
        spec = load_references(args.references)
        if args.task_setup is not None:
            setup = load_task_setup(args.task_setup)
            mismatches = [field for field in ("robot_id", "calibration_id", "arm") if setup[field] != spec[field]]
            if mismatches:
                raise ValueError(f"Survey and reviewed task setup disagree on {', '.join(mismatches)}")
            _, setup_sha256 = task_setup_snapshot(setup)
        camera = ApiDepth(args.camera_origin, robot_id=spec["robot_id"])
        try:
            report = json.loads(camera.read("/calibration", 256_000))
            if report.get("calibration_id") != spec["calibration_id"]:
                raise ValueError("Live station calibration differs from the surveyed calibration")
            receipt = compare(camera.capture(report=report), spec)
        finally:
            camera.connection.close()
    except (ValueError, RuntimeError, OSError) as exc:
        parser.error(str(exc))
    if setup_sha256 is not None:
        receipt["task_setup_sha256"] = setup_sha256
    print(json.dumps(receipt, allow_nan=False, indent=2))
    return 0 if receipt["within_tolerance"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
