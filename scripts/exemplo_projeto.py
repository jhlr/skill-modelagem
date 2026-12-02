"""Worked example and starting point for a laser project: base + standing wall + gusset, closed windows, no glue.

    ~/.venvs/laser/bin/python exemplo_projeto.py <output folder>

Copy it into the project folder and replace the parts. Order matters: outlines -> widen_windows (fit, ONE place) ->
joint audit -> art, 3D collision test and assembly order -> sheets (DXF + PNG previews) -> 3D viewer. Nothing is written if a check fails.
Each check is a function of its inputs, so a test can feed it a broken part (`autoteste.py` does).
"""
import sys
from collections.abc import Mapping
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".claude/skills/modelagem/scripts"))
from shapely.affinity import translate
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from assembly3d import Part, engraving, part, write_html
from assembly_order import Move, order_problems
from collide import Collider
from joint_audit import Place, audit
from laserlib import STOCK, WIN, nest_and_write, text_poly, widen_windows

T = STOCK                                # windows are drawn T and widened to WIN below
BASE_W, BASE_H = 100.0, 60.0
WALL_X0, WALL_Y0, WALL_W, WALL_H = 10.0, 40.0, 80.0, 40.0
WALL_TABS, TAB_W = (15.0, 65.0), 12.0    # centres along the wall
GUS_D, GUS_H = 18.0, 20.0                # gusset triangle
GUS_FOOT = (5.0, 13.0)                   # bottom tab, along the gusset
GUS_SIDE = (5.0, 15.0)                   # side tab height range, into the wall
GUS_X0 = BASE_W / 2 - T / 2
SLIDE = 3.0                              # base slot longer so the gusset slides its side tab into the wall
SIDES = {"G": "P"}                       # part with a side tab -> host
MOVES = (Move((1,)),                                          # base on the table
         Move((2,), ((0, 0, 20),)),                           # wall down into the base
         Move((3,), ((0, -SLIDE, 20), (0, -SLIDE, 0))))       # gusset down into the long slot, then into the wall
WOOD, DARK_WOOD = "#c99a63", "#b5844f"
EXPLODE = {"B": (0, 0, -20), "P": (0, 20, 0), "G": (0, -20, 0)}


def outlines() -> dict[str, Polygon]:
    slots = [box(WALL_X0 + c - TAB_W / 2, WALL_Y0, WALL_X0 + c + TAB_W / 2, WALL_Y0 + T) for c in WALL_TABS]
    slots.append(box(GUS_X0, WALL_Y0 - GUS_FOOT[1] - SLIDE, GUS_X0 + T, WALL_Y0 - GUS_FOOT[0]))
    u = BASE_W / 2 - WALL_X0
    wall = unary_union([box(0, 0, WALL_W, WALL_H), *[box(c - TAB_W / 2, -T, c + TAB_W / 2, 0.5) for c in WALL_TABS]])
    gusset = unary_union([Polygon([(0, 0), (GUS_D, 0), (0, GUS_H)]), box(-T, GUS_SIDE[0], 0.5, GUS_SIDE[1]),
                          box(GUS_FOOT[0], -T, GUS_FOOT[1], 0.5)])
    raw = {"B": box(0, 0, BASE_W, BASE_H).difference(unary_union(slots)),
           "P": wall.difference(box(u - T / 2, GUS_SIDE[0], u + T / 2, GUS_SIDE[1])),
           "G": gusset}
    out: dict[str, Polygon] = {}
    for name, poly in raw.items():
        assert isinstance(poly, Polygon), f"{name}: floating piece"
        out[name] = widen_windows(poly, T, WIN)
    return out


def placements() -> dict[str, Place]:
    return {"P": Place("y", WALL_Y0, WALL_X0), "G": Place("x", GUS_X0, WALL_Y0, -1.0)}


def wall_art() -> BaseGeometry:
    """Engraving on the wall, in the wall's own frame."""
    art = text_poly("EXEMPLO", 6.0, 0.0, 28.0)
    return translate(art, (WALL_W - art.bounds[2] - art.bounds[0]) / 2)


def joint_problems(polys: Mapping[str, Polygon], placed: Mapping[str, Place]) -> list[str]:
    return audit(dict(polys), dict(placed), SIDES, t=T, win=WIN, slide=SLIDE).problems


def art_problems(polys: Mapping[str, Polygon], art: BaseGeometry) -> list[str]:
    return [] if Polygon(polys["P"].exterior).buffer(-1.5).contains(art) else ["art leaves the part"]


def assemble(polys: Mapping[str, Polygon], placed: Mapping[str, Place]) -> list[Part]:
    """The solid parts in 3D; standing parts sit exactly where the joint audit places them."""
    parts = [part(1, "base", polys["B"], (0, 0, -T), (1, 0, 0), (0, 1, 0), (0, 0, 1), T, WOOD, ex=EXPLODE["B"])]
    for num, name, label, color in ((2, "P", "parede", WOOD), (3, "G", "mao francesa", DARK_WOOD)):
        o, u, v, n = placed[name].frame()
        parts.append(part(num, label, polys[name], o, u, v, n, T, color, ex=EXPLODE[name]))
    return parts


def solid_problems(parts: list[Part]) -> list[str]:
    return [f"parts {a} and {b} occupy the same place ({mm3:.0f} mm3)"
            for (a, b), (mm3, _) in Collider().collisions(parts).items()]


def check(polys: Mapping[str, Polygon], placed: Mapping[str, Place], art: BaseGeometry) -> list[str]:
    """Every check, cheapest first; the 3D ones need a placement for each part, so they follow a clean joint audit."""
    problems = joint_problems(polys, placed)
    if problems:
        return problems
    parts = assemble(polys, placed)
    return art_problems(polys, art) + (solid_problems(parts) or order_problems(parts, MOVES))


def main(out: Path, polys: Mapping[str, Polygon] | None = None) -> None:
    polys = outlines() if polys is None else polys
    placed, art = placements(), wall_art()
    problems = check(polys, placed, art)
    assert not problems, "checks failed:\n  " + "\n  ".join(problems)
    parts = assemble(polys, placed)
    engraved = engraving(2, "parede", art, (WALL_X0, WALL_Y0, 0), (1, 0, 0), (0, 0, 1), (0, 1, 0), 0.0, far_face=False,
                         ex=EXPLODE["P"])

    out.mkdir(parents=True, exist_ok=True)
    sheets = nest_and_write([("B", polys["B"], [], None), ("P", polys["P"], [], art), ("G", polys["G"], [], None)],
                            out, first_index=1, caption="EXEMPLO", blank=("B",))
    sheet_of = {name: Path(file).name.split("_")[0] for file, names in sheets.items() for name in names}
    legend = [[1, "base", sheet_of["B"], "mesa", "recebe as abas", "ok"], [2, "parede", sheet_of["P"], "atras", "abas para baixo", "ok"],
              [3, "mao francesa", sheet_of["G"], "meio", "desce na fenda e desliza para a parede", "ok"]]
    write_html(out / "montagem_3d.html", "Exemplo", [*parts, engraved], legend, [190, -90, 120], [BASE_W / 2, BASE_H / 2, 10])
    report = audit(dict(polys), placed, SIDES, t=T, win=WIN, slide=SLIDE)
    print(f"joint audit ok: {report.tabs} tabs, {report.windows} windows; no 3D collision, assembly order ok; sheets: {sheets}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
