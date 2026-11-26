"""Perspective-projected rotation-ring geometry and segment hit testing.

Extracted from the legacy stage widget for reuse by the new GizmoOverlay.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple


def compute_3d_gizmo_ring_geometry(
    cx: float,
    cy: float,
    radius_px: float,
    axis_normal: Tuple[float, float, float],
    offset_norm: float = 0.0,
    num_segments: int = 48,
) -> Dict[str, object]:
    """
    Unity `Handles.RotationHandle` 3D Ring Geometry & Tangent Solver:
    Computes the 2D projected points and exact per-vertex screen-space unit tangent vectors `(tx, ty)`
    of a 3D rotation ring centered at `(cx, cy)` whose plane is perpendicular to `axis_normal = (nx, ny, nz)`
    in camera/view space (`+X` Right, `+Y` Up, `+Z` Toward Viewer).
    Because `axis_normal` is oriented by the right-hand rule for increasing `channel_id`,
    every point's tangent `(tx, ty)` points in the exact screen direction that increases `channel_id`!
    """
    nx, ny, nz = float(axis_normal[0]), float(axis_normal[1]), float(axis_normal[2])
    ln = math.sqrt(nx * nx + ny * ny + nz * nz)
    if ln < 1e-6:
        nx, ny, nz = 0.0, 0.0, 1.0
    else:
        nx, ny, nz = nx / ln, ny / ln, nz / ln

    # Keep nearly edge-on rings slightly open (0.16 min |nz|) so they are always visible & clickable like Unity
    if abs(nz) < 0.16:
        nz = 0.16 if nz >= 0.0 else -0.16
        ln2 = math.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / ln2, ny / ln2, nz / ln2

    # Right-handed orthonormal basis (u, v, n) with u x v = n
    if abs(ny) < 0.82:
        rx, ry, rz = 0.0, 1.0, 0.0
    else:
        rx, ry, rz = 1.0, 0.0, 0.0

    # u = normalize(r x n)
    ux = ry * nz - rz * ny
    uy = rz * nx - rx * nz
    uz = rx * ny - ry * nx
    ul = math.sqrt(ux * ux + uy * uy + uz * uz)
    if ul < 1e-6:
        ux, uy, uz = 1.0, 0.0, 0.0
    else:
        ux, uy, uz = ux / ul, uy / ul, uz / ul

    # v = n x u
    vx = ny * uz - nz * uy
    vy = nz * ux - nx * uz
    vz = nx * uy - ny * ux

    pts: List[Tuple[float, float, float]] = []
    tangents: List[Tuple[float, float]] = []
    best_front_theta = 0.0
    best_front_z = -999.0
    best_front_idx = 0

    for i in range(num_segments):
        theta = (2.0 * math.pi * i) / float(num_segments)
        ct, st = math.cos(theta), math.sin(theta)
        px = cx + radius_px * (ct * ux + st * vx)
        py = cy - radius_px * (ct * uy + st * vy)
        pz = ct * uz + st * vz
        pts.append((px, py, pz))

        # Screen tangent d(px, py)/d(theta) for right-hand rotation around n
        rtx = -st * ux + ct * vx
        rty = -(-st * uy + ct * vy)
        t_len = math.sqrt(rtx * rtx + rty * rty)
        if t_len > 1e-5:
            tangents.append((rtx / t_len, rty / t_len))
        else:
            tangents.append((1.0, 0.0))

        if pz > best_front_z:
            best_front_z = pz
            best_front_theta = theta
            best_front_idx = i

    # For face-on Z-roll rings (|nz| > 0.84), place the zero-reference handle at the top (12 o'clock)
    if abs(nz) > 0.84:
        best_top_y = 1e9
        for i, (px, py, _pz) in enumerate(pts):
            if py < best_top_y:
                best_top_y = py
                best_front_idx = i
                best_front_theta = (2.0 * math.pi * i) / float(num_segments)

    clamped_off = max(-1.0, min(1.0, float(offset_norm)))
    handle_theta = best_front_theta + clamped_off * (math.pi * 0.48)
    ch, sh_s = math.cos(handle_theta), math.sin(handle_theta)
    hx = cx + radius_px * (ch * ux + sh_s * vx)
    hy = cy - radius_px * (ch * uy + sh_s * vy)
    tx = -sh_s * ux + ch * vx
    ty = -(-sh_s * uy + ch * vy)
    t_len = math.sqrt(tx * tx + ty * ty)
    if t_len > 1e-5:
        tx, ty = tx / t_len, ty / t_len
    else:
        tx, ty = 1.0, 0.0

    # Shaded sector polygon from best_front_theta to handle_theta (Unity rotation pie wedge)
    sector_poly: List[Tuple[float, float]] = []
    if abs(clamped_off) > 0.015:
        sector_poly.append((cx, cy))
        steps = max(4, int(abs(clamped_off) * 18))
        for s_i in range(steps + 1):
            t_f = s_i / float(steps)
            th = best_front_theta + (handle_theta - best_front_theta) * t_f
            c_s, s_s = math.cos(th), math.sin(th)
            sx = cx + radius_px * (c_s * ux + s_s * vx)
            sy = cy - radius_px * (c_s * uy + s_s * vy)
            sector_poly.append((sx, sy))

    return {
        "pts": pts,
        "tangents": tangents,
        "front_pos": (pts[best_front_idx][0], pts[best_front_idx][1]),
        "front_tangent": tangents[best_front_idx],
        "handle_pos": (hx, hy),
        "tangent": (tx, ty),
        "sector_poly": sector_poly,
        "axis_normal": (nx, ny, nz),
    }


def _point_to_segment_dist_2d(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> Tuple[float, float, float, float]:
    """Returns `(dist, closest_x, closest_y, t_clamped)` from `(px, py)` to segment `(x1, y1)-(x2, y2)`."""
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-8:
        return (math.hypot(px - x1, py - y1), x1, y1, 0.0)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    cx = x1 + t * dx
    cy = y1 + t * dy
    return (math.hypot(px - cx, py - cy), cx, cy, t)
