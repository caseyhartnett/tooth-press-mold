# Generalized Clay Press Mold — LLM Engineering Guide

This standalone guide gives an LLM everything required to modify `press_mold.py` or design alternative clay press molds (new shapes, multi-cavity gang molds, 4-part splits, core pins, or plaster-pattern masters) without relying on any external repository or rules.

---

## 1. Concept & Architecture

The mold concept solves **press-molding deep or undercut organic clay forms** using a 3-part split-base press with external dovetail clamps:

- **Hybrid CAD pipeline**:
  - **build123d (OCCT)** builds exact parametric solids: rounded blank blocks, flash gutters, radial vents, asymmetric locating pins/sockets, 45° gusseted grip ears, back marker dots, seam ring cutters, dovetail groove cutters, diamond registration pins, dovetail clamp bed plates, and the volumetric clay sleeve + pusher.
  - **trimesh + manifold3d** handles high-resolution organic scan booleans (cavity subtraction, base splitting, and *face-breaking* groove cuts).
- **Coordinate frame (in mold space)**:
  - `z = 0` is the horizontal parting plane (flat sealing face between base and upper cap).
  - `y = 0` is the vertical split plane separating **Base A** (`y < 0`) and **Base B** (`y > 0`) in `two_piece` mode.
  - Outer **`+/-X`** walls carry the vertical dovetail grooves and drop-on flat **clamp bed plates**.
  - Outer **`+/-Y`** walls carry the 45° gusseted **grip ears** (spread load for Base A/B; lift load for Upper).
  - **Asymmetric locating pins** on the base parting face (`(-pin_off_x, +pin_y_offset)` with larger `pin_a_diameter_mm`, and `(+pin_off_x, -pin_y_offset)` with smaller `pin_b_diameter_mm`) ensure the upper cap only closes in one orientation.
  - **Volumetric charge sleeve + pusher**: open cylinder whose height equals bore diameter `d = (4 * V / pi)^(1/3)` where `V = wet_volume * (1 + excess_percent / 100)`.
- **Export orientations**:
  - Base A, Base B (or solid Lower): exported back-down (`z_min = 0`), cavities facing up.
  - Upper: flipped 180° about X (`z_min = 0`), cavity facing up.
  - Clamp plate: rotated -90° about Y so the flat outer bed sits on `z = 0` and both dovetail tongues face up with 45° flanks (print **one** STL **twice**; the `-X` clamp is a 180° Z-rotation of the `+X` clamp).

---

## 2. Ceramics & Pottery Domain Rules

1. **Canonical shrinkage formula** (never approximate with `1 + s`):
   ```text
   fired = wet * (1 - shrinkage_percent / 100)
   wet   = fired / (1 - shrinkage_percent / 100)
   ```
   Example: 12% shrinkage → `wet = fired / 0.88 = fired * 1.1364` (using `1.12` undersizes by ~1.4%).
2. **Scale only clay-facing geometry**:
   - Scale the input mesh (cavity) to wet size.
   - **Never** scale plastic-only features: wall thicknesses, locating pins, clearances, clamp dimensions, sleeve wall thickness, or hardware holes.
3. **Material limits**:
   - Default FDM material is **PLA**, which softens at ~55–60 °C (keep away from kilns, hot water, cars).
   - Default print bed limit is `256 x 256 x 256 mm` (`max_bed_mm`). Split oversized molds with joints/pins.
   - **Never design a plastic slip-casting mold.** Slip casting requires absorbent plaster. For slip-cast pieces, generate a **positive master pattern** with 3–6° draft, closed bottom, and smooth surfaces for pouring plaster.
4. **Clay release physics**:
   - Unlike plaster, plastic does not wick moisture; cornstarch or light oil helps release.
   - Rigid zero-undercut release is often impossible on organic scans (e.g., cervical necks, tapering valleys). Gate organic press molds against **clay-flex limits** instead of zero:
     - `clay_flex_taper_limit_mm = 0.6` (worst reverse taper / pinch)
     - `clay_flex_collision_limit_mm3 = 50.0` (collision at 1 mm withdrawal)
   - When a shape has deep parallel prongs/roots/fins, **splitting vertically along the prongs** removes the vertical pull problem.

---

## 3. Parameter Reference (`press_mold.py`)

