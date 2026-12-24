"""Generalized 3-part (dovetail-clamped) or 2-part clay press mold generator.

Extracts and generalizes the validated tooth press mold concept: two
flat-backed halves meeting on a parting plane, asymmetric locating pins,
flash gutter with radial vents, gusseted grip ears, and a volumetric clay
measuring sleeve + pusher.

In ``base_style = "two_piece"`` (default), the lower body is split along a
vertical plane (``y = 0`` after rotating the mesh by ``split_angle_deg``) so
deep or undercut organic shapes are freed by spreading the base pieces apart
instead of pulling vertically out of a deep cavity. Nothing slides on wet
clay: face-to-face diamond registration pins align the seam, and two flat
**dovetail clamp bed plates** drop straight down into offset grooves on the
outer ``+/-X`` walls, bridging the seam across the full side height.

In ``base_style = "solid"``, the lower body stays a single block (classic
two-half press mold).

Mesh note: organic scans (e.g. the included 1.5 M-triangle tooth mesh) run
cavity and face-breaking groove booleans via ``manifold3d`` through
``trimesh``; blank blocks, sleeve, pusher, and clamps are built as exact
``build123d`` solids.

Examples:
    python press_mold.py
    python press_mold.py --set fired_length_mm=32 --set shrinkage_percent=11.5
    python press_mold.py --set base_style=solid --no-export
    python press_mold.py --scan-splits --scan-step 15
    python press_mold.py --mesh my_scan.stl --set up_axis=z --set fired_length_mm=35

Print PLA, exported backs down (clamps flat-bed-down), supports off,
0.12-0.16 mm layers.
"""

import argparse
import json
import math
import tempfile
from pathlib import Path

import numpy as np
import trimesh

from build123d import (
    Align,
    Axis,
    Box,
    BuildPart,
    BuildSketch,
    Cylinder,
    GeomType,
    Locations,
    Mode,
    Plane,
    Polygon,
    Pos,
    RectangleRounded,
    Rot,
    chamfer,
    export_stl,
    extrude,
    fillet,
)

# --- parameters: all overridable with --set NAME=VALUE ----------------------
mesh_path = "assets/real_tooth_original.stl"  # relative to this script, or absolute
up_axis = "y"                   # input axis pointing toward the upper cap: x/-x/y/-y/z/-z
split_angle_deg = 0.0           # Z rotation before splitting on y = 0 (see --scan-splits)
scale_axis = "z"                # "z" (mold height), "max" (longest dim), or "none" (native mm)
parting_z_mode = "auto_equator" # "auto_equator" (widest horizontal ring) or "fraction"
parting_z_fraction = 0.5        # used when parting_z_mode = "fraction" (0=bottom, 1=top)
parting_z_offset_mm = 0.0       # manual shift added to parting plane Z

fired_length_mm = 25.4          # target fired clay dimension (used for "z" or "max" scale_axis)
shrinkage_percent = 12.0        # wet -> fired shrinkage (wet = fired / (1 - s))
base_style = "two_piece"        # "two_piece" (3-part split base + clamps) or "solid" (2-part)

# tooth-specific root straightening warp (only runs automatically on real_tooth_original.stl)
tooth_root_warp = "auto"        # "auto", "on", or "off"
anchor_straighten_percent = 35.0  # 0 = scanned curve as-is, 100 = straight roots

# mold block sizing & flash system (plastic-only; does not scale with clay shrinkage)
land_mm = 3.0                   # flat sealing face between cavity mouth and gutter
gutter_width_mm = 5.0           # flash gutter ring width (cut into both parts)
gutter_depth_mm = 1.5           # gutter depth per part
wall_mm = 9.0                   # block wall outside the gutter
floor_mm = 10.0                 # base material below the lowest cavity point
cap_back_mm = 12.0              # upper material above the highest cavity point
block_corner_radius_mm = 10.0
mouth_corner_radius_mm = 2.0

# asymmetric locating pins (base -> upper cap)
pin_a_diameter_mm = 8.0         # large locating pin (base A / -x side)
pin_b_diameter_mm = 6.0         # small locating pin (base B / +x side)
pin_height_mm = 6.0
pin_clearance_mm = 0.25         # radial clearance in upper sockets
pin_chamfer_mm = 0.6
pin_y_offset_mm = 8.0           # pins sit off the vent axes

# grip ears & radial flash vents
ear_reach_mm = 6.0              # grip tabs, 45 deg gusseted undersides
ear_width_mm = 18.0
vent_angles_deg = (45.0, 60.0, 120.0, 135.0, 225.0,
                   240.0, 300.0, 315.0)  # ears block +/-y, grooves block +/-x
vent_width_mm = 3.0

# split-base seam channel (two_piece only)
seam_land_mm = 2.0              # land around cavity cut on the split faces
seam_channel_width_mm = 3.0     # seam fin collection channel width
seam_channel_depth_mm = 1.2     # per piece

# external dovetail clamps (two_piece only)
# None = auto-compute cleanly from pin band and block dimensions
groove_mouth_half_mm = 2.0      # groove mouth half-width at the wall face
groove_back_half_mm = 4.0       # groove half-width at its floor (45 deg flank)
groove_depth_mm = 2.0           # groove depth into the wall
groove_offset_y_mm = None       # auto -> clear of locating pins (17.0 mm for tooth defaults)
clamp_bed_width_mm = None       # auto -> spans both grooves with margin (46.0 mm for tooth defaults)
clamp_bed_thickness_mm = 4.0
clamp_grip_above_parting_mm = 3.0  # pull lip beside the upper half
clamp_clearance_mm = 0.25       # all-around tongue/groove fit

# face registration diamond pins on A entering pockets in B (two_piece only)
reg_pin_across_flats_mm = 4.0
reg_pin_clearance_mm = 0.25
reg_pin_length_mm = 4.0
reg_pin_x_mm = None             # auto -> clear of seam channel and outer wall (20.0 mm for tooth defaults)
reg_pin_center_z_mm = None      # auto -> beside lower cavity tips (-22.0 mm for tooth defaults)

# clay charge measuring sleeve + pusher
excess_percent = 8.0            # extra clay over cavity volume, becomes flash
sleeve_wall_mm = 4.0
pusher_clearance_mm = 0.4       # radial, pusher disk in sleeve bore
pusher_disk_thickness_mm = 4.0
pusher_stem_diameter_mm = 12.0
pusher_stem_length_mm = 25.0

# back identification dot pockets (base A: 1, base B: 2, upper: 3; solid: 1 lower, 2 upper)
back_marker_diameter_mm = 10.0
back_marker_depth_mm = 0.6

# validation gates
clay_flex_taper_limit_mm = 0.6
clay_flex_collision_limit_mm3 = 50.0
max_bed_mm = 256.0

# --- tooth-specific root curve windows (native model coords, roots at -Y) ---
_TRUNK_WINDOW_MODEL_Y = (-6.0, -3.5)
_WARP_FULL_MODEL_Y = -9.5       # full straightening at and below this height
_WARP_BLEND_MODEL_Y = -6.0      # blend to zero displacement at and above

_SCRIPT_DIR = Path(__file__).resolve().parent


# ---- helpers & validation --------------------------------------------------
def _is_auto(value):
    return value is None or (isinstance(value, str) and value.lower() == "auto")


def _resolve_mesh_path():
    p = Path(mesh_path)
    return p if p.is_absolute() else _SCRIPT_DIR / p


def _auto_groove_offset_y():
    if _is_auto(groove_offset_y_mm):
        return round(
            max(
                pin_y_offset_mm + pin_a_diameter_mm / 2 + groove_back_half_mm + 1.0,
                groove_back_half_mm + 2.0,
            ),
            2,
        )
    return float(groove_offset_y_mm)


def _auto_clamp_bed_width(groove_offset_y):
    if _is_auto(clamp_bed_width_mm):
        return round(2.0 * (groove_offset_y + groove_back_half_mm + 2.0), 2)
    return float(clamp_bed_width_mm)


def _diamond_vertices(radius, cz=0.0, cy=0.0):
    """Square-rotated-45 (diamond) section vertices: every face is 45 deg so
    bores and pins print support-free and self-center."""
    return [
        (cy - radius, cz),
        (cy, cz + radius),
        (cy + radius, cz),
        (cy, cz - radius),
    ]


