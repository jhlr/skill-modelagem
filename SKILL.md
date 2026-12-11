---
name: modelagem
description: Workflow for physical modelling and fabrication, laser-cut MDF/acrylic (DXF) and 3D printing (STL, G-code). Use when the user asks for "modelagem", "dxf", "folha", "corte laser", "cortadora", "encaixe", "janela fechada", a box/enclosure/robot part, keychain/plaque/chip sheets, "robô", "montagem de robô", part dimensions or datasheets, "impressão 3D", "imprimir", "STL", "gcode", "Ender", "PLA", "TPU", printable wheels, "OpenSCAD", a collision test, or a 3D assembly viewer.
---

# Modelagem: laser (DXF) and 3D printing (STL, G-code)

This folder is self-contained: every shared tool lives here and one file owns each job. Run the tools, don't rewrite them.
Layout: `scripts/` (every Python tool, named below by file name), `references/` (rules per area, fit log), `assets/`
(viewer template, demo viewer, Mac print app), `stubs/` (type stubs).
Start a new laser project by copying `scripts/exemplo_projeto.py`.
After changing anything in this folder, run the self-test and the type check (below).

## Read before acting
These files are not loaded with this one. Each holds binding rules: **read the whole file before the first action in its
area**, and only the areas the job touches.

| The job involves | Read |
|---|---|
| a new object (nothing designed yet) | `references/intake.md`, before any geometry |
| MDF or acrylic, DXF, art, engraving, delivery of sheets | `references/laser.md` |
| any joint between parts | `references/joints.md` |
| turning a printed part into MDF or the reverse, or choosing between them | `references/laser.md`, `references/printing.md` (section "MDF or print") |
| STL, finding models, slicing, sending G-code to the printer | `references/printing.md` |
| a robot, bought parts, their sizes | `references/robots.md` |
| a 3D assembly view | `references/viewer.md` |
| `.scad` files or installing OpenSCAD | `references/openscad.md` |

A new rule goes in the file of its area; this one only gets what applies to every job.

## Tools (`scripts/` unless a path says otherwise)
| File | Job |
|---|---|
| `laserlib.py` | DXF drawing, text and art, raster engraving, fit (`widen_windows`, `make_coupon`), nesting (`nest_and_write`), previews (`render_dxf`) |
| `nest_chain.py` | `nest_chain(cut, art, sheet_w, sheet_h)`: ONE repeated piece nested by its real shape (zig-zag chain of 0/180 or 90/270 copies + first-fit fill) for interlocking shapes the box packer wastes; ~90 s, `fast=True` ~10 s. Used by the book holder (14 per sheet) |
| `dxf_preflight.py <dxf\|folder> [--margem 5]` | final check of the DXF as the laser sees it (see Checks); `nest_and_write` runs it before writing |
| `converter.py recomendar\|para-stl\|para-mdf` | which process each part should use and why; DXF -> STL parts; flat-plate STL -> DXF |
| `joint_audit.py` | `audit(...)`: every tab against its window, empty windows, interference (flat base + standing parts) |
| `joinery.py` | a joint declared once cuts the window and adds the tab (`cut_joints`, `joint_problems`, `solids`); for new designs |
| `caixa.py <outdir> --largura --fundo --altura [--sem-tampa] [--texto] [--manual]` | closed-window box from inner sizes: checks, DXF, previews, viewer |
| `references/intake.md`, `references/laser.md`, `references/printing.md`, `references/robots.md`, `references/viewer.md`, `references/openscad.md` | rules per area (table above) |
| `references/joints.md` | catalog of joint types (laser and printed), dimensions, what was really tested, what is banned |
| `fit_log.py add\|show\|check` + `references/fit_log.csv` | real cut and print results, one row each; starts empty |
| `collide.py` | `Collider`: 3D collision test between assembly parts (voxels) |
| `assembly_order.py` | `Move` + `order_problems`: each part can travel to its place past the ones already mounted |
| `assembly3d.py` + `assets/assembly3d_template.html` | interactive 3D viewer, with materials and STL meshes |
| `render3d.py viewer.html out.png [--explode N] [--zoom F] [--top] [--materials]` | PNG of a viewer, to look at it and send it |
| `stl_bbox.py` (`python3 -I stl_bbox.py <folder\|file>`) | sizes of STL parts, identical ones counted |
| `imprimir_gcode.py` + `assets/gcode_app/` | send a G-code to the printer over USB; Mac app and Finder quick action |
| `exemplo_projeto.py <outdir>` | runnable example of the whole laser pipeline (DXF, previews, viewer, checks) |
| `robot_parts.py` | catalog of bought robot parts with sources (`PARTS`, `volume`, `holes`, `to_measure`) |
| `manual.py` | PDF assembly manual: parts list and one rendered page per step (`write_manual`) |
| `bom.py` | shopping list, mass, centre of mass, current and battery time of an assembly; gaps listed as MEDIR |
| `exemplo_robo.py <outdir>` | runnable example of a robot assembly from the catalog |
| `autoteste.py` | self-test: both examples run clean and every check complains about a broken input; exit 1 if one stays quiet |
| `assets/exemplo_montagem_3d.html` | demo viewer (output of `exemplo_projeto.py`; output only, never edit) |

