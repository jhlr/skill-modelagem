# skill-modelagem

A [Claude Code](https://claude.com/claude-code) skill for physical modelling: laser-cut MDF/acrylic (DXF) and 3D printing (STL, G-code).
One polygon feeds the DXF, the joint audit, the 3D collision test and an interactive 3D viewer.

Written for one workshop on macOS: sheet size, material thickness, laser behaviour, printer (Ender-3 S1) and paths are
that workshop's. Check them against yours before cutting or printing. Some comments and all part names are in Portuguese.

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
