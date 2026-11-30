"""Closed-window box from its inner sizes: DXF sheets, previews and 3D viewer. No finger joints, no glue.

    ~/.venvs/laser/bin/python -B caixa.py <output folder> --largura 80 --fundo 60 --altura 40 [--sem-tampa] [--texto "..."]

Front, back, bottom and lid stick out LIP mm past the walls, so every window stays closed. Assembly: the two sides into the
front and back, that ring down onto the bottom, the lid on top. From a project: `build(BoxSpec(...))`, then `write(...)`
with art per face (each in that face's own frame). Ask the art theme first (laser.md).
"""
import argparse
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

from shapely.affinity import translate
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from assembly3d import part, write_html
from assembly_order import Move, order_problems
from collide import Collider
from joinery import MIN_EDGE, Joint, Plate, cut_joints, joint_problems, solids
from laserlib import nest_and_write, text_poly
from manual import Step, write_manual

STOCK = 2.3                          # measured MDF; windows come out WIN (2.4) wide
LIP = 5.0                            # how far a host sticks out past the wall that crosses it
TAB = 12.0
TWO_TABS_FROM = 4 * TAB              # edge length from which a second tab fits well
MIN_INNER = TAB + 2 * MIN_EDGE       # shorter than this, a tab leaves no body around it
MIN_HEIGHT = 2 * MIN_EDGE + 8.0      # the side tab needs its window MIN_EDGE from the top and bottom of front and back
BURNT = "#3b2a18"
PULL = 25.0                          # mm a part is shown away from its place (viewer and manual)
COLORS = {"frente": "#c99a63", "tras": "#c99a63", "esquerda": "#b5844f", "direita": "#b5844f", "fundo": "#a9763f",
          "tampa": "#d8ad78"}


class BoxSpec(NamedTuple):
    width: float                     # inner size along x
    depth: float                     # inner size along y
    height: float                    # inner size along z
    lid: bool = True
    t: float = STOCK


class Box(NamedTuple):
    spec: BoxSpec
    plates: dict[str, Plate]
    joints: list[Joint]
    outlines: dict[str, Polygon]


def _centres(length: float) -> list[float]:
    return [length / 4, 3 * length / 4] if length >= TWO_TABS_FROM else [length / 2]


def _side_tab(height: float) -> float:
    """Tab on the vertical corners: TAB, shorter in a low box."""
    return min(TAB, height - 2 * MIN_EDGE)


def build(spec: BoxSpec) -> Box:
    w, d, h, t = spec.width, spec.depth, spec.height, spec.t
    if min(w, d) < MIN_INNER or h < MIN_HEIGHT:
        raise ValueError(f"box too small: width and depth from {MIN_INNER:g} mm, height from {MIN_HEIGHT:g} mm")
    out = t + LIP
    wide = box(-out, 0, w + out, h)
    flat = box(-out, -out, w + out, d + out)
    side = box(0, 0, d, h)
    plates = {"frente": Plate(wide, (0, 0, 0), (1, 0, 0), (0, 0, 1), t),
              "tras": Plate(wide, (w, d, 0), (-1, 0, 0), (0, 0, 1), t),
              "esquerda": Plate(side, (0, d, 0), (0, -1, 0), (0, 0, 1), t),
              "direita": Plate(side, (w, 0, 0), (0, 1, 0), (0, 0, 1), t),
              "fundo": Plate(flat, (0, d, 0), (1, 0, 0), (0, -1, 0), t)}
    if spec.lid:
        plates["tampa"] = Plate(flat, (0, 0, h), (1, 0, 0), (0, 1, 0), t)
    ends = ["fundo", *(["tampa"] if spec.lid else [])]
    joints = [Joint(wall, end, at, TAB) for end in ends
              for walls, length in ((("frente", "tras"), w), (("esquerda", "direita"), d))
              for wall in walls for at in _centres(length)]
    joints += [Joint(side_wall, host, at, _side_tab(h)) for side_wall in ("esquerda", "direita")
               for host in ("frente", "tras") for at in _centres(h)]
    return Box(spec, plates, joints, cut_joints(plates, joints))


def front_text(made: Box, text: str, cap: float = 6.0) -> BaseGeometry:
    """Text centred on the front face, in that face's own frame."""
    art = text_poly(text, cap, 0, 0)
    x0, y0, x1, y1 = art.bounds
    return translate(art, (made.spec.width - x0 - x1) / 2, (made.spec.height - y0 - y1) / 2)


