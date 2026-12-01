# OpenSCAD

## OpenSCAD
**On this Mac** (checked 2026-12-01): snapshot 2026.10.11, `/Applications/OpenSCAD.app`, command `/opt/homebrew/bin/openscad`.
Boolean operations on imported STL (about 30,000 triangles): seconds with `--backend=Manifold`; the 2021.01 release took
minutes per part with CGAL. A failed `import()` only prints `WARNING` and exits 0: treat any warning as failure and check the
output's size and volume against the source mesh.

**Installing** (ask the user before installing anything):
- The old Homebrew cask `openscad` was **disabled on 2026-09-01** (fails macOS Gatekeeper): don't use it.
- Use the snapshot cask (macOS 12+; installs `OpenSCAD.app` and the `openscad` command).
```bash
brew install --cask openscad@snapshot
```
- Homebrew refuses to install it while the old cask is present: ask before `brew uninstall --cask openscad`.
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
