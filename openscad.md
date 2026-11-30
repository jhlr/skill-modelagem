# OpenSCAD

## OpenSCAD
**On this Mac** (checked 2026-11-30): 2021.01, `/Applications/OpenSCAD-2021.01.app`, command `/opt/homebrew/bin/openscad`. Intel build on Apple Silicon (runs through Rosetta). `--version` and STL, 2D DXF and PNG export from the command line worked.

**Installing** (ask the user before installing anything):
- The old Homebrew cask `openscad` was **disabled on 2026-09-01** (fails macOS Gatekeeper): don't use it on a new machine.
- Use the snapshot cask (macOS 12+; installs `OpenSCAD.app` and the `openscad` command). Not tested by us.
```bash
brew install --cask openscad@snapshot
```
- Both casks claim the command name `openscad`: remove the old one first if both would coexist (`brew uninstall --cask openscad`).
- If macOS blocks the app, the user decides in System Settings, Privacy & Security; never strip quarantine or weaken Gatekeeper for them.
- Without Homebrew: https://openscad.org/downloads.html. Check with `openscad --version`.

**Command line**
```bash
openscad -o peca.stl peca.scad
```
```bash
openscad -o peca.png --autocenter --viewall --imgsize=800,600 peca.scad
```
`-D 'nome=valor'` overrides a variable (repeat it); a 2D model exports with `-o folha.dxf`. Long renders: `caffeinate -i`.
Use it for projects that already are `.scad`; new flat laser parts stay in Python/shapely (one polygon feeds DXF, checks and viewer).
