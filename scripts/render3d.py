"""Screenshot of an assembly3d viewer, without the side panel or number badges.

    python3 render3d.py viewer.html out.png [--explode 0..100] [--zoom 1.0] [--top] [--materials]

Needs Google Chrome and network access (three.js comes from a CDN). zoom > 1 moves the camera away.
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
TIMEOUT_S = 60


def page(html: str, explode: float, zoom: float, top: bool, materials: bool, light: bool = False) -> str:
    camera = (
        "q.cam.position.set(t.x,t.y-1,t.z+q.cam.position.distanceTo(t));q.roofOn.checked=false;" if top else ""
    )
    script = (
        "<style>#side,#bar{display:none}#bar label{display:none!important}</style><script>const q=window.__scene,t=q.ctl.target;"
        f"q.cam.position.sub(t).multiplyScalar({zoom}).add(t);{camera}q.ctl.update();"
        f"document.getElementById('lab').checked=false;q.matOn.checked={str(materials).lower()};q.ex.value={explode};"
        "if(q.matOn.checked)document.getElementById('bar').style.display='flex';q.refresh();</script></body>"
    )
    if light:                                                          # white background, for paper
        script = "<style>:root{--bg:#fff!important}</style>" + script
    assert "</body>" in html and "__scene" in html, "not an assembly3d viewer"
    return html.replace("</body>", script)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("html", type=Path)
    parser.add_argument("png", type=Path)
    parser.add_argument("--explode", type=float, default=0.0)
    parser.add_argument("--zoom", type=float, default=1.0)
    parser.add_argument("--top", action="store_true", help="look straight down")
    parser.add_argument("--materials", action="store_true", help="colour by material, with its key")
    args = parser.parse_args()
    shoot(args.html, args.png, args.explode, args.zoom, args.top, args.materials)
    print(args.png.resolve())


def shoot(html: Path, png: Path, explode: float = 0.0, zoom: float = 1.0, top: bool = False, materials: bool = False,
          light: bool = False) -> None:
    """PNG of a viewer."""
    png = png.resolve()
    with tempfile.TemporaryDirectory(prefix="render3d-") as folder:
        work = Path(folder)
        copy = work / "viewer.html"
        copy.write_text(page(html.read_text(), explode, zoom, top, materials, light))
        subprocess.run(
            [CHROME, "--headless=new", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--hide-scrollbars",
             f"--user-data-dir={work / 'chrome'}", "--window-size=1100,800", "--virtual-time-budget=8000",
             f"--screenshot={png}", copy.as_uri()],
            check=True, capture_output=True, timeout=TIMEOUT_S,
        )


if __name__ == "__main__":
    main()
