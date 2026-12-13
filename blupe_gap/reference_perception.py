"""Use GaP's pinned reference perception skill on a calibrated BluPe frame."""

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from time import monotonic

import numpy as np
from gap.runtime.context import NodeContext
from gap.runtime.tool_bundle_manager import ToolBundleManager
from gap.skills import SkillsRegistry
from gap_core.errors import PerceptionFailed
from gap_core.tools import ToolRegistry
from gap_core.types import CameraFrame, OrientedBoundingBox, matrix_to_pose
from remote_yam.camera_calibration import rigid

from . import REFERENCE_VISION_MODEL
from .reference_weights import worker_environment


SKILLS_REVISION = "752dfbd96968d4d08379f8111765efbf6457800b"
PERCEPTION_BUNDLES = ("grounding-dino", "vlm", "sam3", "geometry")


class ReferencePerceptionUnavailable(RuntimeError):
    pass


def reference_camera(snapshot, arm: str) -> CameraFrame:
    if arm not in ("left", "right") or snapshot.metadata["camera"] != "top":
        raise ValueError("Reference perception requires the overhead camera and an arm base")
    camera = snapshot.calibration["cameras"]["top"]
    intrinsics = camera.get("depth_intrinsics")
    if intrinsics is None or any(intrinsics["coeffs"]):
        raise ValueError("Reference perception requires rectified, factory-aligned RGB-D")
    return {
        "name": "top",
        "rgb": snapshot.rgb,
        "depth": snapshot.depth,
        "intrinsics": np.array([
            [intrinsics["fx"], 0, intrinsics["ppx"]],
            [0, intrinsics["fy"], intrinsics["ppy"]],
            [0, 0, 1],
        ], dtype=np.float64),
        "pose": matrix_to_pose(rigid(camera["T_base_camera"][arm])),
    }


class ReferencePerception:
    def __init__(self, skills: SkillsRegistry, tools: ToolRegistry):
        self._tools = tools
        self._recipe = skills.get("perceiving-objects").canonical_scripts["perceive_dino_vlm"].module
        # The reference demo assumes an episode owns a process. The hosted
        # runner serves multiple leases, so never reuse a cached container
        # cloud or persist image-derived cache entries across visitors.
        self._recipe._CACHE_ENABLED = False
        self._recipe._static_container_anchor = lambda _object_name, result: result

    def warm_image_tools(self) -> dict[str, float]:
        """Exercise the local image workers before the playground admits runs."""
        image = np.full((120, 160, 3), 32, dtype=np.uint8)
        image[35:85, 45:115] = (25, 100, 200)
        box = {"x1": 45., "y1": 35., "x2": 115., "y2": 85.}
        ctx = NodeContext(self._tools, node_id="blupe_reference_startup")
        timings = {}
        for name, inputs, result_field in (
            ("grounding-dino.detect", {"query": "blue rectangle."}, "detections"),
            ("sam3.segment_box", {"box": box}, "masks"),
            ("sam3.segment_text", {"query": "blue rectangle"}, "masks"),
        ):
            started = monotonic()
            try:
                result = ctx.tool(name, image=image, **inputs)
                if not isinstance(result, dict) or not isinstance(result.get(result_field), list):
                    raise ValueError(f"Missing {result_field} list")
            except Exception as exc:
                raise ReferencePerceptionUnavailable(
                    f"Reference perception startup failed in {name}. Review the worker log."
                ) from exc
            timings[name] = monotonic() - started
        return timings

    def locate(self, camera: CameraFrame, object_name: str) -> OrientedBoundingBox:
        if (not isinstance(object_name, str) or not 1 <= len(object_name.strip()) <= 160
                or not object_name.isprintable()):
            raise ValueError("Supply a short object name for reference perception")
        ctx = NodeContext(self._tools, node_id="blupe_reference_perception")
        try:
            detection = self._recipe.run(ctx, cameras=[camera], object_name=object_name.strip())
            if not detection["found"]:
                raise PerceptionFailed(f"Reference perception did not find {object_name.strip()!r}")
            box = ctx.tool("geometry.filter_and_compute_obb", points=detection["cloud"])["obb"]
        except PerceptionFailed:
            raise
        except Exception as exc:
            raise ReferencePerceptionUnavailable("A reference perception tool failed. Review the worker log.") from exc
        try:
            fields = {"center": "xyz", "extent": "xyz", "orientation": "wxyz"}
            result = {field: {axis: float(box[field][axis]) for axis in axes}
                      for field, axes in fields.items()}
            values = (value for vector in result.values() for value in vector.values())
            if (not all(np.isfinite(value) for value in values)
                    or any(value < 0 for value in result["extent"].values())
                    or not np.isclose(np.linalg.norm(list(result["orientation"].values())), 1.0, atol=1e-5)):
                raise ValueError("Expected finite box coordinates and a unit quaternion")
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ReferencePerceptionUnavailable("Reference perception returned invalid box geometry") from exc
        return result


@contextmanager
def open_reference_perception(checkout: Path):
    def git(*args):
        try:
            return subprocess.check_output(["git", "-C", str(checkout), *args],
                                           text=True, stderr=subprocess.PIPE).strip()
        except subprocess.CalledProcessError as exc:
            raise ValueError("Reference perception needs a readable Open Robot Skills Git checkout") from exc

    if git("rev-parse", "HEAD") != SKILLS_REVISION or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError(f"Reference perception needs the unmodified Open Robot Skills revision {SKILLS_REVISION}")
    if (os.environ.get("GAP_VLM_PROVIDER") != "vertex"
            or os.environ.get("GAP_VLM_MODEL") != REFERENCE_VISION_MODEL
            or not (os.environ.get("GAP_VLM_PROJECT_ID") or os.environ.get("GOOGLE_CLOUD_PROJECT"))):
        raise ValueError(f"Configure Vertex AI and {REFERENCE_VISION_MODEL} for the reference vision tool")

    cache = os.environ.get("BLUPE_GAP_REFERENCE_CACHE")
    if not cache:
        raise ValueError("Set BLUPE_GAP_REFERENCE_CACHE to the dedicated checkpoint cache")
    image_env = worker_environment(Path(cache))

    skills = SkillsRegistry()
    skills.discover(checkout / "skills", only=["perceiving-objects"])
    skills.discover(checkout / "tools", kind="tool", only=list(PERCEPTION_BUNDLES))
    for name in PERCEPTION_BUNDLES:
        serving = skills.get(name).meta.serving
        serving.env.update(UV_LOCKED="1", UV_OFFLINE="1", UV_PROJECT_ENVIRONMENT=".venv")
        if name in ("grounding-dino", "sam3"):
            serving.env.update(image_env)
    tools = ToolRegistry()
    perception = ReferencePerception(skills, tools)
    manager = ToolBundleManager(skills, tools)
    try:
        manager.boot_all(PERCEPTION_BUNDLES)
        required = {"grounding-dino.detect", "vlm.query", "vlm.query_yes_no",
                    "sam3.segment_box", "sam3.segment_text", "geometry.mask_to_world_points",
                    "geometry.filter_and_compute_obb"}
        missing = sorted(name for name in required if name not in tools)
        if missing:
            raise ReferencePerceptionUnavailable("Reference tool catalog is missing " + ", ".join(missing))
        yield perception
    finally:
        manager.shutdown_all()