def _diamond_radius(across_flats):
    return across_flats * math.sqrt(2) / 2


def check_interface():
    assert base_style in ("two_piece", "solid"), (
        "base_style must be 'two_piece' or 'solid'"
    )
    assert up_axis in ("x", "-x", "y", "-y", "z", "-z"), (
        "up_axis must be one of: x, -x, y, -y, z, -z"
    )
    assert scale_axis in ("z", "max", "none"), (
        "scale_axis must be 'z', 'max', or 'none'"
    )
    assert parting_z_mode in ("auto_equator", "fraction"), (
        "parting_z_mode must be 'auto_equator' or 'fraction'"
    )
    assert 0.0 < parting_z_fraction < 1.0, "parting_z_fraction must be between 0 and 1"
    assert tooth_root_warp in ("auto", "on", "off"), (
        "tooth_root_warp must be 'auto', 'on', or 'off'"
    )
    assert 0 <= shrinkage_percent < 25, "shrinkage_percent out of range (0-25)"
    if scale_axis != "none":
        assert fired_length_mm > 5, "fired_length_mm too small to press"
    assert 0 <= anchor_straighten_percent <= 100, "anchor_straighten_percent 0-100"
    assert land_mm >= 1.5 and gutter_width_mm >= 3, "flash land/gutter too narrow"
    assert wall_mm >= pin_a_diameter_mm / 2 + 0.4, "pin would break the block wall"
    assert floor_mm >= gutter_depth_mm + 2, "gutter would break the base floor"
    assert cap_back_mm >= pin_height_mm + 2, "sockets would break the upper back"
    assert block_corner_radius_mm > wall_mm, "gutter ring corners need radius room"
    assert pin_b_diameter_mm + 1.0 < pin_a_diameter_mm, "pins must differ to key parts"
    assert pin_clearance_mm >= 0.15, "socket clearance too tight for printed pins"
    assert 0 <= excess_percent <= 30, "excess_percent out of range"
    assert sleeve_wall_mm >= 2 and pusher_clearance_mm >= 0.2, "sleeve/pusher sizing"
    assert _WARP_FULL_MODEL_Y < _TRUNK_WINDOW_MODEL_Y[0], "warp windows overlap"
    assert seam_land_mm >= 1.5 and seam_channel_depth_mm >= 0.8

    # dovetail grooves: 45 deg flanks, offset strictly clear of the seam
    assert abs((groove_back_half_mm - groove_mouth_half_mm) - groove_depth_mm) < 1e-6, (
        "groove flanks must be 45 deg"
    )
    groove_y = _auto_groove_offset_y()
    clamp_w = _auto_clamp_bed_width(groove_y)
    assert groove_y - groove_back_half_mm > 0, (
        "grooves must sit clear of the seam (a seam-centered groove cannot clamp)"
    )
    assert clamp_w / 2 > groove_y + groove_back_half_mm + 1.0, (
        "clamp bed must span both grooves with margin"
    )
    assert clamp_clearance_mm >= 0.15 and reg_pin_clearance_mm >= 0.15


