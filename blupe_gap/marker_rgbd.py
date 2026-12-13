"""Locate the demo's green marker with the aligned overhead RGB-D frame."""

import numpy as np
from scipy.ndimage import label
from scipy.spatial.transform import Rotation

from gap_core.types import OrientedBoundingBox
from remote_yam.api_depth import DepthSnapshot, factory_ray
from remote_yam.camera_calibration import rigid


MARKER_RGBD = "green_marker_rgbd"
MARKER_NAMES = {"green marker", "green pen"}


class MarkerNotFound(ValueError):
    pass


def green_marker_pixels(snapshot: DepthSnapshot) -> tuple[np.ndarray, np.ndarray]:
    r, g, b = np.moveaxis(snapshot.rgb.astype(np.int16), -1, 0)
    other = np.maximum(r, b)
    green = (g >= 45) & (g - other >= 22) & (4 * g >= 5 * other)
    components, _ = label(green, structure=np.ones((3, 3)))
    sizes = np.bincount(components.ravel())[1:]
    candidates = np.flatnonzero((sizes >= 40) & (sizes <= green.size * .025)) + 1
    if len(candidates) != 1:
        raise MarkerNotFound("Expected one distinct green marker in the overhead image")
    rows, cols = np.nonzero(components == candidates[0])
    height, width = green.shape
    if rows.min() == 0 or rows.max() == height - 1 or cols.min() == 0 or cols.max() == width - 1:
        raise MarkerNotFound("The green marker extends outside the overhead image")
    return rows, cols


def overhead_camera_rays(snapshot: DepthSnapshot, rows, cols, arm: str):
    if snapshot.metadata["camera"] != "top" or arm not in ("left", "right"):
        raise ValueError("Localization needs the overhead RGB-D frame and one arm")
    camera = snapshot.calibration["cameras"]["top"]
    intrinsics = camera.get("depth_intrinsics")
    if intrinsics is None:
        raise ValueError("Localization needs factory-aligned depth")
    if any(intrinsics["coeffs"]):
        rays = np.array([factory_ray(intrinsics, int(u), int(v)) for u, v in zip(cols, rows)])
    else:
        rays = np.column_stack(((cols - intrinsics["ppx"]) / intrinsics["fx"],
                                (rows - intrinsics["ppy"]) / intrinsics["fy"], np.ones(len(rows))))
    transform = rigid(camera["T_base_camera"][arm])
    return rays @ transform[:3, :3].T, transform[:3, 3]


def locate_green_marker(snapshot: DepthSnapshot, arm: str) -> OrientedBoundingBox:
    rows, cols = green_marker_pixels(snapshot)
    depth = snapshot.depth[rows, cols]
    valid = np.isfinite(depth) & (depth > 0)
    if valid.sum() < max(30, .8 * len(depth)):
        raise MarkerNotFound("The green marker has too little measured depth")
    rays, origin = overhead_camera_rays(snapshot, rows[valid], cols[valid], arm)
    points = rays * depth[valid, None] + origin

    # JPEG chroma can bleed beyond the marker onto the bench or keys. A
    # separate height layer must not pull the measured box toward that surface.
    # Keep sloped marker surfaces continuous and require a dominant layer.
    by_height = np.argsort(points[:, 2])
    gaps = np.flatnonzero(np.diff(points[by_height, 2]) >= .004) + 1
    if gaps.size:
        layer = max(np.split(by_height, gaps), key=len)
        if len(layer) < max(30, .75 * len(points)):
            raise MarkerNotFound("The green region has ambiguous depth layers")
        points = points[layer]

    # Fit the long axis in the arm-base plane. Keep the full observed extent,
    # including the height range used to verify support on the keyboard.
    origin = points.mean(axis=0)
    _, _, axes = np.linalg.svd(points[:, :2] - origin[:2], full_matrices=False)
    x, y = axes[0]
    basis = np.array([[x, -y, 0.], [y, x, 0.], [0., 0., 1.]])
    local = (points - origin) @ basis
    lower, upper = local.min(axis=0), local.max(axis=0)
    length, width, height = upper - lower
    if not (.04 <= length <= .25 and .003 <= width <= .06 and length >= 2.5 * width and height <= .04):
        raise MarkerNotFound("The measured green region does not have the expected marker shape")
    center = origin + basis @ ((upper + lower) / 2)
    return {
        "center": dict(zip("xyz", center.tolist(), strict=True)),
        "extent": dict(zip("xyz", ((upper - lower) / 2).tolist(), strict=True)),
        "orientation": dict(zip("xyzw", Rotation.from_matrix(basis).as_quat().tolist(), strict=True)),
    }