def check(made: Box, art: Mapping[str, BaseGeometry]) -> list[str]:
    problems = joint_problems(made.plates, made.outlines, made.joints)
    for name, drawing in art.items():
        if name == "fundo":
            problems.append("fundo: no art on the face that touches the table")
        elif not Polygon(made.outlines[name].exterior).buffer(-1.5).contains(drawing):
            problems.append(f"{name}: art leaves the part")
    clashes = Collider().collisions(solids(made.plates, made.outlines))
    if clashes:
        return problems + [f"{a} and {b} occupy the same place ({mm3:.0f} mm3)" for (a, b), (mm3, _) in clashes.items()]
    moves = [move for step in steps(made) for move in step.moves]
    return problems + order_problems(solids(made.plates, made.outlines), moves)


def write(made: Box, out: Path, art: Mapping[str, BaseGeometry] | None = None) -> dict[str, list[str]]:
    """Checks, then sheets and viewer. A failed check writes nothing. Returns {sheet file: part names}."""
    art = art or {}
    problems = check(made, art)
    if problems:
        raise ValueError("box checks failed:\n  " + "\n  ".join(problems))
    out.mkdir(parents=True, exist_ok=True)
    sheets = nest_and_write([(name, poly, [], art.get(name)) for name, poly in made.outlines.items()],
                            out, first_index=1, stem="caixa", caption="CAIXA", label=False)
    parts = solids(made.plates, made.outlines, COLORS, explode=PULL)
    for number, (name, plate) in enumerate(made.plates.items(), 1):
        if name in art:
            n = plate.normal
            face = [plate.origin[i] + plate.t * n[i] for i in range(3)]
            parts.append(part(number, name, art[name], face, plate.u, plate.v, n, 0.3, BURNT,
                              ex=[PULL * c for c in n], noedge=True))
    legend = [[num, name, "01", "", "", "ok"] for num, name in enumerate(made.plates, 1)]
    write_html(out / "montagem_3d.html", _title(made), parts, legend, *_camera(made))
    return sheets


def _title(made: Box) -> str:
    return f"Caixa {made.spec.width:g} x {made.spec.depth:g} x {made.spec.height:g}"


def _camera(made: Box) -> tuple[list[float], list[float]]:
    w, d, h = made.spec.width, made.spec.depth, made.spec.height
    reach = 2.2 * max(w, d, h) + 60
    return [reach, -reach, reach * 0.8], [w / 2, d / 2, h / 2]


def steps(made: Box) -> list[Step]:
    """The assembly order of the module docstring: the one description that is checked and printed."""
    number = {name: num for num, name in enumerate(made.plates, 1)}

    def move(name: str, *path: tuple[float, float, float]) -> Move:
        return Move((number[name],), path)

    out = [Step("Encaixe as abas das duas laterais nas janelas da frente e de trás.",
                (move("frente"), move("esquerda", (0, PULL, 0)), move("direita", (0, PULL, 0)),
                 move("tras", (0, 2 * PULL, 0)))),
           Step("Desça o conjunto sobre o fundo, com todas as abas nas janelas.", (move("fundo", (0, 0, -PULL)),))]
    if made.spec.lid:
        out.append(Step("Encaixe a tampa por cima.", (move("tampa", (0, 0, PULL)),)))
    return out


def manual(made: Box, pdf: Path) -> int:
    """PDF assembly manual; returns the number of pages."""
    return write_manual(pdf, _title(made), solids(made.plates, made.outlines, COLORS, explode=PULL), steps(made),
                        *_camera(made))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Caixa de encaixe com janelas fechadas (medidas internas em mm).")
    parser.add_argument("saida", type=Path)
    parser.add_argument("--largura", type=float, required=True)
    parser.add_argument("--fundo", type=float, required=True)
    parser.add_argument("--altura", type=float, required=True)
    parser.add_argument("--espessura", type=float, default=STOCK)
    parser.add_argument("--sem-tampa", action="store_true")
    parser.add_argument("--texto", help="texto gravado na frente")
    parser.add_argument("--manual", action="store_true", help="gera tambem o manual de montagem em PDF")
    a = parser.parse_args(argv)
    made = build(BoxSpec(a.largura, a.fundo, a.altura, not a.sem_tampa, a.espessura))
    sheets = write(made, a.saida, {"frente": front_text(made, a.texto)} if a.texto else None)
    if a.manual:
        print(f"manual: {manual(made, a.saida / 'manual.pdf')} paginas")
    print(f"checks ok: {len(made.joints)} joints, no 3D collision; sheets: {sheets}")


if __name__ == "__main__":
    main()
