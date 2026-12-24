# AGENTS.md

Instructions for coding agents working in this folder.

1. Read [LLM_GUIDE.md](LLM_GUIDE.md) before modifying mold geometry or generating new designs.
2. Start from [press_mold.py](press_mold.py) — it is a standalone, generalized `build123d` + `trimesh`/`manifold3d` generator covering both 3-part dovetail-clamped split-base molds (`base_style="two_piece"`) and 2-part solid molds (`base_style="solid"`).
3. Always use the canonical clay shrinkage formula `wet = fired / (1 - shrinkage_percent / 100)`. Scale only clay-facing geometry; never scale plastic walls, clearances, locating pins, or clamp fits.
4. Before delivering any modified or new STLs:
   - Run `python press_mold.py ...` and confirm all built-in checks pass (watertight reload, seated/closed interference, full vertical clamp insertion sweep, spread/shear clamping, clay-flex release, support-free overhang screen, and bed size).
   - For any new asymmetric or multi-pronged mesh, run `--scan-splits` first to pick the cleanest `split_angle_deg`.
   - Never design a PLA mold for slip casting; build a positive master pattern with 3–6° draft for plaster instead.
5. Keep `ready_to_print/` untouched unless the user asks to replace the validated tooth mold files; write custom outputs to `output/` (or a user-specified `--out` folder).
