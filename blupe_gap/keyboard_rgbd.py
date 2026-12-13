"""Measure a visible keyboard landing patch from the marker demo's top camera."""

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from remote_yam.api_depth import DepthSnapshot

from .marker_rgbd import green_marker_pixels, overhead_camera_rays
from .task_setup import PlacementSurface


class KeyboardNotFound(ValueError):
    pass


def _landing_pixels(snapshot: DepthSnapshot) -> tuple[int, int, int, int]:
    marker_rows, marker_cols = green_marker_pixels(snapshot)
    height, width = snapshot.depth.shape
    dark = (snapshot.rgb.max(axis=2) <= 90).astype(np.uint8)
    dark[:, :int(marker_cols.max()) + max(2, width // 100)] = 0
    margin = height // 3
    dark[:max(0, int(marker_rows.min()) - margin)] = 0
    dark[min(height, int(marker_rows.max()) + margin):] = 0
    closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((7, 7), dtype=np.uint8))
    # Preserve long rows of keys while removing gripper fingers or cables
    # that touch the keyboard's edge in the overhead view.
    joined = cv2.morphologyEx(closed, cv2.MORPH_OPEN, np.ones((1, width // 7), dtype=np.uint8))
    _, _, regions, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    keyboards = [
        (int(x), int(y), int(w), int(h))
        for x, y, w, h, area in regions[1:]
        if w >= .20 * width and h >= .08 * height and w >= 2 * h and area >= .70 * w * h
    ]
    if len(keyboards) != 1:
        raise KeyboardNotFound("Expected one keyboard-shaped region to the right of the marker")
    x, y, w, h = keyboards[0]
    # The left section of the keys is visible even when the frame crops the far end.
    inset = max(7, height // 50)
    right = min(x + w - inset, x + width // 3, width - inset)
    return x + inset, y + inset, right, y + h - inset


def _support_plane(points: np.ndarray) -> tuple[np.ndarray, float]:
    center = np.median(points, axis=0)
    horizontal = points[:, :2] - center[:2]
    design = np.column_stack((horizontal, np.ones(len(points))))
    initial = np.linalg.lstsq(design, points[:, 2], rcond=None)[0]
    error = points[:, 2] - design @ initial
    stable = np.abs(error - np.median(error)) <= .012
    if stable.sum() < .85 * len(points):
        raise KeyboardNotFound("The selected keys do not form a consistent landing surface")
    fitted = np.linalg.lstsq(design[stable], points[stable, 2], rcond=None)[0]
    error = points[:, 2] - design @ fitted
    if np.count_nonzero(error > .018) >= 4:
        raise KeyboardNotFound("Depth shows an obstruction on the keyboard landing patch")
    normal = np.array([-fitted[0], -fitted[1], 1.])
    intercept = fitted[2] - fitted[:2] @ center[:2] + np.percentile(error[stable], 70)
    if normal[2] / np.linalg.norm(normal) < .97:
        raise KeyboardNotFound("The keyboard landing patch is tilted")
    return normal, float(intercept)


def measure_keyboard_surface(snapshot: DepthSnapshot, arm: str) -> PlacementSurface:
    left, top, right, bottom = _landing_pixels(snapshot)
    rows, cols = np.mgrid[top:bottom:2, left:right:2]
    rows, cols = rows.ravel(), cols.ravel()
    depth = snapshot.depth[rows, cols]
    valid = np.isfinite(depth) & (depth > 0)
    if valid.sum() < max(50, .78 * len(depth)):
        raise KeyboardNotFound("The keyboard landing patch has too little measured depth")
    rays, origin = overhead_camera_rays(snapshot, rows[valid], cols[valid], arm)
    normal, intercept = _support_plane(rays * depth[valid, None] + origin)

    corners_u = np.array([left, right - 1, right - 1, left])
    corners_v = np.array([top, top, bottom - 1, bottom - 1])
    rays, origin = overhead_camera_rays(snapshot, corners_v, corners_u, arm)
    directions = rays @ normal
    if np.any(np.abs(directions) < 1e-6):
        raise KeyboardNotFound("Could not project the keyboard corners onto the landing surface")
    ray_distance = (intercept - normal @ origin) / directions
    if not np.all(np.isfinite(ray_distance) & (ray_distance > 0)):
        raise KeyboardNotFound("Could not project the keyboard corners onto the landing surface")
    corners = rays * ray_distance[:, None] + origin
    center = corners.mean(axis=0)
    across = (corners[1] - corners[0]) + (corners[2] - corners[3])
    axis_x = across / np.linalg.norm(across)
    axis_z = normal / np.linalg.norm(normal)
    axis_y = np.cross(axis_z, axis_x)
    basis = np.column_stack((axis_x, axis_y, axis_z))
    # The projected rectangle can be skewed. Use the distance to its closest
    # edge as a limit for each half-extent, keeping every corner inside the keys.
    local = (corners - center) @ basis[:, :2]
    edges = np.roll(local, -1, axis=0) - local
    inward = np.column_stack((-edges[:, 1], edges[:, 0]))
    inward *= np.sign(np.einsum("ij,ij->i", inward, -local))[:, None]
    half_extents = np.min(np.abs(local), axis=0)
    demand = np.abs(inward) @ half_extents
    allowance = np.einsum("ij,ij->i", inward, -local)
    half_extents *= min(1., float(np.min(allowance / demand)))
    if np.any(half_extents < [.065, .035]):
        raise KeyboardNotFound("The visible keyboard area has too little room for the marker")
    return {
        "center": dict(zip("xyz", center.tolist(), strict=True)),
        "half_extents_m": half_extents.tolist(),
        "orientation": dict(zip("xyzw", Rotation.from_matrix(basis).as_quat().tolist(), strict=True)),
        "contact_tolerance_m": .012,
    }