## Setup (this Mac)
- Python for everything laser/3D: `~/.venvs/laser`. Recreate with `python3 -m venv ~/.venvs/laser` then
  `~/.venvs/laser/bin/pip install -r ~/.claude/skills/modelagem/requirements.txt`. Run scripts with `-B` (no caches here).
- Scripts import from a project with `sys.path.insert(0, str(Path.home() / ".claude/skills/modelagem/scripts"))`.
- `render3d.py` and the viewer need Google Chrome / a browser plus network (three.js from a CDN).
- G-code sending needs `pyserial`: the app uses `~/.venvs/seguidor`.
- Self-test (from this folder; no printer, writes only to a temporary folder): `~/.venvs/laser/bin/python -B scripts/autoteste.py`.
  A new check gets a case there, with the broken input that makes it complain.
- Type check (strict, `mypy.ini`; `uv` fetches mypy and the stubs, nothing is added to the venv):
  `uv run --no-project --python ~/.venvs/laser/bin/python --with-requirements requirements.txt --with-requirements requirements-dev.txt mypy`
- Slicer: Creality Slicer (`open -a "Creality Slicer" *.stl`). OpenSCAD: `references/openscad.md`.

## Checks
- **Collision**: `Collider(spinning={...}, allowed=[{...}]).collisions(parts)` on the solid parts (no `noedge` art). Give rotating parts the `spinning` label so they fill the swept disc, and `allowed` for pairs that must interpenetrate (a wedge in its pin). Not covered: cables, clearances, assembly order (next item), strength, overlaps below a voxel.
- **Assembly order**: declare one `Move(part numbers, path)` per motion, in order; the path is offsets from the final place,
  farthest first, with a point per turn (drop, then slide). `order_problems(parts, moves, allowed=...)` sweeps each one.
  Never bend a path just to make it pass: it must be the motion the user will make, and the manual prints it. Not covered:
  rotating or tilting a part in, flexing, hands and tools, a part falling before the next one holds it.
- **Joint audit**: model and parameters in `joint_audit.py` (`Place`, side tabs, slide slack).
- **DXF pre-flight** (`dxf_preflight.py`): open or unfilled geometry on ENGRAVE, other layers, the same path cut twice, anything
  past the 280 x 200 sheet minus 5 mm, a tab window under 4 mm from its part's edge (0.1 allowed for `widen_windows`).
  `nest_and_write` writes nothing if a sheet fails. Run it by hand on any other final DXF (OpenSCAD export, edited file)
  before cutting; `--margem 0` for a single piece at the origin. Not covered: raster PNG, spacing between holes.

## Reusable files, no messy copies (applies to DXF, STL, G-code)
1. **One file per unique part**, never N identical copies; quantity in the name (`rolete - imprimir 7.stl`, `lateral - cortar 2.dxf`).
2. **Names say what the part is**, in plain Portuguese, no exporter codes (`obj_21_TTA` → `disco do motor - imprimir 1`). Tell variants apart in words (`tipo A`).
3. **Organize at the source the first time**: the project folder owns the files, one subfolder per job (`1 roda/`, `carro completo (4 rodas)/`), only what that job needs. A Desktop delivery is a copy of that folder with the same names.
4. **Reuse or regenerate in place**; no `_v2`, `copy`, `novo` siblings or half-built folders. Superseded files go to the Trash; keep third-party originals (zips) untouched, source and license in a README.
5. **Check the final tree** (`find`) before reporting.

## Readable design scripts (every CAD/DXF/STL/OpenSCAD script you write)
A person must be able to read the script top to bottom and see the design.
1. **Named dimensions at the top**, one line each with unit and meaning (`motor_width_mm = 22.5  # TT motor body`); no bare numbers or `x - 7.3 + 2` buried in expressions.
2. **One function per physical part** (`side_wall()`, `motor_plate()`), named for what it is, ordered like the assembly; a short docstring says what it is and how many to make.
3. **Save every value once and reuse it everywhere**: a size, offset, position or computed point used more than once is a variable (`inner_width = width - 2 * wall`, `window_y = base_y + tab_height`), never retyped or recomputed. Build each from the ones it depends on, so changing one number moves everything. Intermediate results get a name too (`motor_center`, `wall_outline`), so later lines read as words, not arithmetic.
4. **Shapes and holes are reused too**: every shape, hole, slot or pattern that appears more than once is defined once and called by name, with its size as parameters (OpenSCAD: a `module`, e.g. `module screw_hole(d, depth)`, called wherever it is needed; a value that is only a number or a point is a variable; in Python the same is a function). Never copy-paste a shape or its numbers.
5. **Short flat functions, plain names**: no clever one-liners, no nested comprehensions, no single-letter names except `x`/`y`/`z`; explain a non-obvious shape in a comment saying why, not what.
6. **Thin `main`**: build parts, place them, audit, write files; no geometry inside it.
7. Reread it as a stranger before reporting; if you had to guess what a line does, rename or split it.