def _up_axis_matrix(axis):
    """Right-handed (det = +1) rotation matrix mapping `axis` onto +Z."""
    if axis == "z":
        return np.eye(4)
    if axis == "-z":
        return np.array([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, -1.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    if axis == "y":
        # (x, y, z) -> (x, -z, y); exact match to the original tooth mold transform
        return np.array([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, -1.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    if axis == "-y":
        return np.array([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, -1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    if axis == "x":
        return np.array([
            [0.0, 0.0, -1.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    if axis == "-x":
        return np.array([
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ])
    raise ValueError(f"Unsupported up_axis: {axis}")


def _rot_z_matrix(angle_deg):
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([
        [c, -s, 0.0, 0.0],
        [s, c, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ])


# ---- mesh loading & preparation --------------------------------------------
def load_mesh(path=None):
    target = Path(path) if path is not None else _resolve_mesh_path()
    if not target.exists():
        raise SystemExit(f"Mesh file not found: {target}")
    loaded = trimesh.load(target, force="mesh")
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.dump(concatenate=True)
    # weld per-face STL vertices so edge-manifold checks are meaningful
    loaded.merge_vertices()
    if not loaded.is_watertight:
        raise SystemExit(f"{target} is not watertight; repair before building a mold")
    return loaded, target


def straighten_anchors(mesh, percent):
    """Straighten the inward curve of the tooth's two roots by `percent` %.

    Displaces each root lobe per-slice toward its straight trunk centerline in
    x only, blending smoothly to zero at the trunk so the crown is untouched
    and the mesh stays watertight.
    """
    vertices = np.array(mesh.vertices)
    y = vertices[:, 1]
    if percent == 0:
        return mesh, {"tip_gap_mm": None, "max_crown_shift_mm": 0.0}

    lo, hi = _TRUNK_WINDOW_MODEL_Y
    trunk_band = (y >= lo) & (y <= hi)
    trunk_left = float(vertices[trunk_band & (vertices[:, 0] < 0), 0].mean())
    trunk_right = float(vertices[trunk_band & (vertices[:, 0] >= 0), 0].mean())

    step = 0.2
    centers = np.arange(y.min(), _WARP_BLEND_MODEL_Y + step, step)
    interp_left = np.full(len(centers), trunk_left)
    interp_right = np.full(len(centers), trunk_right)
    for i, c in enumerate(centers):
        band = (y >= c - step / 2) & (y < c + step / 2)
        if band.sum() < 50:
            continue
        pts = vertices[band]
        lobes = pts[:, 0] < 0
        if lobes.sum():
            interp_left[i] = pts[lobes, 0].mean()
        if (~lobes).sum():
            interp_right[i] = pts[~lobes, 0].mean()

    def smooth5(a):
        padded = np.concatenate(([a[0]] * 2, a, [a[-1]] * 2))
        return np.convolve(padded, np.ones(5) / 5, mode="valid")

    interp_left = smooth5(interp_left)
    interp_right = smooth5(interp_right)

    xl = np.interp(y, centers, interp_left)
    xr = np.interp(y, centers, interp_right)

    def smoothstep(yv):
        a, b = _WARP_FULL_MODEL_Y, _WARP_BLEND_MODEL_Y
        t = np.clip((yv - b) / (a - b), 0.0, 1.0)
        return t * t * (3 - 2 * t)

    w = smoothstep(y) * (percent / 100.0)
    dx = np.where(
        vertices[:, 0] < 0,
        w * (trunk_left - xl),
        w * (trunk_right - xr),
    )
    new = mesh.copy()
    new.vertices[:, 0] += dx

    tips = y < y.min() + 1.0
    gap_before = float(
        vertices[tips & (vertices[:, 0] >= 0), 0].mean()
        - vertices[tips & (vertices[:, 0] < 0), 0].mean()
    )
    gap_after = float(
        new.vertices[tips & (new.vertices[:, 0] >= 0), 0].mean()
        - new.vertices[tips & (new.vertices[:, 0] < 0), 0].mean()
    )
    crown_shift = float(np.abs(dx[y >= _WARP_BLEND_MODEL_Y]).max())
    return new, {
        "tip_gap_mm": [gap_before, gap_after],
        "max_crown_shift_mm": crown_shift,
        "trunk_centers_mm": [trunk_left, trunk_right],
    }


def _should_apply_tooth_warp(source_path):
    if tooth_root_warp == "off":
        return False
    if tooth_root_warp == "on":
        return anchor_straighten_percent > 0
    return (
        source_path.name.lower() == "real_tooth_original.stl"
        and anchor_straighten_percent > 0
    )


def scale_to_wet(mesh, report):
    wet_scale = 1.0 / (1.0 - shrinkage_percent / 100.0)
    extents = mesh.bounds[1] - mesh.bounds[0]
    if scale_axis == "z":
        uniform = (fired_length_mm * wet_scale) / float(extents[2])
    elif scale_axis == "max":
        uniform = (fired_length_mm * wet_scale) / float(extents.max())
    else:
        uniform = wet_scale
    out = mesh.copy()
    out.apply_scale(uniform)
    report["scale_axis"] = scale_axis
    report["wet_scale"] = wet_scale
    report["uniform_scale"] = float(uniform)
    report["wet_length_mm"] = float(out.bounds[1, 2] - out.bounds[0, 2])
    report["wet_extents_mm"] = [round(float(v), 3) for v in (out.bounds[1] - out.bounds[0])]
    return out


def _find_parting_z(mesh):
    """Return parting-plane Z in oriented, scaled mesh coordinates."""
    z = mesh.vertices[:, 2]
    z_min, z_max = float(z.min()), float(z.max())
    if parting_z_mode == "fraction":
        z_eq = z_min + parting_z_fraction * (z_max - z_min) + parting_z_offset_mm
        return float(z_eq), None

    # auto_equator: widest horizontal slice radius about the mesh XY center
    r = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1])
    span = z_max - z_min
    step = max(0.05, span / 2000.0)
    edges = np.arange(z_min - step, z_max + 2 * step, step)
    idx = np.clip(np.digitize(z, edges) - 1, 0, len(edges) - 1)
    min_pts = min(50, max(5, len(z) // 500))
    best_r, z_eq = -1.0, (z_min + z_max) / 2.0
    for i in range(len(edges)):
        msk = idx == i
        if msk.sum() < min_pts:
            continue
        rr = r[msk].max()
        if rr > best_r:
            best_r = float(rr)
            z_eq = float(edges[i] + step / 2.0)
    z_eq += parting_z_offset_mm
    return float(z_eq), best_r


def prepare_mesh(extra_split_angle_deg=None):
    """Optional tooth warp, orient up_axis->+Z, rotate split angle, center XY,
    scale to wet clay size, place parting plane at z=0, and split halves."""
    report = {}
    mesh, source_path = load_mesh()
    report["mesh_file"] = source_path.name
    report["source_volume_mm3"] = float(mesh.volume)

    if _should_apply_tooth_warp(source_path):
        mesh, warp_report = straighten_anchors(mesh, anchor_straighten_percent)
        report["anchor_warp"] = warp_report
        if not mesh.is_watertight:
            raise SystemExit("anchor warp broke watertightness; refusing to build")
    else:
        report["anchor_warp"] = {"applied": False, "tip_gap_mm": None, "max_crown_shift_mm": 0.0}

    # orient up_axis -> +Z and apply split rotation about Z
    angle = split_angle_deg if extra_split_angle_deg is None else extra_split_angle_deg
    mesh = mesh.copy()
    mesh.apply_transform(_up_axis_matrix(up_axis))
    if abs(angle) > 1e-9:
        mesh.apply_transform(_rot_z_matrix(angle))
    report["up_axis"] = up_axis
    report["split_angle_deg"] = float(angle)

    # center XY bounding box if significantly off-origin (preserves exact tooth coords)
    bb = mesh.bounds
    cx = float((bb[0, 0] + bb[1, 0]) / 2.0)
    cy = float((bb[0, 1] + bb[1, 1]) / 2.0)
    if abs(cx) > 0.5 or abs(cy) > 0.5:
        mesh.apply_translation([-cx, -cy, 0.0])
        report["xy_recentered_mm"] = [round(-cx, 3), round(-cy, 3)]
    else:
        report["xy_recentered_mm"] = [0.0, 0.0]

    # scale to wet size (before parting cut so margins are in real mm)
    mesh = scale_to_wet(mesh, report)
    report["wet_volume_mm3"] = float(mesh.volume)

    # place parting plane at z = 0
    z_eq, best_r = _find_parting_z(mesh)
    z = mesh.vertices[:, 2]
    r = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1])
    if best_r is None:
        band = np.abs(z - z_eq) < max(0.05, (z.max() - z.min()) / 500.0)
        best_r = float(r[band].max()) if band.any() else float(r.max())
    above = mesh.vertices[z > z_eq + 0.001]
    below = mesh.vertices[z < z_eq - 0.001]
    above_margin = float(best_r - np.hypot(above[:, 0], above[:, 1]).max()) if len(above) else 0.0
    below_margin = float(best_r - np.hypot(below[:, 0], below[:, 1]).max()) if len(below) else 0.0
    report["equator"] = {
        "mode": parting_z_mode,
        "z_mm": float(z_eq),
        "radius_mm": float(best_r),
        "above_margin_mm": above_margin,
        "below_margin_mm": below_margin,
        "above_len_mm": float(z.max() - z_eq),
        "below_len_mm": float(z_eq - z.min()),
    }

    part = mesh.copy()
    part.apply_translation([0.0, 0.0, -z_eq])

    # validate that the parting plane actually intersects the mesh interior
    if part.bounds[0, 2] >= -0.1 or part.bounds[1, 2] <= 0.1:
        raise SystemExit(
            f"Parting plane at z={z_eq:.2f} mm leaves one half empty "
            f"(z bounds after shift: {part.bounds[0, 2]:.2f}..{part.bounds[1, 2]:.2f} mm). "
            "Try parting_z_mode=fraction or adjust parting_z_offset_mm."
        )

    bb = part.bounds
    pad = 20.0
    lower_box = trimesh.creation.box(
        extents=[bb[1, 0] - bb[0, 0] + 2 * pad, bb[1, 1] - bb[0, 1] + 2 * pad, 2000.0]
    )
    lower_box.apply_translation([(bb[0, 0] + bb[1, 0]) / 2, (bb[0, 1] + bb[1, 1]) / 2, -1000.0])
    upper_box = trimesh.creation.box(
        extents=[bb[1, 0] - bb[0, 0] + 2 * pad, bb[1, 1] - bb[0, 1] + 2 * pad, 2000.0]
    )
    upper_box.apply_translation([(bb[0, 0] + bb[1, 0]) / 2, (bb[0, 1] + bb[1, 1]) / 2, 1000.0])
    part_lower = trimesh.boolean.intersection([part, lower_box], engine="manifold")
    part_upper = trimesh.boolean.intersection([part, upper_box], engine="manifold")

    mouth_band = np.abs(part.vertices[:, 2]) < max(0.05, (bb[1, 2] - bb[0, 2]) / 500.0)
    mouth = part.vertices[mouth_band] if mouth_band.sum() >= 3 else part.vertices
    report["mouth_bbox_mm"] = [
        float(mouth[:, 0].min()),
        float(mouth[:, 0].max()),
        float(mouth[:, 1].min()),
        float(mouth[:, 1].max()),
    ]
    return part, part_lower, part_upper, report


# ---- kernel-built mold blanks ----------------------------------------------
def _rounded_box(length, width, height, radius, align_z):
    part = Box(length, width, height, align=(Align.CENTER, Align.CENTER, align_z))
    if radius > 1e-6:
        part = fillet(part.edges().filter_by(Axis.Z), radius)
    return part


def _ring(length_out, width_out, radius_out, length_in, width_in, radius_in, height, align_z):
    outer = _rounded_box(length_out, width_out, height, radius_out, align_z)
    inner = _rounded_box(length_in, width_in, height + 4.0, radius_in, align_z)
    return outer - inner


def _ear_y(upper):
    """Grip tab for the +Y side, 45 deg gusseted so it prints support-free."""
    if upper:
        pts = [(ear_reach_mm, 0), (0, 0), (0, ear_reach_mm)]
    else:
        pts = [(ear_reach_mm, 0), (0, 0), (0, -ear_reach_mm)]
    with BuildPart() as bp:
        with BuildSketch(Plane.YZ):
            Polygon(*pts)
        extrude(amount=ear_width_mm)
    return bp.part


def _ears_y(cx, cy, block_half_y, upper):
    tab = _ear_y(upper)
    tab = Pos(cx - ear_width_mm / 2, cy + block_half_y, 0) * tab
    mirrored = Pos(2 * cx, 2 * cy, 0) * Rot(0, 0, 180) * tab
    return tab + mirrored


def _marker_pocket(diameter, depth):
    return Cylinder(diameter / 2, depth + 1.0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def build_blanks(mouth_bbox, below_len_mm, above_len_mm):
    """Base and upper blank blocks with gutter, vents, pins, sockets, ears."""
    mx0, mx1, my0, my1 = mouth_bbox
    mouth_w = mx1 - mx0
    mouth_d = my1 - my0
    cx = (mx0 + mx1) / 2
    cy = (my0 + my1) / 2
    pad = land_mm + gutter_width_mm + wall_mm
    block_w = 2 * math.ceil((mouth_w / 2 + pad) * 2) / 2
    block_d = 2 * math.ceil((mouth_d / 2 + pad) * 2) / 2

    groove_offset_y = _auto_groove_offset_y()
    clamp_bed_width = _auto_clamp_bed_width(groove_offset_y)
    if base_style == "two_piece":
        min_block_d = 2 * math.ceil((groove_offset_y + groove_back_half_mm + 5.0) * 2) / 2
        if block_d < min_block_d:
            block_d = min_block_d

    h_lower = math.ceil((floor_mm + below_len_mm) * 2) / 2
    h_upper = math.ceil((cap_back_mm + above_len_mm) * 2) / 2

    lower = Pos(cx, cy, 0) * _rounded_box(
        block_w, block_d, h_lower, block_corner_radius_mm, Align.MAX
    )
    upper = Pos(cx, cy, 0) * _rounded_box(
        block_w, block_d, h_upper, block_corner_radius_mm, Align.MIN
    )

    # flash gutter ring + land, cut into both parting faces
    lower = lower - Pos(cx, cy, 0) * _ring(
        block_w - 2 * wall_mm,
        block_d - 2 * wall_mm,
        max(block_corner_radius_mm - wall_mm, 0.5),
        mouth_w + 2 * land_mm,
        mouth_d + 2 * land_mm,
        mouth_corner_radius_mm,
        gutter_depth_mm,
        Align.MAX,
    )
    upper = upper - Pos(cx, cy, 0) * _ring(
        block_w - 2 * wall_mm,
        block_d - 2 * wall_mm,
        max(block_corner_radius_mm - wall_mm, 0.5),
        mouth_w + 2 * land_mm,
        mouth_d + 2 * land_mm,
        mouth_corner_radius_mm,
        gutter_depth_mm,
        Align.MIN,
    )

    # asymmetric locating pins (base) and sockets (upper)
    pin_off_x = block_w / 2 - wall_mm / 2
    pin_spots = [(-pin_off_x, pin_y_offset_mm), (pin_off_x, -pin_y_offset_mm)]

    # radial vents from gutter through the wall to the block edge; check real pin clearance
    for angle in vent_angles_deg:
        rad = math.radians(angle)
        dx, dy = math.cos(rad), math.sin(rad)
        for px, py in pin_spots:
            proj = px * dx + py * dy
            if proj > 0:
                perp = abs(px * dy - py * dx)
                if perp <= pin_a_diameter_mm / 2 + vent_width_mm / 2 + 0.5:
                    raise SystemExit(
                        f"Vent at {angle} deg would cut locating pin at ({px:.1f}, {py:.1f}) mm. "
                        "Adjust vent_angles_deg or pin_y_offset_mm."
                    )
        if abs(dx) < 1e-9:
            t_gutter = block_d / 2 - wall_mm
        elif abs(dy) < 1e-9:
            t_gutter = block_w / 2 - wall_mm
        else:
            t_gutter = min(
                (block_w / 2 - wall_mm) / abs(dx),
                (block_d / 2 - wall_mm) / abs(dy),
            )
        vent_len = wall_mm + 4.0
        dist = t_gutter - 2.0 + vent_len / 2
        vent = Box(vent_len, vent_width_mm, gutter_depth_mm, align=(Align.CENTER, Align.CENTER, Align.MAX))
        lower = lower - Pos(cx + dx * dist, cy + dy * dist, 0) * Rot(0, 0, angle) * vent
        vent = Box(vent_len, vent_width_mm, gutter_depth_mm, align=(Align.CENTER, Align.CENTER, Align.MIN))
        upper = upper - Pos(cx + dx * dist, cy + dy * dist, 0) * Rot(0, 0, angle) * vent

    for (px, py), diameter in zip(pin_spots, (pin_a_diameter_mm, pin_b_diameter_mm)):
        pin = Cylinder(diameter / 2, pin_height_mm, align=(Align.CENTER, Align.CENTER, Align.MIN))
        top_edge = pin.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z).last
        pin = chamfer([top_edge], pin_chamfer_mm)
        lower = lower + Pos(cx + px, cy + py, 0) * pin
        socket = Cylinder(
            diameter / 2 + pin_clearance_mm,
            pin_height_mm + 0.5,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        upper = upper - Pos(cx + px, cy + py, 0) * socket

    # grip ears at +/-Y on both parts
    upper = upper + _ears_y(cx, cy, block_d / 2, upper=True)
    lower = lower + _ears_y(cx, cy, block_d / 2, upper=False)

    # back identification dot pockets (kept inside block footprint; exact v006 coords when >= 50 mm)
    if base_style == "solid":
        dx_m = 7.0 if block_w >= 50 else min(7.0, max(back_marker_diameter_mm * 0.65, block_w * 0.16))
        lower_dots = [(cx, cy)]
        upper_dots = [(cx - dx_m, cy), (cx + dx_m, cy)]
        marker_xy = {"lower": lower_dots, "upper": upper_dots}
    else:
        y_a = -13.0 if block_d >= 50 else -max(back_marker_diameter_mm * 0.7, block_d * 0.24)
        y_b = 8.0 if block_d >= 50 else max(back_marker_diameter_mm * 0.7, block_d * 0.18)
        x_b = 7.0 if block_w >= 50 else max(back_marker_diameter_mm * 0.65, block_w * 0.16)
        x_u = 9.0 if block_w >= 50 else max(back_marker_diameter_mm * 0.7, block_w * 0.20)
        lower_dots = [(cx, cy + y_a), (cx - x_b, cy + y_b), (cx + x_b, cy + y_b)]
        upper_dots = [(cx - x_u, cy), (cx, cy), (cx + x_u, cy)]
        marker_xy = {
            "base_a": [(cx, cy + y_a)],
            "base_b": [(cx - x_b, cy + y_b), (cx + x_b, cy + y_b)],
            "upper": upper_dots,
        }

    for mx, my in lower_dots:
        lower = lower - Pos(mx, my, -h_lower - 1.0) * _marker_pocket(
            back_marker_diameter_mm, back_marker_depth_mm
        )
    for mx, my in upper_dots:
        upper = upper - Pos(mx, my, h_upper - back_marker_depth_mm) * _marker_pocket(
            back_marker_diameter_mm, back_marker_depth_mm
        )

    dims = {
        "block_w": block_w,
        "block_d": block_d,
        "h_lower": h_lower,
        "h_upper": h_upper,
        "below_len_mm": below_len_mm,
        "center": [cx, cy],
        "pin_off_x": pin_off_x,
        "groove_offset_y": groove_offset_y,
        "clamp_bed_width": clamp_bed_width,
        "marker_xy": marker_xy,
    }
    return lower, upper, dims


# ---- sleeve and pusher (pure kernel solids) --------------------------------
def build_sleeve_pusher(charge_mm3):
    bore_d = (4.0 * charge_mm3 / math.pi) ** (1.0 / 3.0)
    outer = Cylinder(bore_d / 2 + sleeve_wall_mm, bore_d, align=(Align.CENTER, Align.CENTER, Align.MIN))
    inner = Cylinder(bore_d / 2, bore_d + 2.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
    sleeve = outer - Pos(0, 0, -1.0) * inner

    disk = Cylinder(
        bore_d / 2 - pusher_clearance_mm,
        pusher_disk_thickness_mm,
        align=(Align.CENTER, Align.CENTER, Align.MIN),
    )
    disk_edge = disk.edges().filter_by(GeomType.CIRCLE).sort_by(Axis.Z).first
    disk = chamfer([disk_edge], 0.5)
    stem = Cylinder(
        pusher_stem_diameter_mm / 2,
        pusher_stem_length_mm,
        align=(Align.CENTER, Align.CENTER, Align.MIN),
    )
    pusher = disk + Pos(0, 0, pusher_disk_thickness_mm) * stem
    return sleeve, pusher, bore_d


# ---- mesh assembly and helpers ---------------------------------------------
def tessellate(shape, name):
    tmp = Path(tempfile.gettempdir()) / f"press_mold_{name}.stl"
    export_stl(shape, tmp, tolerance=0.02, angular_tolerance=0.1)
    mesh = trimesh.load(tmp)
    # OCCT writes per-face STL vertices; weld at 1e-4 mm so edge-manifold holds
    mesh.merge_vertices(digits_vertex=4)
    if not mesh.is_volume:
        raise SystemExit(f"tessellated {name} is not a volume")
    return mesh


def _intersection_volume(a, b):
    hit = trimesh.boolean.intersection([a, b], engine="manifold")
    return float(hit.volume) if hit is not None and len(hit.faces) else 0.0


def _clean_mesh(mesh):
    """Weld near-coincident vertices and drop degenerate faces so exported
    float32 STLs reload watertight, without breaking a valid volume."""
    for digits in (5, 6, 7):
        out = mesh.copy()
        out.merge_vertices(digits_vertex=digits)
        out.update_faces(out.nondegenerate_faces())
        out.remove_unreferenced_vertices()
        if out.is_volume:
            return out
    return mesh


def _split_y(mesh):
    """Split a mesh on the y=0 plane into (y<0, y>0) watertight halves."""
    bb = mesh.bounds
    left = trimesh.creation.box(
        extents=[bb[1, 0] - bb[0, 0] + 40.0, 2000.0, bb[1, 2] - bb[0, 2] + 40.0]
    )
    left.apply_translation([(bb[0, 0] + bb[1, 0]) / 2, -1000.0, (bb[0, 2] + bb[1, 2]) / 2])
    right = trimesh.creation.box(
        extents=[bb[1, 0] - bb[0, 0] + 40.0, 2000.0, bb[1, 2] - bb[0, 2] + 40.0]
    )
    right.apply_translation([(bb[0, 0] + bb[1, 0]) / 2, 1000.0, (bb[0, 2] + bb[1, 2]) / 2])
    return (
        trimesh.boolean.intersection([mesh, left], engine="manifold"),
        trimesh.boolean.intersection([mesh, right], engine="manifold"),
    )


def _resolve_layout(dims, part_lower):
    """Resolve auto-computed registration pin positions against real block & cavity bounds."""
    tb = part_lower.bounds
    cx = dims["center"][0]
    half_w = dims["block_w"] / 2
    outer_seam_half_x = max(abs(tb[0, 0] - cx), abs(tb[1, 0] - cx)) + seam_land_mm + seam_channel_width_mm
    pin_tip = _diamond_radius(reg_pin_across_flats_mm + 2 * reg_pin_clearance_mm * math.sqrt(2))

    if _is_auto(reg_pin_x_mm):
        preferred = round(half_w - wall_mm / 2 - 1.5, 2)
        min_x = outer_seam_half_x + pin_tip + 0.5
        max_x = half_w - pin_tip - 1.0
        if min_x <= preferred <= max_x:
            pin_x = preferred
        elif min_x <= max_x:
            pin_x = round((min_x + max_x) / 2.0, 2)
        else:
            raise SystemExit(
                f"Not enough side margin for face registration pins "
                f"(cavity+seam half-width {outer_seam_half_x:.1f} mm, block half-width {half_w:.1f} mm). "
                "Increase wall_mm or reduce reg_pin_across_flats_mm."
            )
    else:
        pin_x = abs(float(reg_pin_x_mm))
        if pin_x + pin_tip + 1.0 >= half_w:
            raise SystemExit(
                f"reg_pin_x_mm={pin_x} breaks outer wall (half_w={half_w:.1f} mm)."
            )

    if _is_auto(reg_pin_center_z_mm):
        pin_z = -round(
            min(
                dims["h_lower"] - pin_tip - 3.0,
                max(gutter_depth_mm + pin_tip + 4.0, dims["below_len_mm"] - 2.5),
            ),
            1,
        )
    else:
        pin_z = float(reg_pin_center_z_mm)

    assert pin_z + pin_tip < -gutter_depth_mm - 0.5, (
        f"Registration pin at z={pin_z:.1f} mm collides with flash gutter."
    )
    assert pin_z - pin_tip > -dims["h_lower"] + 0.5, (
        f"Registration pin at z={pin_z:.1f} mm breaks base bottom."
    )
    return pin_x, pin_z


def _seam_ring_solid(part_lower):
    """Rounded-rect flash channel around the cavity's cut outline on the split faces.
    Open at z=0 so it drains into the horizontal flash gutter."""
    tb = part_lower.bounds
    x0, x1 = tb[0, 0], tb[1, 0]
    z0 = tb[0, 2]
    inner_w = (x1 - x0) + 2 * seam_land_mm
    inner_h = (0.0 - z0) + seam_land_mm
    outer_w = inner_w + 2 * seam_channel_width_mm
    outer_h = inner_h + seam_channel_width_mm
    dz = (outer_h - inner_h) / 2.0
    with BuildPart() as bp:
        with BuildSketch(Plane.XZ):
            RectangleRounded(outer_w, outer_h, 3.0)
            with Locations((0, dz)):
                RectangleRounded(inner_w, inner_h, 2.0, mode=Mode.SUBTRACT)
        extrude(amount=seam_channel_depth_mm, both=True)
    xc = (x0 + x1) / 2
    zc = (z0 - seam_land_mm - seam_channel_width_mm) / 2
    return Pos(xc, 0, zc) * bp.part


def _groove_solid(side_x, block_half_x, h_lower, center_y, cx, cy):
    """Dovetail groove cut into one +/-x outer wall, offset off the seam.
    Open past the parting face at z=0 for top-down insertion; 0.5 mm bottom seat."""
    wall = cx + side_x * block_half_x
    mouth = wall + side_x * 0.5
    floor = wall - side_x * groove_depth_mm
    m = groove_mouth_half_mm
    b = groove_back_half_mm
    local_y = center_y
    pts = [
        (mouth, cy + local_y - m),
        (floor, cy + local_y - b),
        (floor, cy + local_y + b),
        (mouth, cy + local_y + m),
    ]
    if side_x < 0:
        pts = [
            (mouth, cy - local_y - m),
            (floor, cy - local_y - b),
            (floor, cy - local_y + b),
            (mouth, cy - local_y + m),
        ]
    with BuildPart() as bp:
        with BuildSketch(Plane.XY):
            Polygon(*pts)
        extrude(amount=h_lower)
    return Pos(0, 0, -h_lower + 0.5) * bp.part


def _dovetail_clamp(h_lower, block_half_x, groove_offset_y, clamp_bed_width, cx=0.0, cy=0.0):
    """External flat bed clamp with two 45 deg dovetail tongues dropping into
    the +/-y grooves on one +/-x wall. Rotate 180 deg about Z (around center)
    for the opposite wall."""
    c = clamp_clearance_mm
    wall = block_half_x + 0.1  # 0.1 mm standoff prevents coplanar boolean slivers
    depth = groove_depth_mm - c
    floor = wall - depth
    m = groove_mouth_half_mm - c
    b = m + depth
    clamp = None
    tongue_top = -clamp_clearance_mm
    tongue_bottom = -h_lower + 0.5 + clamp_clearance_mm
    for g in (-groove_offset_y, groove_offset_y):
        with BuildPart() as bp:
            with BuildSketch(Plane.XY):
                Polygon([(wall, g - m), (floor, g - b), (floor, g + b), (wall, g + m)])
            extrude(amount=tongue_top - tongue_bottom)
        tongue = Pos(0, 0, tongue_bottom) * bp.part
        clamp = tongue if clamp is None else clamp + tongue
    bed = Box(
        clamp_bed_thickness_mm,
        clamp_bed_width,
        h_lower + clamp_grip_above_parting_mm,
        align=(Align.MIN, Align.CENTER, Align.MIN),
    )
    bed = Pos(wall, 0, -h_lower) * bed
    return Pos(cx, cy, 0) * (clamp + bed)


def _reg_pin(side, reg_pin_x, reg_pin_z, cx=0.0, pocket=False):
    """Diamond registration pin on base A (+y protrusion) or pocket in base B."""
    across = reg_pin_across_flats_mm
    depth = reg_pin_length_mm
    if pocket:
        across += 2 * reg_pin_clearance_mm * math.sqrt(2)
        depth += 0.5
    px = cx + side * reg_pin_x
    with BuildPart() as bp:
        with BuildSketch(Plane.XZ):
            Polygon(*_diamond_vertices(_diamond_radius(across), cz=reg_pin_z, cy=px))
        extrude(amount=depth)
    return Pos(0, depth, 0) * bp.part


def _clamp_print_pose(clamp_mesh):
    """Lay clamp flat-bed-down (rotate -90 about y), tongues facing up."""
    out = clamp_mesh.copy()
    out.apply_transform(np.array([
        [0, 0, -1, 0],
        [0, 1, 0, 0],
        [1, 0, 0, 0],
        [0, 0, 0, 1.0],
    ]))
    out.apply_translation([0, 0, -out.bounds[0, 2]])
    assert abs(out.bounds[0, 2]) < 1e-6, "clamp print pose must sit on z=0"
    return out


def _print_pose(mesh, flip):
    out = mesh.copy()
    if flip:
        out.apply_transform(np.array([
            [1, 0, 0, 0],
            [0, -1, 0, 0],
            [0, 0, -1, 0],
            [0, 0, 0, 1.0],
        ]))
    out.apply_translation([0, 0, -out.bounds[0, 2]])
    assert abs(out.bounds[0, 2]) < 1e-6, "print pose must sit exactly on z=0"
    return out


def build_base_pieces(lower_blank, part_lower, dims, report):
    """Two-piece base: split blank at y=0, cut seam ring & manifold grooves,
    add face registration pins, subtract cavity."""
    blank = tessellate(lower_blank, "lower_blank")
    base_a, base_b = _split_y(blank)
    cx, cy = dims["center"]
    groove_offset_y = dims["groove_offset_y"]

    # seam fin channel around cavity cut on both split faces
    ring = tessellate(_seam_ring_solid(part_lower), "seam_ring")
    base_a = trimesh.boolean.difference([base_a, ring], engine="manifold")
    base_b = trimesh.boolean.difference([base_b, ring], engine="manifold")

    # dovetail grooves cut in the MESH stage (manifold3d) so mouths stay cleanly open
    block_half_x = dims["block_w"] / 2
    for side_x in (-1, 1):
        for piece_sign in (-1, 1):
            groove = tessellate(
                _groove_solid(
                    side_x,
                    block_half_x,
                    dims["h_lower"],
                    piece_sign * groove_offset_y,
                    cx,
                    cy,
                ),
                f"groove_{side_x}_{piece_sign}",
            )
            base_a = trimesh.boolean.difference([base_a, groove], engine="manifold")
            base_b = trimesh.boolean.difference([base_b, groove], engine="manifold")

    # face registration pins on A, pockets in B
    reg_pin_x, reg_pin_z = _resolve_layout(dims, part_lower)
    for side in (-1, 1):
        pin = tessellate(_reg_pin(side, reg_pin_x, reg_pin_z, cx=cx), f"reg_pin_{side}")
        base_a = trimesh.boolean.union([base_a, pin], engine="manifold")
        pocket = tessellate(
            _reg_pin(side, reg_pin_x, reg_pin_z, cx=cx, pocket=True),
            f"reg_pocket_{side}",
        )
        base_b = trimesh.boolean.difference([base_b, pocket], engine="manifold")

    # subtract full-resolution cavity
    base_a = _clean_mesh(trimesh.boolean.difference([base_a, part_lower], engine="manifold"))
    base_b = _clean_mesh(trimesh.boolean.difference([base_b, part_lower], engine="manifold"))

    report["clamps"] = {
        "groove_halfwidths_mm": [groove_mouth_half_mm, groove_back_half_mm],
        "groove_depth_mm": groove_depth_mm,
        "groove_offset_y_mm": groove_offset_y,
        "clamp_bed_width_mm": dims["clamp_bed_width"],
        "clamp_z_mm": [-dims["h_lower"], clamp_grip_above_parting_mm],
        "reg_pin_x_mm": [reg_pin_x, -reg_pin_x],
        "reg_pin_center_z_mm": reg_pin_z,
    }
    return base_a, base_b


# ---- validation checks -----------------------------------------------------
def _reverse_taper_mm(mesh, upward=True):
    z = mesh.vertices[:, 2]
    r = np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1])
    if not upward:
        z = -z
    edges = np.arange(z.min(), z.max(), 0.05)
    radii = []
    for e in edges:
        m = (z >= e) & (z < e + 0.05)
        if m.sum() < 30:
            continue
        radii.append((e, float(r[m].max())))
    worst = 0.0
    for i, (_zi, ri) in enumerate(radii):
        for _zj, rj in radii[i + 1 :]:
            if ri - rj > worst:
                worst = ri - rj
    return worst


def _check_part(name, part, report):
    if not part.is_watertight:
        raise SystemExit(f"{name} is not watertight")
    size = part.bounds[1] - part.bounds[0]
    if size.max() > max_bed_mm:
        raise SystemExit(f"{name} exceeds the {max_bed_mm} mm bed")
    report[f"{name}_size_mm"] = [round(float(v), 2) for v in size]
    report[f"{name}_volume_mm3"] = round(float(part.volume), 1)


def _check_overhangs(name, part, flip, dims, report):
    posed = _print_pose(part, flip)
    normals = posed.face_normals
    areas = posed.area_faces
    centers = posed.triangles_center
    over = (normals[:, 2] < -math.cos(math.radians(44.0))) & (centers[:, 2] > 0.5)
    report[f"{name}_overhang_area_mm2"] = round(float(areas[over].sum()), 2)
    mcx, mcy = dims["center"]
    marker_xy = dims.get("marker_xy", {})
    r_mark = back_marker_diameter_mm / 2 + 0.5
    in_marker = np.zeros(int(over.sum()), dtype=bool)
    for mx, my in marker_xy.get(name, []):
        in_marker |= np.hypot(centers[over, 0] - mx, centers[over, 1] - my) < r_mark

    if name in ("base_a", "base_b"):
        z_tip = dims["h_lower"] - dims["below_len_mm"]
        groove_offset_y = dims["groove_offset_y"]
        groove_band = (
            (centers[over, 2] >= dims["h_lower"] - 1.5)
            & (np.abs(np.abs(centers[over, 1] - mcy) - groove_offset_y) <= groove_back_half_mm + 1.0)
            & (np.abs(centers[over, 0] - mcx) >= dims["block_w"] / 2 - groove_depth_mm - 1.0)
        )
        in_channel = groove_band | (
            (centers[over, 2] >= z_tip - 5.5)
            & (centers[over, 2] <= z_tip + 0.5)
            & (np.abs(centers[over, 0] - mcx) <= dims["block_w"] / 2)
            & (np.abs(centers[over, 1] - mcy) <= seam_channel_depth_mm + 1.0)
        )
    else:
        in_channel = np.zeros(int(over.sum()), dtype=bool)

    report[f"{name}_overhang_channel_bridges_mm2"] = round(
        float(areas[over][in_marker | in_channel].sum()), 2
    )
    genuine = round(float(areas[over][~(in_marker | in_channel)].sum()), 2)
    report[f"{name}_overhang_outside_markers_mm2"] = genuine
    if genuine > 5.0:
        raise SystemExit(
            f"{name} has {genuine} mm2 of genuine support-needing overhangs; expected none"
        )


def check_solid(lower, upper, part_lower, part_upper, dims, report):
    for name, half, upward in (("lower", part_lower, True), ("upper", part_upper, False)):
        taper = _reverse_taper_mm(half, upward=upward)
        report[f"{name}_reverse_taper_mm"] = round(taper, 3)
        if taper > clay_flex_taper_limit_mm:
            raise SystemExit(
                f"{name} cavity pinch {taper:.2f} mm exceeds clay-flex limit "
                f"({clay_flex_taper_limit_mm} mm)"
            )
    for delta in (0.25, 1.0, 3.0):
        moved = part_lower.copy()
        moved.apply_translation([0, 0, delta])
        vol = _intersection_volume(lower, moved)
        report[f"release_lower_{delta}mm_mm3"] = round(vol, 6)
        if delta == 1.0 and vol > clay_flex_collision_limit_mm3:
            raise SystemExit(
                f"lower cavity collision {vol:.1f} mm3 at 1 mm lift exceeds clay-flex limit"
            )
        moved = part_upper.copy()
        moved.apply_translation([0, 0, -delta])
        vol = _intersection_volume(upper, moved)
        report[f"release_upper_{delta}mm_mm3"] = round(vol, 6)
        if delta == 1.0 and vol > clay_flex_collision_limit_mm3:
            raise SystemExit(
                f"upper cavity collision {vol:.1f} mm3 at 1 mm lift exceeds clay-flex limit"
            )
    closed = _intersection_volume(lower, upper)
    report["closed_interference_mm3"] = round(closed, 6)
    if closed > 1e-4:
        raise SystemExit("parts interfere when closed")
    _check_part("lower", lower, report)
    _check_part("upper", upper, report)
    _check_overhangs("lower", lower, False, dims, report)
    _check_overhangs("upper", upper, True, dims, report)
    return report


def check_two_piece(base_a, base_b, upper, clamps, part_lower, part_upper, dims, report):
    # lateral clay release along Y
    for delta in (0.25, 1.0, 3.0):
        moved = part_lower.copy()
        moved.apply_translation([0, delta, 0])
        report[f"release_base_a_{delta}mm_mm3"] = round(_intersection_volume(base_a, moved), 6)
        moved = part_lower.copy()
        moved.apply_translation([0, -delta, 0])
        report[f"release_base_b_{delta}mm_mm3"] = round(_intersection_volume(base_b, moved), 6)
        if delta == 1.0 and max(
            report[f"release_base_a_{delta}mm_mm3"],
            report[f"release_base_b_{delta}mm_mm3"],
        ) > clay_flex_collision_limit_mm3:
            raise SystemExit(
                "base cavity lateral collision exceeds clay-flex limit "
                f"({clay_flex_collision_limit_mm3} mm3); try --scan-splits"
            )

    # upper cap lifts vertically
    for delta in (0.25, 1.0, 3.0):
        moved = part_upper.copy()
        moved.apply_translation([0, 0, -delta])
        vol = _intersection_volume(upper, moved)
        report[f"release_upper_{delta}mm_mm3"] = round(vol, 6)
        if delta == 1.0 and vol > clay_flex_collision_limit_mm3:
            raise SystemExit(f"upper cavity collision {vol:.1f} mm3 at 1 mm lift exceeds limit")
    taper = _reverse_taper_mm(part_upper, upward=False)
    report["upper_reverse_taper_mm"] = round(taper, 3)
    if taper > clay_flex_taper_limit_mm:
        raise SystemExit(f"upper cavity pinch {taper:.2f} mm exceeds clay-flex limit")

    # seated fit & clean separation without clamps
    seated = _intersection_volume(base_a, base_b)
    report["base_seated_interference_mm3"] = round(seated, 6)
    if seated > 1e-4:
        raise SystemExit("base pieces interfere when seated")
    moved_a = base_a.copy()
    moved_a.apply_translation([0, -0.5, 0])
    apart = _intersection_volume(moved_a, base_b)
    report["base_apart_no_clamps_mm3"] = round(apart, 6)
    if apart > 1e-4:
        raise SystemExit("base pieces do not separate cleanly without clamps")

    # dovetail clamp seated fit + full vertical insertion sweep
    sweep_dz = [round(dims["h_lower"] * f, 1) for f in (0.15, 0.45, 0.72, 0.95)]
    for name, clamp in zip(("clamp_minus", "clamp_plus"), clamps):
        fit = _intersection_volume(clamp, base_a) + _intersection_volume(clamp, base_b)
        report[f"{name}_fit_mm3"] = round(fit, 6)
        if fit > 1e-4:
            raise SystemExit(f"{name} does not fit its groove with clearance")
        for dz in sweep_dz:
            moved = clamp.copy()
            moved.apply_translation([0, 0, dz])
            blocked = _intersection_volume(moved, base_a) + _intersection_volume(moved, base_b)
            report[f"{name}_insert_{dz}mm_mm3"] = round(blocked, 6)
            if blocked > 1e-4:
                raise SystemExit(
                    f"{name} cannot slide down into its grooves at +{dz} mm - "
                    "insertion path is blocked or capped"
                )

    # clamping engagement against spreading & seam shear
    moved_b = base_b.copy()
    moved_b.apply_translation([0, 0.5, 0])
    clamped_b = sum(_intersection_volume(c, moved_b) for c in clamps)
    report["clamp_spread_b_mm3"] = round(clamped_b, 4)
    if clamped_b < 0.05:
        raise SystemExit("dovetail clamps do not hook the groove against spreading (B side)")

    moved_a = base_a.copy()
    moved_a.apply_translation([0, -0.5, 0])
    clamped_a = sum(_intersection_volume(c, moved_a) for c in clamps)
    report["clamp_spread_a_mm3"] = round(clamped_a, 4)
    if clamped_a < 0.05:
        raise SystemExit("dovetail clamps do not hook the groove against spreading (A side)")

    moved_b = base_b.copy()
    moved_b.apply_translation([0.75, 0, 0])
    shear = _intersection_volume(base_a, moved_b) + sum(_intersection_volume(c, moved_b) for c in clamps)
    report["base_shear_0.75mm_mm3"] = round(shear, 4)
    if shear < 0.05:
        raise SystemExit("pins and clamps do not stop seam shear")

    # closure check
    base_union = trimesh.boolean.union([base_a, base_b], engine="manifold")
    cavity_fit = _intersection_volume(base_union, part_lower)
    report["base_cavity_fit_mm3"] = round(cavity_fit, 6)
    if cavity_fit > 1e-3:
        raise SystemExit("base cavity does not match the clay mesh")
    closed = _intersection_volume(base_union, upper)
    report["closed_interference_mm3"] = round(closed, 6)
    if closed > 1e-4:
        raise SystemExit("parts interfere when closed")

    _check_part("base_a", base_a, report)
    _check_part("base_b", base_b, report)
    _check_part("upper", upper, report)
    _check_overhangs("base_a", base_a, False, dims, report)
    _check_overhangs("base_b", base_b, False, dims, report)
    _check_overhangs("upper", upper, True, dims, report)
    return report


# ---- split azimuth scanner -------------------------------------------------
def scan_splits(step_deg=15.0):
    """Sweep split_angle_deg from 0 to <180 and report lateral withdrawal
    collision at 1 mm so you can pick the cleanest split plane for any mesh."""
    check_interface()
    _part, base_lower, _upper, base_report = prepare_mesh(extra_split_angle_deg=0.0)
    print(f"Scanning split angles for {base_report['mesh_file']} (step {step_deg:g} deg)...")
    print(f"{'Angle (deg)':>11} | {'Base A (mm3)':>12} | {'Base B (mm3)':>12} | {'Worst (mm3)':>11}")
    print("-" * 55)
    angles = np.arange(0.0, 180.0, step_deg)
    best_angle, best_worst = 0.0, float("inf")
    for angle in angles:
        rotated = base_lower.copy()
        rotated.apply_transform(_rot_z_matrix(float(angle)))
        bb = rotated.bounds
        ext = bb[1] - bb[0]
        pad = 10.0
        box = trimesh.creation.box(extents=[ext[0] + 2 * pad, ext[1] + 2 * pad, ext[2] + pad])
        box.apply_translation([(bb[0, 0] + bb[1, 0]) / 2, (bb[0, 1] + bb[1, 1]) / 2, (bb[0, 2] + bb[1, 2]) / 2 - pad / 2])
        half_a, half_b = _split_y(box)
        cav_a = trimesh.boolean.difference([half_a, rotated], engine="manifold")
        cav_b = trimesh.boolean.difference([half_b, rotated], engine="manifold")
        moved_a = rotated.copy()
        moved_a.apply_translation([0, 1.0, 0])
        moved_b = rotated.copy()
        moved_b.apply_translation([0, -1.0, 0])
        vol_a = _intersection_volume(cav_a, moved_a)
        vol_b = _intersection_volume(cav_b, moved_b)
        worst = max(vol_a, vol_b)
        print(f"{angle:11.1f} | {vol_a:12.2f} | {vol_b:12.2f} | {worst:11.2f}")
        if worst < best_worst:
            best_worst = worst
            best_angle = float(angle)
    print("-" * 55)
    print(f"Best split_angle_deg: {best_angle:g} (worst 1 mm collision: {best_worst:.2f} mm3)")
    return best_angle, best_worst


# ---- main ------------------------------------------------------------------
def build_all():
    check_interface()
    part, part_lower, part_upper, report = prepare_mesh()
    below_len = float(-part.bounds[0, 2])
    above_len = float(part.bounds[1, 2])
    lower_blank, upper_blank, dims = build_blanks(report["mouth_bbox_mm"], below_len, above_len)
    report["block_dims_mm"] = {k: v for k, v in dims.items() if k != "marker_xy"}
    upper = _clean_mesh(
        trimesh.boolean.difference([tessellate(upper_blank, "upper_blank"), part_upper], engine="manifold")
    )

    if base_style == "two_piece":
        base_a, base_b = build_base_pieces(lower_blank, part_lower, dims, report)
        cx, cy = dims["center"]
        clamp_solid = _dovetail_clamp(
            dims["h_lower"],
            dims["block_w"] / 2,
            dims["groove_offset_y"],
            dims["clamp_bed_width"],
            cx=cx,
            cy=cy,
        )
        clamp_plus = tessellate(clamp_solid, "clamp_plus")
        # rotate +x clamp 180 deg about Z around the block center for the -x side
        clamp_minus_solid = Pos(cx, cy, 0) * Rot(0, 0, 180) * Pos(-cx, -cy, 0) * clamp_solid
        clamp_minus = tessellate(clamp_minus_solid, "clamp_minus")
        check_two_piece(base_a, base_b, upper, [clamp_minus, clamp_plus], part_lower, part_upper, dims, report)
        meshes = {
            "part": part,
            "part_lower": part_lower,
            "part_upper": part_upper,
            "base_a": base_a,
            "base_b": base_b,
            "upper": upper,
            "clamp": clamp_plus,
        }
    else:
        lower = _clean_mesh(
            trimesh.boolean.difference([tessellate(lower_blank, "lower_blank"), part_lower], engine="manifold")
        )
        check_solid(lower, upper, part_lower, part_upper, dims, report)
        meshes = {
            "part": part,
            "part_lower": part_lower,
            "part_upper": part_upper,
            "lower": lower,
            "upper": upper,
        }

    charge = report["wet_volume_mm3"] * (1.0 + excess_percent / 100.0)
    sleeve, pusher, bore_d = build_sleeve_pusher(charge)
    report["clay_charge_mm3"] = round(charge, 1)
    report["sleeve_bore_mm"] = round(bore_d, 2)

    parts = {
        "lower_blank": lower_blank,
        "upper_blank": upper_blank,
        "sleeve": sleeve,
        "pusher": pusher,
    }
    if base_style == "two_piece":
        parts["clamp"] = clamp_solid
    return parts, meshes, report


def _parse_set_value(raw):
    low = raw.strip().lower()
    if low in ("none", "null"):
        return None
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        return float(raw)
    except ValueError:
        return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mesh", type=str, default=None, help="Path to watertight STL/3MF input mesh")
    parser.add_argument("--set", action="append", metavar="NAME=VALUE", help="Override a parameter")
    parser.add_argument("--out", type=Path, default=None, help="Output directory (default: ./output)")
    parser.add_argument("--no-export", action="store_true", help="Run all checks without writing STLs")
    parser.add_argument("--scan-splits", action="store_true", help="Scan split_angle_deg for cleanest release")
    parser.add_argument("--scan-step", type=float, default=15.0, help="Angle step for --scan-splits (deg)")
    args = parser.parse_args()

    if args.mesh is not None:
        globals()["mesh_path"] = args.mesh
    for pair in args.set or []:
        name, sep, value = pair.partition("=")
        if not sep or name not in globals():
            raise SystemExit(f"--set {pair}: not a parameter of this design")
        globals()[name] = _parse_set_value(value)

    if args.scan_splits:
        scan_splits(step_deg=args.scan_step)
        return

    parts, meshes, report = build_all()
    print(
        f"mesh: {report['mesh_file']} | wet height {report['wet_length_mm']:.2f} mm, "
        f"volume {report['wet_volume_mm3']:.0f} mm3, shrinkage {shrinkage_percent:g}% "
        f"(scale_axis={scale_axis}, target={fired_length_mm:g} mm)"
    )
    warp = report["anchor_warp"]
    if warp.get("tip_gap_mm"):
        print(
            f"anchors: tip gap {warp['tip_gap_mm'][0]:.2f} -> {warp['tip_gap_mm'][1]:.2f} mm "
            f"at {anchor_straighten_percent:g}% straightening; crown shift {warp['max_crown_shift_mm']:.2e} mm"
        )
    print(
        f"parting ({report['equator']['mode']}): radius {report['equator']['radius_mm']:.2f} mm, "
        f"release margins above/below {report['equator']['above_margin_mm']:.3f}/"
        f"{report['equator']['below_margin_mm']:.3f} mm"
    )
    bd = report["block_dims_mm"]
    print(
        f"blocks: {bd['block_w']:.1f} x {bd['block_d']:.1f} mm footprint, "
        f"base {bd['h_lower']:.1f} mm, upper {bd['h_upper']:.1f} mm"
    )
    if base_style == "two_piece":
        print(
            f"base pieces A/B: lateral release at 1 mm spread "
            f"{report['release_base_a_1.0mm_mm3']}/{report['release_base_b_1.0mm_mm3']} mm3; "
            f"dovetail clamps {report['clamp_spread_a_mm3']}/{report['clamp_spread_b_mm3']} mm3, "
            f"fit {report['clamp_minus_fit_mm3']}/{report['clamp_plus_fit_mm3']} mm3; "
            f"no-clamp separation {report['base_apart_no_clamps_mm3']} mm3; "
            f"shear stops {report['base_shear_0.75mm_mm3']} mm3"
        )
        print(
            f"seated interference {report['base_seated_interference_mm3']} mm3; "
            f"upper lift release {report['release_upper_1.0mm_mm3']} mm3; "
            f"closed interference {report['closed_interference_mm3']} mm3"
        )
    else:
        print(
            f"release: pinches lower/upper {report['lower_reverse_taper_mm']}/"
            f"{report['upper_reverse_taper_mm']} mm (clay-flex), collision at 1 mm lift "
            f"{report['release_lower_1.0mm_mm3']}/{report['release_upper_1.0mm_mm3']} mm3, "
            f"closed interference {report['closed_interference_mm3']} mm3"
        )
    print(
        f"clay charge: {report['clay_charge_mm3']:.0f} mm3 "
        f"(sleeve bore {report['sleeve_bore_mm']:.1f} mm), excess {excess_percent:g}%"
    )

    if args.no_export:
        return

    out = args.out or (_SCRIPT_DIR / "output")
    out.mkdir(parents=True, exist_ok=True)
    if base_style == "two_piece":
        meshes["base_a"] = _print_pose(meshes["base_a"], flip=False)
        meshes["base_b"] = _print_pose(meshes["base_b"], flip=False)
        meshes["base_a"].export(out / "base_a_print.stl")
        meshes["base_b"].export(out / "base_b_print.stl")
        clamp = _clamp_print_pose(meshes["clamp"])
        clamp.export(out / "clamp_print.stl")
        report["exports"] = ["base_a_print.stl", "base_b_print.stl", "clamp_print.stl"]
    else:
        meshes["lower"] = _print_pose(meshes["lower"], flip=False)
        meshes["lower"].export(out / "lower_print.stl")
        report["exports"] = ["lower_print.stl"]
    meshes["upper"] = _print_pose(meshes["upper"], flip=True)
    meshes["upper"].export(out / "upper_print.stl")
    report["exports"] += ["upper_print.stl"]
    export_stl(parts["sleeve"], out / "sleeve.stl", tolerance=0.02, angular_tolerance=0.1)
    export_stl(parts["pusher"], out / "pusher.stl", tolerance=0.02, angular_tolerance=0.1)
    meshes["part"].export(out / "master_preview.stl")
    report["exports"] += ["sleeve.stl", "pusher.stl", "master_preview.stl"]

    # confirm exported float32 STLs reload watertight
    for name in ("base_a_print.stl", "base_b_print.stl", "clamp_print.stl", "lower_print.stl", "upper_print.stl"):
        path = out / name
        if path.exists() and not trimesh.load(path).is_watertight:
            raise SystemExit(f"exported {name} does not reload watertight")
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(f"exported to {out}")


if __name__ == "__main__":
    main()