All top-level parameters can be edited directly or overridden via `--set NAME=VALUE` (use `none` or `null` to restore auto-computed `None` defaults).

| Parameter | Default | Meaning |
|---|---|---|
| `mesh_path` | `"assets/real_tooth_original.stl"` | Input watertight STL/3MF (relative to script dir or absolute; also `--mesh PATH`) |
| `up_axis` | `"y"` | Input mesh axis pointing toward upper cap (`x`, `-x`, `y`, `-y`, `z`, `-z`); rotated with right-handed det=+1 matrix |
| `split_angle_deg` | `0.0` | Rotation about Z applied after orienting `up_axis -> +Z` and before splitting on `y = 0` |
| `scale_axis` | `"z"` | `"z"` scales vertical mold height, `"max"` scales longest dimension, `"none"` applies wet shrinkage only |
| `parting_z_mode` | `"auto_equator"` | `"auto_equator"` (widest horizontal ring) or `"fraction"` |
| `parting_z_fraction` | `0.5` | Used with `"fraction"` (`0` = bottom, `1` = top) |
| `parting_z_offset_mm` | `0.0` | Manual shift added to parting plane Z |
| `fired_length_mm` | `25.4` | Target fired clay dimension (`z` or `max` mode) |
| `shrinkage_percent` | `12.0` | Clay wet → fired total shrinkage % |
| `base_style` | `"two_piece"` | `"two_piece"` (3-part split base + clamps) or `"solid"` (2-part) |
| `tooth_root_warp` | `"auto"` | `"auto"` (only runs on `real_tooth_original.stl`), `"on"`, or `"off"` |
| `anchor_straighten_percent` | `35.0` | Tooth-only root curve straightening (`0`–`100`%) |
| `land_mm` | `3.0` | Flat sealing face between cavity mouth and flash gutter |
| `gutter_width_mm` | `5.0` | Flash gutter ring width |
| `gutter_depth_mm` | `1.5` | Flash gutter depth per mold half |
| `wall_mm` | `9.0` | Outer wall thickness outside the gutter |
| `floor_mm` | `10.0` | Base thickness below lowest cavity point |
| `cap_back_mm` | `12.0` | Upper cap thickness above highest cavity point |
| `block_corner_radius_mm` | `10.0` | Outer rounded corner radius (must be `> wall_mm`) |
| `mouth_corner_radius_mm` | `2.0` | Inner gutter corner radius |
| `pin_a_diameter_mm` / `pin_b_diameter_mm` | `8.0` / `6.0` | Asymmetric locating pins (`A - B > 1.0 mm`) |
| `pin_height_mm` | `6.0` | Locating pin height |
| `pin_clearance_mm` | `0.25` | Radial clearance in upper sockets (`>= 0.15 mm`) |
| `pin_chamfer_mm` | `0.6` | Lead-in chamfer on locating pins |
| `pin_y_offset_mm` | `8.0` | Pin Y offset off the X axis (keeps pins clear of vents) |
| `ear_reach_mm` / `ear_width_mm` | `6.0` / `18.0` | 45° gusseted grip tabs on `+/-Y` walls |
| `vent_angles_deg` | `(45,60,120,135,225,240,300,315)` | Radial vents from gutter to edge (cleared against actual pin positions) |
| `vent_width_mm` | `3.0` | Radial vent width |
| `seam_land_mm` | `2.0` | Sealing land around cavity cut on split faces |
| `seam_channel_width_mm` / `seam_channel_depth_mm` | `3.0` / `1.2` | Flash collection channel on split faces, draining into horizontal gutter |
| `groove_mouth_half_mm` / `groove_back_half_mm` / `groove_depth_mm` | `2.0` / `4.0` / `2.0` | 45° dovetail groove profile (`back - mouth == depth`) |
| `groove_offset_y_mm` | `None` (auto) | Auto clears locating pins (`17.0 mm` for tooth defaults) |
| `clamp_bed_width_mm` | `None` (auto) | Auto spans both grooves with margin (`46.0 mm` for tooth defaults) |
| `clamp_bed_thickness_mm` | `4.0` | Rigid flat bed backing the two dovetail tongues |
| `clamp_grip_above_parting_mm` | `3.0` | Top removal pull lip extending past `z = 0` |
| `clamp_clearance_mm` | `0.25` | All-around tongue/groove clearance |
| `reg_pin_across_flats_mm` / `reg_pin_length_mm` / `reg_pin_clearance_mm` | `4.0` / `4.0` / `0.25` | Diamond registration pins on A / pockets in B |
| `reg_pin_x_mm` / `reg_pin_center_z_mm` | `None` (auto) | Auto places pins between seam channel and outer wall, beside cavity tips (`20.0`, `-22.0` for tooth) |
| `excess_percent` | `8.0` | Extra clay volume above wet cavity volume for flash |
| `sleeve_wall_mm` / `pusher_clearance_mm` | `4.0` / `0.4` | Measuring sleeve wall and radial pusher disk clearance |
| `back_marker_diameter_mm` / `back_marker_depth_mm` | `10.0` / `0.6` | Recessed dot pockets on backs (A=1, B=2, Upper=3) |
| `clay_flex_taper_limit_mm` / `clay_flex_collision_limit_mm3` | `0.6` / `50.0` | Release check limits |
| `max_bed_mm` | `256.0` | Maximum printable part bounding dimension |

