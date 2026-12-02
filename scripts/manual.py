"""Assembly manual (PDF, A4): a cover with the parts list, then one page per step rendered from the 3D parts.

    steps = [Step("Apoie a base.", (Move((1,)),)), Step("Encaixe ...", (Move((2,), ((0, 0, 20),)),))]
    write_manual(out / "manual.pdf", "Caixa", parts, steps, cam_pos, cam_target)

Each step shows what is already mounted plus its new parts, in orange, at the start of their path. The moves are the one
description of the assembly: `assembly_order` proves them and a manual with an impossible move is not written.
Needs Google Chrome and network access (`render3d`).
"""
import tempfile
import textwrap
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

from assembly3d import Part, write_html
from assembly_order import Move, order_problems
from laserlib import FONT
from render3d import shoot

PAGE = (1240, 1754)                  # A4 at 150 dpi
MARGIN = 90
NEW = "#e8622c"
PULL = 100.0                         # explode slider for the new parts
Render = Callable[[Path, Path, float], None]


class Step(NamedTuple):
    text: str
    moves: tuple[Move, ...]          # what is mounted in this step, in order

    @property
    def adds(self) -> tuple[int, ...]:
        return tuple(n for move in self.moves for n in move.parts)


def _render(html: Path, png: Path, explode: float) -> None:
    shoot(html, png, explode=explode, light=True)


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
                 cam_target: Sequence[float], render: Render = _render, allowed: Iterable[set[str]] = ()) -> int:
    """Returns the number of pages. Raises ValueError, writing nothing, if a part is left out or a move cannot be made."""
    found = order_problems(parts, [move for step in steps for move in step.moves], allowed)
    if found:
        raise ValueError("manual steps are wrong:\n  " + "\n  ".join(found))
    names: dict[int, str] = {}
    for p in parts:
        names.setdefault(p["num"], p["label"])
    pages = [_page(title, ["Peças:", *[f"{num}  {name}" for num, name in sorted(names.items())]])]
    with tempfile.TemporaryDirectory(prefix="manual-") as folder:
        mounted: set[int] = set()
        for number, step in enumerate(steps, 1):
            start: dict[int, list[float]] = {n: list(move.path[0]) if move.path else [0.0, 0.0, 0.0] for move in step.moves for n in move.parts}
            shown: list[Part] = []
            for p in parts:
                if p["num"] not in mounted and p["num"] not in step.adds:
                    continue
                color = NEW if p["num"] in step.adds and not p.get("noedge") else p["color"]
                shown.append({**p, "color": color, "ex": start.get(p["num"], [0.0, 0.0, 0.0])})
            html, png = Path(folder) / f"{number}.html", Path(folder) / f"{number}.png"
            write_html(html, title, shown, [], cam_pos, cam_target)
            render(html, png, PULL)
            added = ", ".join(f"{n} {names[n]}" for n in step.adds)
            pages.append(_page(f"Passo {number} de {len(steps)}", [step.text, f"Peças novas: {added}"], png))
            mounted |= set(step.adds)
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=150)
    return len(pages)
