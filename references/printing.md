# 3D printing

## MDF or print (`converter.py`)
- `converter.py recomendar part.stl|sheet.dxf [--flexivel] [--atrito]`: process per part with the reason (shape, thickness,
  sheet 280 x 200, bed 220 x 220 x 270, flex, friction, thin walls). Ask the user what flexes or slides; the file can't tell.
- `converter.py para-stl sheet.dxf outdir [--t 2.4] [--folga 0.1]`: extrudes the CUT polygons, one STL per different part;
  windows become `t + 2 x folga`. Engraving is dropped. The clearance is a starting point: test one joint first.
- `converter.py para-mdf part.stl outdir [--t 2.3]`: only a flat plate of constant thickness, 1 to 4 sheets thick (stacked
  layers still need alignment pins). **Any other shape has no automatic conversion**: redesign it as plates (`caixa.py`,
  `joinery`) and say so; never present a guess as a conversion.
- Both directions change the design (strength, thickness, fit): show the recommendation and confirm before delivering.

## 3D printing (STL)
Learned on small robot wheels (2026-11-29/30); nothing from that job had been printed at that date.
1. **Finding models**: MakerWorld, Thingiverse, Printables. MakerWorld downloads need the user's login (Claude in Chrome, their profile); Thingiverse offers "Download as a guest"; direct `curl` gets 403 and Printables shows a bot check: never bypass. Downloads need the user's yes; reject non-essential cookies. A built-in browser download can land late: check `~/Downloads` again before calling it failed.
2. **License first**: author, link and license in a README next to the files; NC or unchecked blocks use in a product, then prefer an own parametric part. Third-party files stay out of git.
3. **Measure before choosing**: extract into a new empty folder, run `stl_bbox.py`. Listed size is not assembled size (a "TT omni" measured 76 mm for a 48 mm chassis). Check the effect on the host geometry (axle height, ground clearance) and rerun its tests.
4. **Materials**: rigid hubs in PLA/PETG; TPU only where grip or flex is the function. Rollers designed for TPU print in PLA but slip on smooth floors; bought rubber (heat shrink, O-rings, tube) is an untested option.
5. **Print one unit first** (one wheel; first one roller, bushing, motor hub) to check pin and shaft fit. Never claim a fit before a real print.
6. **Deliver** per the file rules in `SKILL.md`; list bought hardware (pins, screws); say which facts come from file names only (left/right, mating pairs).
7. **Slicing**: in Creality Slicer check all parts loaded at 100% scale, multiply repeated parts. Print settings are suggestions until tested (start: PLA 0.2 mm, small round parts 0.12-0.16 mm, upright, brim).

## Sending G-code to the printer (Marlin, Ender-3 S1, USB)
```bash
~/.venvs/seguidor/bin/python ~/.claude/skills/modelagem/scripts/imprimir_gcode.py arquivo.gcode --teste
```
Run the pre-flight first; it never opens the port (opening it resets the board):
```bash
~/.venvs/seguidor/bin/python ~/.claude/skills/modelagem/scripts/imprimir_gcode.py arquivo.gcode --conferir
```
It shows the temperatures the file asks for against `--mesa`/`--bico` and the printed size against the 220 x 220 x 270 volume,
and exits 1 on a move outside the volume or a file in inches. The same pre-flight runs before every print and stops it there
(`--forcar` overrides). G2/G3 arcs count only by their end points (it warns).

`--teste` asks the printer to identify itself (M115) without heating or moving. With neither flag the print starts.
Options: `--porta` (default: the only USB serial port), `--baud 115200`, `--mesa 60`, `--bico 220`.
- **The slicer's temperatures are IGNORED**: every heating command in the file is dropped and only `--mesa`/`--bico` apply (the app always uses 60/220). When the pre-flight says DIFERENTE, tell the user and agree on the values for the material.
- **Never start a print without the user's explicit yes in that message**: it heats and moves the machine; the user checks filament and a clear bed. Opening the port resets the board, so never run it (even `--teste`) while something may be printing.
- The Mac streams the whole print: keep it awake (`caffeinate -i`), plugged, cable still. Ctrl-C turns off nozzle, bed, fan and motors.
- **Apps**: "Imprimir GCode.app" (`/Applications`, `~/Applications`) asks for confirmation and runs this script in Terminal; it points to `~/.local/share/imprimir-gcode/imprimir_gcode.py`, a link to `scripts/imprimir_gcode.py` here. To rebuild from source: `osacompile -o "$HOME/Applications/Imprimir GCode.app" assets/gcode_app/imprimir_gcode_app.applescript` (changes the installed app: ask). The Finder quick action is `assets/gcode_app/Imprimir GCode.workflow` (goes in `~/Library/Services/`).
