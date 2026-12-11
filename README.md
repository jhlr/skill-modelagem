# skill-modelagem

A [Claude Code](https://claude.com/claude-code) skill for physical modelling: laser-cut MDF/acrylic (DXF) and 3D printing (STL, G-code).
One polygon feeds the DXF, the joint audit, the 3D collision test and an interactive 3D viewer.

Written for one workshop on macOS: sheet size, material thickness, laser behaviour, printer (Ender-3 S1) and paths are
that workshop's. Check them against yours before cutting or printing. Some comments and all part names are in Portuguese.

## What it does

| Area | Capability | Script in `scripts/` |
|---|---|---|
| Laser | DXF sheets with outlined text, art, raster engraving, fit compensation, nesting (leftover stock too) and previews | `laserlib.py` |
| Laser | Nesting of one repeated piece by its real shape, for interlocking pieces the box packer wastes | `nest_chain.py` |
| Laser | Pre-flight of the final DXF: open geometry, double cuts, sheet limits, windows too close to an edge | `dxf_preflight.py` |
| Laser | Closed-window box from its inner sizes, no finger joints and no glue | `caixa.py` |
| Joints | A joint declared once cuts the window and adds the tab; audit of every tab against its window | `joinery.py`, `joint_audit.py` |
| Assembly | 3D collision test between parts | `collide.py` |
| Assembly | Assembly order: sweeps each part along its path and reports what blocks it | `assembly_order.py` |
| Assembly | Interactive 3D viewer, PNG renders and a step-by-step PDF manual | `assembly3d.py`, `render3d.py`, `manual.py` |
| 3D printing | STL sizes; conversion between flat printed parts and laser sheets, with a process recommendation | `stl_bbox.py`, `converter.py` |
| 3D printing | G-code pre-flight (temperatures, print volume) and USB printing | `imprimir_gcode.py` |
| Robots | Catalog of bought parts with sources; shopping list, mass, centre of mass, current and battery time | `robot_parts.py`, `bom.py` |
| Records | Log of how joints came out on real cuts and prints (starts empty) | `fit_log.py` |

The checks are digital: a design that passes them has not been proven on a real cut or print. `scripts/autoteste.py` feeds
each check a broken input and fails if it stays quiet.

## How to use it
Ask in plain language, with the sizes you have. For example:

> Make a box for an Arduino Uno and a 9 V battery in 3 mm MDF, closed lid, space-themed drawings.

> I need a phone stand that holds the phone upright; print it on the Ender.

> Nest 20 of these keychains on one sheet with our names engraved.

The skill asks what is missing (theme, material, measurements of the real parts) and then delivers, per project:
DXF sheets ready for the laser with PNG previews, or STL/G-code for the printer; the joint audit and the 3D collision
test, which must pass before anything is written; and an interactive 3D viewer of the assembled piece.

## Used with
- Claude Sonnet modelled 28 workshop projects with it in one semester: boxes, toys, robots, lamps, 3D-printed parts.
- Gemini also follows it: give it the repository link, with no install.

## Install
```bash
git clone https://github.com/jhlr/skill-modelagem ~/.claude/skills/modelagem
```
```bash
python3 -m venv ~/.venvs/laser && ~/.venvs/laser/bin/pip install -r ~/.claude/skills/modelagem/requirements.txt
```
```bash
~/.venvs/laser/bin/python -B ~/.claude/skills/modelagem/scripts/exemplo_projeto.py /tmp/exemplo
```

Robot assemblies: `scripts/robot_parts.py` is a catalog of bought parts with sources (check them on the real part);
`scripts/exemplo_robo.py` builds a layout from it.

`SKILL.md` is the entry point (tools, setup, shared rules) and says which file to read for each area (`references/`: `laser.md`,
`printing.md`, `robots.md`...); `references/joints.md` is the joint catalog. `scripts/imprimir_gcode.py` drives a real printer and ignores
the temperatures in the G-code file (its pre-flight shows the difference): read `references/printing.md` first.

Layout: `scripts/` (tools and self-test), `references/` (rules per area and the fit log), `assets/` (viewer
template, demo viewer, Mac print app), `stubs/` (type stubs).

## License
[CC BY-NC 4.0](LICENSE): use and adapt with credit, not commercially.