---

## 4. Hard-Won Failure Modes & Engineering Rules

These lessons come directly from physical print failures and controlled experiments during the tooth mold iterations (v001–v006):

1. **Never slide base halves along wet clay.** Early sliding dovetails between A and B sheared the pressed clay at the seam. Always use **face-to-face closing** with diamond registration pins entering pockets perpendicular to the seam, plus **removable external clamps** that never touch clay.
2. **Straight bores and seam-centered grooves CANNOT clamp.**
   - A straight through-bore has **0 mm³** clamping against separation (both walls recede from the pin).
   - A single dovetail groove centered on the seam also has **0 mm³** clamping (both pieces' flanks recede from the centered tongue).
   - **Rule**: Put **one offset dovetail groove per piece per wall**, bridged by a **single rigid flat clamp bed** holding both tongues. Each tongue jams the far flank of its piece's groove across the entire height, stopping both spreading and splay/pivot.
3. **Cut face-breaking grooves in `manifold3d`, NOT OCCT.**
   - OCCT kernel subtractions weld a zero-thickness film across cut mouths whenever the cutter cap sits at or near a block face plane (a blind pocket that prints closed and rejects the tongue).
   - The exact same prism cut in `manifold3d` produces cleanly open mouths. Keep only the bottom 0.5 mm floor cap as the clamp's seating stop.
4. **Seated-pose fit checks CANNOT catch insertion failures.**
   - Always sweep the clamp through its **full vertical insertion path** (15%, 45%, 72%, 95% lifted) and assert `0.0 mm³` collision at every height.
   - Keep `groove_offset_y_mm` strictly clear of the locating pins' `|y|` band (`pin_y_offset + pin_a_diameter/2 + groove_back_half + 1.0`), or the tongue sweeps straight into the locating pin during insertion.
5. **Run `--scan-splits` before choosing `split_angle_deg` on asymmetric/pronged meshes.**
   - On the tooth, splitting *between* the roots (`90°`) looked intuitive but hooked the inter-root fin (~150–400 mm³ collision at 1 mm). Splitting *along* the roots (`0°`) was the only clean direction (~26–28 mm³).
6. **Vertex welding rules for STL stability:**
   - OCCT `export_stl` writes per-face vertices; weld with `mesh.merge_vertices(digits_vertex=4)` before manifold booleans.
   - Manifold booleans can emit vertices less than a float32 STL step apart; weld final meshes with `digits_vertex=5`, drop degenerate faces, and **reload every exported STL** to confirm `is_watertight`. (Avoid `digits_vertex=4` on finals—it can pinch fine scan details.)
7. **Prevent coplanar boolean slivers:**
   - Stand the clamp bed **0.1 mm** off the outer block wall (`wall = block_half_x + 0.1`), otherwise coplanar contact registers as a false interference sliver.
8. **Support-free FDM rules:**
   - Keep grip ear gussets, dovetail flanks, and diamond pins/pockets at **45°** (screen overhangs at 44° to allow a 1° tessellation grace band).
   - Report intentional shallow bridges (back marker dots, seam channel top, groove ceiling edge) separately from genuine overhangs; fail if genuine overhangs exceed `5 mm²`.

---

## 5. Blueprints for Common Alternatives

When the studio owner asks for variations, build directly from these patterns:

1. **Any new watertight scan (charms, shells, handles, figurines)**
   - First inspect orientation and set `up_axis` (`"x"`, `"-x"`, `"y"`, `"-y"`, `"z"`, `"-z"`).
   - Run `python press_mold.py --mesh <file> --set up_axis=<axis> --scan-splits --scan-step 15` to pick the cleanest `split_angle_deg`.
   - Use `parting_z_mode="fraction"` + `parting_z_fraction` if `"auto_equator"` picks a thin flange or decorative bump instead of the body silhouette.
   - Note: `tooth_root_warp` automatically disables itself for any file not named `real_tooth_original.stl`.
2. **Simple 2-part press mold (low-undercut shapes)**
   - Set `base_style="solid"`. No split seam, no clamps, 1 dot on lower / 2 dots on upper.
3. **4-part split mold (deep undercuts on *both* top and bottom)**
   - Apply the same `build_base_pieces()` split + seam channel + offset dovetail groove pattern to `upper_blank` as well.
   - Keep the upper split's locating-pin band clear of the upper grooves, or use taller full-height clamp plates spanning both lower and upper grooves with a shared alignment bed.
4. **Multi-cavity ("gang") press mold**
   - For `two_piece`: place N copies of `part_lower` / `part_upper` spaced along the **X axis** on the shared `y = 0` split plane (so a single split opens all cavities simultaneously). Add `>= 2 * land_mm + gutter_width_mm` pitch between cavities so flash can escape between parts.
   - Multiply `wet_volume_mm3` by N (or keep the sleeve single-cavity and press N individual balls so clay distributes evenly).
5. **Single-part open sprig mold (flat-backed reliefs)**
   - Omit the upper cap, locating pins, and split base. Keep a flat surround, >= 5° draft on relief walls (no undercuts), and 0.8 mm+ minimum stroke width after draft.
6. **Large / heavy-duty molds (`> 100 mm`)**
   - Increase `clamp_bed_thickness_mm` to 6–8 mm, `wall_mm` to 12–15 mm, and `groove_depth_mm` to 3–4 mm (keep `back - mouth == depth` for 45° flanks).
   - Optionally add outer rubber-band notches or M4/M5 bolt flanges across the seam if hand pressure causes base splay.
7. **Removable core pin (beads, pendant holes, hollow cores)**
   - Bore a vertical or horizontal through-hole centered on the parting plane (`z = 0`) or split plane (`y = 0`) sized to a brass/steel rod or printed dowel (+0.2–0.3 mm radial clearance). Remember to enlarge the **hole diameter** by the clay shrinkage factor (`wet = fired / (1 - s)`).
8. **Positive master pattern for plaster slip-casting**
   - Take the scaled wet mesh, verify 3–6° draft on vertical walls, cap the base flat on a pouring board with a pouring flange + registration keys (natches), and instruct the potter to sand/seal layer lines before pouring plaster.

---

## 6. Validation Checklist Before Delivering New STLs

Run `python press_mold.py ...` and confirm every gate passes:

- [ ] Input mesh is watertight; exported STLs reload `is_watertight == True`.
- [ ] Every printable part fits within `max_bed_mm` (256 mm) and sits on `z = 0` in print orientation.
- [ ] `base_seated_interference_mm3 == 0.0` and `closed_interference_mm3 == 0.0`.
- [ ] `base_apart_no_clamps_mm3 == 0.0` (clean separation when clamps are removed).
- [ ] Clamp seated fit `== 0.0` **and** full vertical insertion sweep `== 0.0` at all 4 depths on both clamps.
- [ ] Clamping engagement (`clamp_spread_a_mm3`, `clamp_spread_b_mm3`) and shear stop (`base_shear_0.75mm_mm3`) are strictly positive (`> 0.05 mm³`).
- [ ] Release checks pass (`<= clay_flex_taper_limit_mm`, `<= clay_flex_collision_limit_mm3` at 1 mm).
- [ ] Genuine support-needing overhangs `<= 5.0 mm²` on every mold piece.
- [ ] Verify multi-angle previews (or slicer layer preview) for any new geometry feature before printing.
- [ ] Update/report clay charge (`clay_charge_mm3`, `sleeve_bore_mm`), shrinkage %, and exact print quantities (`clamp_print.stl` x2).
