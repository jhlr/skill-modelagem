"""Assembly manual (PDF, A4): a cover with the parts list, then one page per step rendered from the 3D parts.

    write_manual(out / "manual.pdf", "Caixa", parts, [Step("Encaixe ...", (1, 2)), ...], cam_pos, cam_target)

Each step shows what is already mounted plus its new parts, in orange and pulled out along their `ex` offset. Every part
number belongs to exactly one step. The order is yours to prove: nothing here checks that a step can really be done.
Needs Google Chrome and network access (`render3d`).
"""
import tempfile
import textwrap
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple, cast

from PIL import Image, ImageDraw, ImageFont

from assembly3d import write_html
from collide import Part
from laserlib import FONT
from render3d import shoot

PAGE = (1240, 1754)                  # A4 at 150 dpi
MARGIN = 90
NEW = "#e8622c"
PULL = 100.0                         # explode slider for the new parts
Render = Callable[[Path, Path, float], None]


class Step(NamedTuple):
    text: str
    adds: tuple[int, ...]            # part numbers mounted in this step


def _render(html: Path, png: Path, explode: float) -> None:
    shoot(html, png, explode=explode, light=True)


def problems(parts: Sequence[Part], steps: Sequence[Step]) -> list[str]:
    numbers = {cast(int, p["num"]) for p in parts}
    used = [n for step in steps for n in step.adds]
    out = [f"part {n} is in no step" for n in sorted(numbers - set(used))]
    out += [f"part {n} is in two steps" for n in sorted({n for n in used if used.count(n) > 1})]
    return out + [f"step uses part {n}, which does not exist" for n in sorted(set(used) - numbers)]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.truetype(FONT, size, index=0) if Path(FONT).exists() else ImageFont.load_default(size)


def _page(title: str, lines: Sequence[str], picture: Path | None = None) -> Image.Image:
    page = Image.new("RGB", PAGE, "white")
    draw = ImageDraw.Draw(page)
    draw.text((MARGIN, MARGIN), title, font=_font(52), fill="black")
    y = MARGIN + 110
    for line in lines:
        for row in textwrap.wrap(line, 62) or [""]:
            draw.text((MARGIN, y), row, font=_font(30), fill="black")
            y += 46
    if picture is not None:
        shot = Image.open(picture).convert("RGB")
        shot.thumbnail((PAGE[0] - 2 * MARGIN, PAGE[1] - y - 2 * MARGIN))
        page.paste(shot, ((PAGE[0] - shot.width) // 2, y + MARGIN // 2))
    return page


def write_manual(pdf: Path, title: str, parts: Sequence[Part], steps: Sequence[Step], cam_pos: Sequence[float],
                 cam_target: Sequence[float], render: Render = _render) -> int:
    """Returns the number of pages. Raises ValueError, writing nothing, if the steps do not match the parts."""
    found = problems(parts, steps)
    if found:
        raise ValueError("manual steps are wrong:\n  " + "\n  ".join(found))
    names: dict[int, str] = {}
    for p in parts:
        names.setdefault(cast(int, p["num"]), str(p["label"]))
    pages = [_page(title, ["Peças:", *[f"{num}  {name}" for num, name in sorted(names.items())]])]
    with tempfile.TemporaryDirectory(prefix="manual-") as folder:
        mounted: set[int] = set()
        for number, step in enumerate(steps, 1):
            shown = [p | ({"color": NEW} if p["num"] in step.adds and not p.get("noedge") else {})
                     | ({} if p["num"] in step.adds else {"ex": [0, 0, 0]})
                     for p in parts if p["num"] in mounted or p["num"] in step.adds]
            html, png = Path(folder) / f"{number}.html", Path(folder) / f"{number}.png"
            write_html(html, title, shown, [], cam_pos, cam_target)
            render(html, png, PULL)
            added = ", ".join(f"{n} {names[n]}" for n in step.adds)
            pages.append(_page(f"Passo {number} de {len(steps)}", [step.text, f"Peças novas: {added}"], png))
            mounted |= set(step.adds)
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=150)
    return len(pages)
