# Dovetail-Clamped Clay Press Mold (Tooth Mold Kit)

A reusable 3D-printable hand-press mold design for ceramic clay—built originally for a ~1-inch fired tooth with deep curved roots, and generalized so it can be resized or adapted to other organic shapes (charms, handles, shells, figurines, game pieces, or scans).

## Why This Mold Concept Works

Standard 2-part press molds struggle with deep or undercut shapes (like tooth roots) because pulling soft clay straight up tears or distorts it. This 3-part design fixes that:

1. **Split base along the roots**: The lower mold half splits vertically into **Base A** and **Base B**, so after pressing you pull them apart sideways instead of dragging wet clay out of a deep hole.
2. **Nothing slides on clay**: Diamond registration pins on the seam align Base A and Base B straight together (face-to-face), preventing shearing.
3. **Full-height sliding dovetail clamps**: Two flat bed plates drop straight down over offset dovetail grooves on the outside walls, locking the seam from top to bottom during pressing and lifting straight off afterward.
4. **Flash gutter, vents & measuring sleeve**: Excess clay escapes cleanly into a ring gutter and radial vents; a matching open cylinder sleeve + pusher measures the exact clay charge so every press fills completely without blowing out.

Visual previews of every part:
- [Base A (1 dot on back)](previews/base_a_contact_sheet.png)
- [Base B (2 dots on back)](previews/base_b_contact_sheet.png)
- [Dovetail clamp plate — print 2](previews/clamp_contact_sheet.png)
- [Upper cap (3 dots on back)](previews/upper_contact_sheet.png)
- [Measuring sleeve](previews/sleeve_contact_sheet.png) · [Pusher](previews/pusher_contact_sheet.png)
- [Processed tooth reference](previews/tooth_contact_sheet.png)

---

## What's in This Folder

| Path | Contents |
|---|---|
| `ready_to_print/` | Validated tooth press mold STLs ready to slice and print immediately (no Python needed) |
| `previews/` | Multi-angle contact sheet images for every part |
| `assets/` | Source tooth scan (`real_tooth_original.stl`) |
| `press_mold.py` | Generalized standalone generator script (reproduces the tooth mold by default and works on custom STL/3MF meshes) |
| `requirements.txt` | Minimal Python packages needed if you regenerate or customize STLs |
| `LLM_GUIDE.md` | Technical & pottery-domain guide for an AI assistant to customize or design alternative molds |
| `AGENTS.md` | Short automatic entry point so coding agents pick up `LLM_GUIDE.md` when opened in this folder |

---

## Print & Use the Tooth Mold Right Now

### Files to Print (`ready_to_print/`)

| File | Quantity | How to identify |
|---|---|---|
| `base_a_print.stl` | **1** | **1 dot** recessed on the flat back |
| `base_b_print.stl` | **1** | **2 dots** recessed on the flat back |
| `clamp_print.stl` | **2** | Flat panel with two dovetail tongues |
| `upper_print.stl` | **1** | **3 dots** recessed on the flat back |
| `sleeve.stl` | **1** | Open cylinder (~17.4 mm bore) |
| `pusher.stl` | **1** | Plunger disk with stem |

`ready_to_print/report.json` holds the verified measurements from the build (fired size 25.4 mm at 12% shrinkage → wet 28.86 mm, clay charge ~4157 mm³, 0.0 mm³ clamp interference at every insertion depth).

### Recommended Printer Settings (FDM)

- **Material**: PLA (note: PLA softens around 55–60 °C—keep molds away from kilns, hot water, and hot cars).
- **Orientation**: As exported—flat backs down, clamps flat-panel-down with tongues pointing up.
- **Supports**: **Off.** Every functional overhang (ears, diamond pins, dovetail flanks) is 45° or less. Small shallow pocket ceilings and seam channel slots bridge cleanly without supports.
- **Layer height**: **0.12–0.16 mm** (finer layers transfer less texture to clay and give smoother dovetail sliding).
- **Walls / Infill**: 3–4 perimeters, 15–20% infill.
- **Tip**: Test-fit the two clamps into the side grooves before pressing clay. They are designed with 0.25 mm clearance all around; a quick pass with fine sandpaper removes any stray seam bump.

### Pressing Clay Step by Step

1. **Measure the clay charge**: Press clay into `sleeve.stl` flush with both ends, push it out with `pusher.stl`, and roll it into a smooth ball. (About 8% excess is built in to feed the flash gutter.)
2. **Release agent**: Plastic does not wick moisture like plaster. Dust the cavity lightly with cornstarch (or a very thin wipe of oil) if your clay tends to stick.
3. **Assemble the base**: Press **Base A** and **Base B** straight together face-to-face so the diamond pins seat cleanly in their pockets.
4. **Lock the clamps**: Slide one clamp plate straight down into each outer side wall until it bottoms out on the table. (The 3 mm lip at the top is your pull tab.)
5. **Press**: Drop the clay ball in, align the **Upper** cap (the asymmetric 8 mm / 6 mm pins only let it close one way), and press firmly straight down until the parting faces meet.
6. **Release**:
   - Lift the **Upper** cap straight up using the grip ears.
   - Pull both **clamp plates** straight up off the sides.
   - Spread **Base A** and **Base B** apart sideways—the clay tooth comes free cleanly.
7. **Finish**: Wait until leather-hard, then trim the thin flash line around the crown equator and seam. If your clay curves or flexes slightly, adjust the roots by hand while damp.

---

## Customizing or Generating New Molds

You only need Python if you want to change sizes, shrinkage, or use a different 3D scan.

### Quick Setup

```bash
pip install -r requirements.txt
```

### Common Commands

```bash
# Reproduce the default tooth mold (writes to ./output)
python press_mold.py

# Resize the fired tooth to 32 mm for an 11.5% shrinkage clay
python press_mold.py --set fired_length_mm=32 --set shrinkage_percent=11.5

# Try a simpler 2-part solid mold (no split base or clamps)
python press_mold.py --set base_style=solid --out output_solid

# Keep the original scanned root curve (no straightening)
python press_mold.py --set anchor_straighten_percent=0

# Check the best vertical split angle for a mesh before building
python press_mold.py --scan-splits --scan-step 15

# Build a mold for a brand-new watertight STL/3MF scan
python press_mold.py --mesh path/to/your_scan.stl --set up_axis=z --set fired_length_mm=40 --out output_custom
```

Add `--no-export` to run all fit, insertion-path, clamping, release, and overhang checks without writing STL files.

---

## Working With an AI Assistant

If you open this folder in an AI coding tool (such as Claude Code, Codex, Cursor, or Antigravity), it will automatically read [AGENTS.md](AGENTS.md) and [LLM_GUIDE.md](LLM_GUIDE.md) so it understands the mold mechanics, pottery shrinkage math, failure modes, and validation checks.

Example requests you can ask:

1. *"Make this tooth mold for Lazella cone 6 clay (11.5% shrinkage) at 1.5 inches fired length."*
2. *"I have a scan of a small sculpted shell (`shell.stl`, Z-up). Find the best split angle and generate a 3-part dovetail press mold for a 45 mm fired length."*
3. *"Turn this into a 3-cavity gang mold so I can press three teeth at once."*
4. *"Add a 2 mm vertical core pin hole through the top so I can string these teeth as beads/pendants."*
5. *"This part is simple with no undercuts—give me a 2-part press mold with thicker grip ears and engraved size labels on the back."*

> **Reminder on slip casting**: 3D-printed PLA molds are for *press molding* plastic clay, not slip casting. If you want to slip-cast a piece, ask the AI for a **positive master pattern** with 3–6° draft so you can pour plaster around it.
