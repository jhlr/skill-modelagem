"""Self-test of the skill: the examples run clean, and every check complains about a broken input.

    ~/.venvs/laser/bin/python -B autoteste.py

A case passes only if its check reports the expected message; a check that stays quiet, or complains about something
else, fails the run (exit 1). Everything is written to a temporary folder. The printer is never touched.
"""
import contextlib
import datetime
import io
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ezdxf.document import Drawing
from ezdxf.filemanagement import readfile
from ezdxf.layouts.layout import Modelspace
from ezdxf.path import make_path
from PIL import Image
from shapely.affinity import rotate, translate
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

import assembly3d
import assembly_order
import bom
import caixa
import converter
import dxf_preflight
import exemplo_projeto as proj
import imprimir_gcode as gcode
import joinery
import manual
import exemplo_robo as robot
import fit_log
import render3d
import stl_bbox
from assembly3d import Part, mesh, part
from assembly_order import Move
from collide import Collider, corners
from joinery import Joint, joint_problems
from joint_audit import Place
from laserlib import SHEET, NestPart, emit_engrave, make_coupon, nest_and_write, new_doc, rect
from robot_parts import Bought, holes


class Case(NamedTuple):
    name: str
    problems: Callable[[], list[str]]    # what the check reports for the broken input
    expect: str                          # part of the message that proves it caught this fault


def raised(action: Callable[[], object], kind: type[Exception] = AssertionError) -> list[str]:
    """The message of the expected refusal, as a problem list; empty if the action went through."""
    try:
        action()
    except kind as error:
        return [str(error)]
    return []


def cut(poly: Polygon, hole: BaseGeometry) -> Polygon:
    out = poly.difference(hole)
    assert isinstance(out, Polygon), "the broken input must stay one part"
    return out


def add(poly: Polygon, piece: BaseGeometry) -> Polygon:
    out = poly.union(piece)
    assert isinstance(out, Polygon), "the broken input must stay one part"
    return out


def joint_cases(workdir: Path) -> Iterator[Case]:
    t = proj.T
    good, put = proj.outlines(), proj.placements()
    wall, base, gusset = good["P"], good["B"], good["G"]

    def joints(name: str, expect: str, polys: dict[str, Polygon] | None = None,
               placed: dict[str, Place] | None = None) -> Case:
        return Case(name, lambda: proj.joint_problems(good | (polys or {}), put if placed is None else placed), expect)

    yield joints("part without a placement", "without a placement", placed={"P": put["P"]})
    yield joints("wall without bottom tabs", "no bottom tab", {"P": cut(wall, box(-1, -t - 1, 99, 0))})
    yield joints("wall moved 1 mm", "no window under it", placed=put | {"P": put["P"]._replace(start=put["P"].start + 1)})
    yield joints("base window 1 mm longer", "slack along the tab", {"B": cut(base, box(31, 39.95, 32, 42.35))})
    yield joints("base window 0.1 mm wider", "slack across the thickness", {"B": cut(base, box(19, 42.3, 31, 42.45))})
    yield joints("bottom tab 1 mm too long", "base thickness", {"P": add(wall, box(9, -t - 1, 21, 0))})
    yield joints("gusset without side tab", "expected one side tab", {"G": cut(gusset, box(-t - 1, -t - 1, 0, 21))})
    yield joints("gusset 1 mm away from the wall", "does not touch the face",
                 placed=put | {"G": put["G"]._replace(origin=put["G"].origin - 1)})
    yield joints("gusset mirrored", "points away", placed=put | {"G": put["G"]._replace(sign=1.0)})
    solid_wall = Polygon(wall.exterior)
    yield joints("wall without the side window", "has no window", {"P": solid_wall})
    yield joints("side window shifted", "off centre", {"P": cut(solid_wall, box(38.8, 5.0, 41.35, 15.0))})
    yield joints("side tab 1 mm too long", "panel thickness", {"G": add(gusset, box(-t - 1, 5, 0, 15))})
    yield joints("window nobody uses", "receives 0 tabs", {"B": cut(base, box(80, 10, 92, 12.4))})
    yield joints("wall past the base edge", "overhangs the base", placed=put | {"P": put["P"]._replace(origin=30.0)})
    yield Case("second wall in the same plane",
               lambda: proj.joint_problems(good | {"Q": wall}, put | {"Q": put["P"]}), "overlap in the same plane")
    yield joints("gusset through the wall", "cross each other", placed=put | {"G": put["G"]._replace(origin=45.0)})

    art = proj.wall_art()
    yield Case("art off the part", lambda: proj.art_problems(good, translate(art, 60.0)), "art leaves the part")
    yield Case("gusset pushed 1 mm into the wall",
               lambda: proj.solid_problems(proj.assemble(good, put | {"G": put["G"]._replace(origin=put["G"].origin + 1)})),
               "occupy the same place")

    def refuses(out: Path) -> list[str]:
        found = raised(lambda: proj.main(out, good | {"B": Polygon(base.exterior)}))
        return [f"left files behind in {out}"] if out.exists() else found

    yield Case("failed project writes nothing", lambda: refuses(workdir / "refused"), "checks failed")


def sheet_cases(workdir: Path) -> Iterator[Case]:
    two = MultiPolygon([box(0, 0, 10, 10), box(20, 0, 30, 10)])
    yield Case("floating piece sent to a sheet",
               lambda: raised(lambda: nest_and_write([("X", two, [])], workdir / "n", dry=True)), "floating piece")
    yield Case("part larger than the sheet",
               lambda: raised(lambda: nest_and_write([("X", box(0, 0, 400, 50), [])], workdir / "n", dry=True), ValueError),
               "do not fit")


def drawing(extra: Callable[[Modelspace], object] | None = None) -> Drawing:
    """A sheet that passes the pre-flight (one part with a window and a filled square), plus the fault drawn by `extra`."""
    doc = new_doc()
    msp = doc.modelspace()
    cut_path(msp, rect(20, 20, 80, 60))
    cut_path(msp, rect(30, 24, 42, 26.4))                  # window 4 mm from the lower edge
    emit_engrave(msp, box(50, 35, 60, 45))
    if extra:
        extra(msp)
    return doc


def cut_path(msp: Modelspace, points: list[tuple[float, float]], layer: str = "CUT", close: bool = True) -> None:
    msp.add_lwpolyline(points, close=close, dxfattribs={"layer": layer})


def segments(msp: Modelspace, points: list[tuple[float, float]]) -> None:
    for a, b in zip(points, [*points[1:], points[0]]):
        msp.add_line(a, b, dxfattribs={"layer": "CUT"})


def each(*draw: Callable[[Modelspace], object]) -> Callable[[Modelspace], None]:
    def run(msp: Modelspace) -> None:
        for step in draw:
            step(msp)
    return run


def preflight_cases(workdir: Path) -> Iterator[Case]:
    def sheet(name: str, expect: str, extra: Callable[[Modelspace], object]) -> Case:
        return Case(name, lambda: dxf_preflight.check_doc(drawing(extra), SHEET), expect)

    engrave = {"layer": "ENGRAVE"}
    yield sheet("line on ENGRAVE", "open geometry on ENGRAVE", lambda m: m.add_line((25, 50), (45, 50), dxfattribs=engrave))
    yield sheet("outline left open on ENGRAVE", "open geometry on ENGRAVE",
                lambda m: cut_path(m, rect(25, 45, 40, 55), "ENGRAVE", close=False))
    yield sheet("outline without fill", "unfilled outline", lambda m: cut_path(m, rect(25, 45, 40, 55), "ENGRAVE"))
    yield sheet("pattern fill", "pattern HATCH", lambda m: m.add_hatch(dxfattribs=engrave).set_pattern_fill("ANSI31"))
    yield sheet("TEXT entity", "TEXT on ENGRAVE", lambda m: m.add_text("oi", dxfattribs=engrave))
    yield sheet("extra layer", "only CUT and ENGRAVE", lambda m: m.add_line((25, 50), (45, 50), dxfattribs={"layer": "SCORE"}))
    yield sheet("window drawn twice", "path cut twice", lambda m: cut_path(m, rect(30, 24, 42, 26.4)))
    yield sheet("two parts sharing an edge", "path cut twice", lambda m: cut_path(m, rect(80, 20, 120, 60)))
    yield sheet("circle drawn twice", "path cut twice",
                lambda m: [m.add_circle((70, 50), 3, dxfattribs={"layer": "CUT"}) for _ in range(2)])
    yield sheet("slit running back over itself", "runs over itself",
                lambda m: cut_path(m, [(25, 50), (45, 50), (30, 50)], close=False))
    yield sheet("part inside the margin", "outside the 280 x 200", lambda m: cut_path(m, rect(2, 100, 40, 130)))
    yield sheet("part past the right edge", "outside the 280 x 200", lambda m: cut_path(m, rect(260, 100, 290, 130)))
    yield sheet("engraving off the sheet", "on ENGRAVE: x", lambda m: emit_engrave(m, box(100, 197, 110, 205)))
    yield sheet("window 3 mm from the edge", "from the edge of its part", lambda m: cut_path(m, rect(50, 23, 62, 25.4)))
    yield sheet("window of loose segments near the edge", "from the edge of its part",
                lambda m: segments(m, rect(50, 23, 62, 25.4)))
    yield sheet("window near the edge of a segment-drawn part", "from the edge of its part",
                each(lambda m: segments(m, rect(100, 20, 140, 60)), lambda m: segments(m, rect(137, 30, 139.4, 42))))

    bad = box(0, 0, 60, 40).difference(box(10, 2, 22, 4.4))
    yield Case("nest refuses a bad sheet and writes nothing",
               lambda: refused_sheet(workdir / "bad-sheet", bad), "pre-flight failed")
    file = workdir / "cli.dxf"
    drawing(lambda m: cut_path(m, rect(2, 100, 40, 130))).saveas(file)
    yield Case("command line exits 1", lambda: [f"exit {quietly(lambda: dxf_preflight.main([str(file)]))}"], "exit 1")


def refused_sheet(out: Path, poly: BaseGeometry) -> list[str]:
    found = raised(lambda: nest_and_write([("X", poly, [])], out), ValueError)
    return [f"left files behind in {out}"] if out.exists() else found


def quietly(action: Callable[[], object]) -> object:
    with contextlib.redirect_stdout(io.StringIO()):
        return action()


def preflight_quiet(workdir: Path) -> list[str]:
    """Good drawings the pre-flight must accept, so that it can be left on."""
    coupon = workdir / "coupon.dxf"
    make_coupon(coupon, center=2.6, step=0.1)
    art = box(5, 5, 25, 15)
    nest_and_write([("R", box(0, 0, 60, 40).difference(box(10, 3.95, 22, 6.35)), [], art)], workdir / "raster",
                   raster_art=True)
    good = {"clean sheet": dxf_preflight.check_doc(drawing(), SHEET),
            "lines crossing and touching at a corner": dxf_preflight.check_doc(drawing(each(
                lambda m: cut_path(m, [(90, 90), (110, 110)], close=False),
                lambda m: cut_path(m, [(90, 110), (110, 90)], close=False),
                lambda m: cut_path(m, rect(80, 60, 100, 80)))), SHEET),
            "fit coupon": dxf_preflight.check_file(coupon, SHEET),
            "raster sheet": dxf_preflight.check_file(workdir / "raster" / "02_folha_1.dxf", SHEET)}
    return [f"{name}: expected no problem, got {found}" for name, found in good.items() if found]


def robot_cases(workdir: Path) -> Iterator[Case]:
    yield Case("battery pushed onto the board", lambda: robot.check(robot.layout(battery_y=40.0, battery_z=6.0)),
               "occupy the same place")
    yield Case("wheels inside the motors", lambda: robot.check(robot.layout(wheel_gap=-3.0)), "occupy the same place")
    yield Case("battery hanging under the deck", lambda: robot.check(robot.layout(battery_z=-40.0)), "from the ground")

    def refuses(out: Path) -> list[str]:
        found = raised(lambda: robot.main(out, robot.layout(wheel_gap=-3.0)))
        return [f"left files behind in {out}"] if out.exists() else found

    yield Case("failed robot writes nothing", lambda: refuses(workdir / "refused-robot"), "checks failed")

    def box_part(num: int, label: str, geom: BaseGeometry, z: float) -> Part:
        return part(num, label, geom, (0, 0, z), (1, 0, 0), (0, 1, 0), (0, 0, 1), 4.0, "#000000")

    ring = box_part(1, "wheel", box(0, 0, 20, 20).difference(box(5, 5, 15, 15)), 0.0)
    peg = box_part(2, "peg", box(7, 7, 13, 13), 0.0)

    def crashes(check: Collider) -> list[str]:
        return [f"{a}-{b} collide" for a, b in check.collisions([ring, peg])]

    def spinning() -> list[str]:
        assert not crashes(Collider()), "a peg inside a still hole is not a collision"
        return crashes(Collider(spinning={"wheel"}))

    yield Case("spinning part fills its holes", spinning, "1-2 collide")

    def allowed_pair() -> list[str]:
        assert not crashes(Collider(spinning={"wheel"}, allowed=[{"wheel", "peg"}])), "an allowed pair was reported"
        return crashes(Collider(spinning={"wheel"}, allowed=[{"wheel", "other"}]))

    yield Case("only the listed pair is allowed", allowed_pair, "1-2 collide")
    yield Case("unknown material", lambda: raised(lambda: part(1, "x", box(0, 0, 1, 1), (0, 0, 0), (1, 0, 0), (0, 1, 0),
               (0, 0, 1), 1.0, "#000000", material="wood")), "unknown material")  # type: ignore[arg-type]
    yield Case("part with no recorded holes", lambda: raised(lambda: holes("sg90", (0, 0), 3.0)), "no mounting holes")


def file_cases(workdir: Path) -> Iterator[Case]:
    empty = workdir / "empty.stl"
    empty.write_text("solid x\nendsolid x\n")
    yield Case("STL without triangles", lambda: raised(lambda: stl_bbox.size(empty)), "no triangles")
    yield Case("screenshot of a page that is not a viewer",
               lambda: raised(lambda: render3d.page("<html></html>", 0, 1, False, False)), "not an assembly3d viewer")


GOOD_GCODE = """;FLAVOR:Marlin
M140 S60
M104 S220
G28
G92 E0
G1 X10 Y20 Z0.3 F3000
G1 X10 Y200 E15 ; purge line, outside the part
;LAYER:0
G0 X80 Y90 Z0.2
G1 X160 Y90 E20
G1 X160 Y170 E25
G0 Z20.8
G1 X80 Y170 E30
G91
G1 Z10
G90
G1 X0 Y0
M104 S0
"""


def gcode_report(text: str) -> list[str]:
    return gcode.relatorio(gcode.resumir(text.splitlines()), 60, 220)


def print_cases(workdir: Path) -> Iterator[Case]:
    def changed(name: str, expect: str, old: str, new: str) -> Case:
        assert old in GOOD_GCODE
        return Case(name, lambda: gcode_report(GOOD_GCODE.replace(old, new)), expect)

    yield changed("file asks for another bed", "mesa: arquivo pede 50 C; vai usar 60 C   <-- DIFERENTE", "M140 S60", "M140 S50")
    yield changed("file asks for another nozzle", "bico: arquivo pede 200 C", "M104 S220", "M109 R200")
    yield changed("file without temperatures", "nao pede nenhuma", "M104 S220", "M105")
    yield changed("part wider than the bed", "FORA: X vai de 0 a 230", "X160 Y90", "X230 Y90")
    yield changed("part taller than the printer", "FORA: Z", "G0 Z20.8", "G0 Z265")      # the final lift reaches 275
    yield changed("move below zero", "FORA: Y vai de -5", "G1 X0 Y0", "G1 X0 Y-5")
    yield changed("relative move leaving the bed", "FORA: X", "G1 Z10", "G1 Z10 X200")
    yield changed("offset by G92", "FORA: X", ";LAYER:0", "G92 X-100\n;LAYER:0")
    yield changed("file in inches", "polegadas", "G28", "G20\nG28")
    yield changed("arcs", "arcos G2/G3", "G1 X160 Y170 E25", "G3 X160 Y170 I-5 J40 E25")

    big = workdir / "big.gcode"
    big.write_text(GOOD_GCODE.replace("X160 Y90", "X230 Y90"))

    def run(*flags: str) -> list[str]:
        """Run the command as the user would, on a port that does not exist: reaching the printer would show up."""
        done = subprocess.run([sys.executable, "-B", str(HERE / "imprimir_gcode.py"), str(big), "--porta",
                               str(workdir / "no-port"), *flags], capture_output=True, text=True, timeout=60)
        return [f"exit {done.returncode}: {done.stdout}{done.stderr}"]

    yield Case("print outside the volume is refused before the port", run, "nada foi enviado")
    yield Case("--conferir never opens the port", lambda: [r for r in run("--conferir") if "no-port" not in r], "exit 1")
    yield Case("--forcar goes on to the port", lambda: run("--forcar"), "no-port")


def fit_cases(workdir: Path) -> Iterator[Case]:
    good = fit_log.Fit("2026-01-31", "laser", "MDF", "2.3", "Aba em janela", "2.4", "snug", "example, not a real result")
    today = datetime.date(2026, 2, 1)

    def bad(name: str, expect: str, **change: str) -> Case:
        return Case(name, lambda: fit_log.problems(good._replace(**change), today), expect)

    yield bad("date in the wrong format", "is not YYYY-MM-DD", date="31/01/2026")
    yield bad("result from the future", "in the future", date="2026-02-02")
    yield bad("unknown process", "is not one of laser, print", process="cnc")
    yield bad("no material", "material is empty", material=" ")
    yield bad("laser entry without thickness", "needs the sheet thickness", thickness_mm="")
    yield bad("thickness that is not a number", "thickness 'fino'", thickness_mm="fino")
    yield bad("no drawn value", "drawn value ''", drawn_mm="")
    yield bad("joint that is not in the catalog", "is not in joints.md", joint="cola quente")
    yield bad("vague result", "result 'ok' is not one of", result="ok")

    log = workdir / "log.csv"
    shutil.copy(fit_log.LOG, log)

    def refused() -> list[str]:
        before = log.read_text()
        found = raised(lambda: fit_log.add(good._replace(result="ok"), log), ValueError)
        return found if log.read_text() == before else ["a refused entry was written"]

    yield Case("refused entry is not written", refused, "entry refused")

    def damaged(name: str, text: str, expect: str) -> Case:
        file = workdir / f"{name}.csv"
        file.write_text(text)
        return Case(name, lambda: raised(lambda: fit_log.read(file), ValueError), expect)

    header = ",".join(fit_log.FIELDS) + "\n"
    yield damaged("log with another header", "a,b\n", "first line must be")
    yield damaged("log with a short row", header + "2026-01-31,laser\n", "columns instead of")
    yield damaged("log with a bad row", header + ",".join(good._replace(result="ok", note="example")) + "\n", "line 2: result")


def fit_quiet(workdir: Path) -> list[str]:
    """The shipped log is valid, and a complete entry goes in and comes back."""
    shipped = raised(lambda: fit_log.read(), ValueError)
    log = workdir / "roundtrip.csv"
    log.write_text(",".join(fit_log.FIELDS) + "\n")
    entry = fit_log.Fit("2026-01-31", "print", "PLA", "", "Pressão", "0.05", "tight", 'example, with a comma and "quotes"')
    fit_log.add(entry, log)
    return shipped + ([] if fit_log.read(log) == [entry] else [f"entry changed on the way: {fit_log.read(log)}"])


def print_quiet(workdir: Path) -> list[str]:
    lines = gcode_report(GOOD_GCODE)
    found = [line for line in lines if "FORA" in line or "DIFERENTE" in line or "aviso" in line]
    if not any("peca: 80.0 x 80.0 mm, altura 20.8 mm" in line for line in lines):     # the purge line is not the part
        found.append(f"wrong part size in {lines}")
    return [f"good G-code: {found}"] if found else []


def clean_runs(workdir: Path) -> list[str]:
    """Both examples must pass untouched, or a failing case would prove nothing."""
    failures: list[str] = []
    for name, run, expected in (("exemplo_projeto", proj.main, "montagem_3d.html"),
                                ("exemplo_robo", robot.main, "montagem_robo.html")):
        out = workdir / name
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            problems = raised(lambda: run(out))
        if problems or not (out / expected).is_file():
            failures.append(f"{name}: {problems[0] if problems else expected + ' was not written'}")
        else:
            print(f"ok    {name} runs: {said.getvalue().splitlines()[0]}")
    return failures


def box_cases(workdir: Path) -> Iterator[Case]:
    good = caixa.build(caixa.BoxSpec(80, 60, 40))
    front = good.outlines["frente"]
    x0, y0, x1, y1 = Polygon(front.interiors[0]).bounds

    def broken(name: str, expect: str, poly: Polygon) -> Case:
        return Case(name, lambda: joint_problems(good.plates, good.outlines | {"frente": poly}, good.joints), expect)

    filled = Polygon(front.exterior, list(front.interiors)[1:])
    yield broken("box window missing", "window missing", filled)
    yield broken("box window nobody uses", "receives 0 tabs", cut(front, box(30, 10, 42, 12.4)))
    yield broken("box window 1 mm too tall", "window missing or the wrong size", cut(front, box(x0, y0, x1, y1 + 1)))
    yield broken("box tab cut off", "tab missing", cut(front, box(0, -3, 80, -0.5)))
    near = Joint("esquerda", "frente", 8.5, 12.0)
    yield Case("box window at the edge", lambda: joint_problems(
        good.plates, joinery.cut_joints(good.plates, [near]), [near]), "from the edge")
    yield Case("box tab through a closed face",
               lambda: caixa.check(good._replace(outlines=good.outlines | {"frente": filled}), {}), "window missing")
    solid = good.outlines | {"frente": Polygon(front.exterior)}
    yield Case("box walls crossing without windows",
               lambda: caixa.check(good._replace(outlines=solid, joints=[]), {}), "occupy the same place")
    art = caixa.front_text(good, "TESTE")
    yield Case("box art off the face", lambda: caixa.check(good, {"frente": translate(art, 80.0)}), "art leaves")
    yield Case("box art under the table", lambda: caixa.check(good, {"fundo": art}), "touches the table")
    yield Case("box too small", lambda: raised(lambda: caixa.build(caixa.BoxSpec(15, 60, 40)), ValueError), "too small")
    out = workdir / "box-refused"
    yield Case("refused box writes nothing", lambda: [] if out.exists() else raised(
        lambda: caixa.write(good, out, {"fundo": art}), ValueError), "box checks failed")


def box_quiet(workdir: Path) -> list[str]:
    """Boxes from the smallest to a two-sheet one, with and without lid, pass their own checks and the pre-flight."""
    found: list[str] = []
    sizes = ((20, 20, 16, True), (80, 60, 40, True), (47, 90, 25, False), (150, 100, 70, True))
    for number, (w, d, h, lid) in enumerate(sizes):
        try:
            made = caixa.build(caixa.BoxSpec(w, d, h, lid))
            quietly(lambda: caixa.write(made, workdir / f"box-{number}", {"frente": caixa.front_text(made, "OK", 4.0)}))
        except (AssertionError, ValueError) as error:
            found.append(f"good box {w} x {d} x {h} refused: {error}")
    return found


def triangle_stl(path: Path, triangles: int = 1) -> Path:
    facet = "facet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 5 3\nendloop\nendfacet\n"
    path.write_text("solid t\n" + facet * triangles + "endsolid t\n")
    return path


def mesh_cases(workdir: Path) -> Iterator[Case]:
    empty = triangle_stl(workdir / "empty.stl", 0)
    yield Case("STL without triangles", lambda: raised(lambda: mesh(1, "m", empty, "#fff")), "no triangles")
    huge = triangle_stl(workdir / "huge.stl", assembly3d.MAX_TRIANGLES + 1)
    yield Case("STL too heavy for the viewer", lambda: raised(lambda: mesh(1, "m", huge, "#fff")), "coarser mesh")
    one = mesh(1, "m", triangle_stl(workdir / "one.stl"), "#fff", o=(100, 0, 0))
    yield Case("collision test on a mesh", lambda: raised(lambda: Collider().collisions([one, one]), ValueError),
               "no collision test for STL")


def mesh_quiet(workdir: Path) -> list[str]:
    """A mesh lands where its frame puts it."""
    one = mesh(1, "m", triangle_stl(workdir / "placed.stl"), "#fff", o=(100, 0, 0), u=(0, 1, 0), v=(-1, 0, 0))
    got = (corners(one).min(0).tolist(), corners(one).max(0).tolist())
    return [] if got == ([95.0, 0.0, 0.0], [100.0, 10.0, 3.0]) else [f"mesh placed at {got}"]


def plate_stl(path: Path, poly: Polygon, thickness: float) -> Path:
    path.write_bytes(converter.prism(poly, thickness))
    return path


def convert_cases(workdir: Path) -> Iterator[Case]:
    wedge = workdir / "wedge.stl"
    corners3 = ((0, 0, 0), (20, 0, 0), (0, 20, 0), (0, 0, 20))
    wedge.write_text("solid w\n" + "".join(
        "facet normal 0 0 0\nouter loop\n" + "".join("vertex %d %d %d\n" % corners3[i] for i in face)
        + "endloop\nendfacet\n" for face in ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3))) + "endsolid w\n")
    plate = Polygon(rect(0, 0, 60, 40))
    out = workdir / "converted"

    def refused(stl: Path) -> list[str]:
        return raised(lambda: quietly(lambda: converter.to_mdf(stl, out)), ValueError)

    yield Case("3D shape to MDF", lambda: refused(wedge), "sem conversao automatica")
    yield Case("odd thickness to MDF", lambda: refused(plate_stl(workdir / "odd.stl", plate, 5.8)), "chapas de")
    near = cut(plate, box(1, 10, 3.4, 22))
    yield Case("window at the edge to MDF", lambda: refused(plate_stl(workdir / "near.stl", near, 2.3)), "pre-flight")

    def advice(stl: Path, **needs: bool) -> list[str]:
        return [f"{a.process}: {r}" for a in converter.recommend(stl, **needs) for r in a.reasons]

    flat = plate_stl(workdir / "flat.stl", plate, 2.3)
    yield Case("flexible plate", lambda: advice(flat, flexible=True), "impressao: precisa dobrar")
    huge = plate_stl(workdir / "huge-plate.stl", Polygon(rect(0, 0, 400, 300)), 2.3)
    yield Case("plate bigger than sheet and bed", lambda: advice(huge), "nenhum")
    yield Case("3D shape advice", lambda: advice(wedge), "impressao: forma 3D")
    open_path = workdir / "open.dxf"
    drawing(lambda msp: cut_path(msp, [(10, 10), (40, 10), (40, 30)], close=False)).saveas(open_path)
    yield Case("open path to STL", lambda: raised(lambda: converter.to_stl(open_path, out), ValueError), "open path")


def convert_quiet(workdir: Path) -> list[str]:
    """Box sheet -> STL parts (closed meshes, press-fit windows) -> sheets again with the same outlines."""
    made = caixa.build(caixa.BoxSpec(80, 60, 40))
    quietly(lambda: caixa.write(made, workdir / "round"))
    stls = converter.to_stl(workdir / "round" / "01_caixa_1.dxf", workdir / "round-stl", t=2.3, clearance=0.05)
    found: list[str] = []
    for stl in stls:
        points = stl_bbox.vertices(stl.read_bytes())
        edges = Counter((points[i + k], points[i + (k + 1) % 3]) for i in range(0, len(points), 3) for k in range(3))
        if any(count != 1 or edges[b, a] != 1 for (a, b), count in edges.items()):
            found.append(f"{stl.name}: mesh is not closed")
        plates = converter.plate_pieces(stl)
        if plates is None:
            found.append(f"{stl.name}: not read back as a plate")
            continue
        (before,) = plates
        quietly(lambda: converter.to_mdf(stl, workdir / f"back-{stl.stem}"))
        (after,) = converter.drawing_pieces(workdir / f"back-{stl.stem}" / "01_convertido_1.dxf")
        turned = rotate(after.outline, -90, origin=(0, 0))
        turned = translate(turned, -turned.bounds[0], -turned.bounds[1])
        if min(before.outline.symmetric_difference(g).area for g in (after.outline, turned)) > 1.0:
            found.append(f"{stl.name}: outline changed on the way back")
    return found


def leftover_cases(workdir: Path) -> Iterator[Case]:
    def nest(free: list[tuple[float, float, float, float]], name: str) -> list[str]:
        return raised(lambda: quietly(lambda: nest_and_write([("peca", box(0, 0, 60, 30), [])], workdir / name, free=free)),
                      ValueError)

    yield Case("part larger than every leftover", lambda: nest([(10, 10, 50, 50)], "left-small"), "do not fit the free areas")
    yield Case("overlapping leftovers", lambda: nest([(10, 10, 90, 90), (80, 10, 160, 90)], "left-over"), "free areas overlap")


def leftover_quiet(workdir: Path) -> list[str]:
    """Parts spread over two free rectangles, rotated when needed, stay inside them."""
    free = [(150.0, 100.0, 275.0, 195.0), (10.0, 10.0, 60.0, 90.0)]
    names: list[NestPart] = [("a", box(0, 0, 60, 40), []), ("b", box(0, 0, 60, 40), []), ("c", box(0, 0, 70, 30), [])]
    quietly(lambda: nest_and_write(names, workdir / "left", free=free, label=False))
    cuts = converter.drawing_pieces(workdir / "left" / "02_folha_1.dxf")
    doc = readfile(workdir / "left" / "02_folha_1.dxf")
    outside: list[str] = []
    for entity in doc.modelspace().query('LWPOLYLINE[layer=="CUT"]'):
        xs, ys = zip(*((p.x, p.y) for p in make_path(entity).flattening(0.1)))
        if not any(box(*r).covers(box(min(xs), min(ys), max(xs), max(ys))) for r in free):
            outside.append(f"part cut outside the free areas at {min(xs):.0f}, {min(ys):.0f}")
    return outside if len(cuts) == 3 else [f"expected 3 parts on the leftover sheet, found {len(cuts)}"]


def toy_catalog(source: str = "pesado", mass: float | None = 100.0) -> dict[str, Bought]:
    return {"cell": Bought("page", "", {"x": 10.0, "y": 10.0, "z": 10.0}, mass_g=mass, current_ma=0, peak_ma=0,
                           capacity_mah=1000, data_source=source),
            "motor": Bought("page", "", {"x": 10.0, "y": 10.0, "z": 10.0}, mass_g=50.0, current_ma=200, peak_ma=900,
                            data_source=source)}


def toy_assembly() -> list[Part]:
    def at(num: int, label: str, x: float) -> Part:
        return part(num, label, box(0, 0, 10, 10), (x, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), 10, "#fff", material="bought")
    plate = part(4, "base", box(0, 0, 100, 10), (0, 0, -10), (1, 0, 0), (0, 1, 0), (0, 0, 1), 10, "#fff")
    return [at(1, "cell", 0), at(2, "motor", 90), at(3, "motor", 90), plate]


def bom_cases(workdir: Path) -> Iterator[Case]:
    def found(**changes: object) -> list[str]:
        catalog = toy_catalog(str(changes.get("source", "pesado")), None if "no_mass" in changes else 100.0)
        r = bom.report(toy_assembly(), densities={} if "no_density" in changes else {"mdf": 1.0},
                       support=[(0, 0), (20, 0), (20, 10), (0, 10)] if "support" in changes else (), catalog=catalog)
        return r.problems + [f"MEDIR {m}" for m in r.missing]

    yield Case("part without a mass", lambda: found(no_mass=True), "MEDIR massa de cell")
    yield Case("plate without a density", lambda: found(no_density=True), "MEDIR densidade de mdf")
    yield Case("value without a source", lambda: found(source=""), "sem fonte")
    yield Case("centre of mass outside the support", lambda: found(support=True), "fora do apoio")
    yield Case("label not in the catalog", lambda: bom.report(toy_assembly(), catalog={}).problems, "not in the catalog")


def bom_quiet(workdir: Path) -> list[str]:
    """100 g at x 5, two 50 g at x 95, a 10 g plate at x 50: totals, centre, current and battery time."""
    r = bom.report(toy_assembly(), densities={"mdf": 1.0}, support=[(0, 0), (100, 0), (100, 10), (0, 10)],
                   catalog=toy_catalog())
    centre = r.centre[0] if r.centre else 0.0
    got = (round(r.mass_g), round(centre), r.current_ma, r.peak_ma, r.hours, r.problems, r.missing)
    want: tuple[object, ...] = (210, 50, 400, 1800, 2.5, [], [])
    return [] if got == want else [f"bill of materials: got {got}, expected {want}"]


def fake_render(html: Path, png: Path, explode: float) -> None:
    Image.new("RGB", (40, 30), "gray").save(png)


def manual_cases(workdir: Path) -> Iterator[Case]:
    made = caixa.build(caixa.BoxSpec(80, 60, 40))
    parts = joinery.solids(made.plates, made.outlines)
    pdf = workdir / "manual-refused.pdf"

    def found(steps: list[manual.Step]) -> list[str]:
        out = raised(lambda: manual.write_manual(pdf, "x", parts, steps, [1, 1, 1], [0, 0, 0], fake_render), ValueError)
        return [f"wrote {pdf}"] if pdf.exists() else out

    good = caixa.steps(made)
    yield Case("part left out of the manual", lambda: found(good[:-1]), "is never mounted")
    yield Case("part mounted twice", lambda: found([*good, good[-1]]), "is mounted twice")
    yield Case("step with an unknown part", lambda: found([*good, manual.Step("x", (Move((99,)),))]), "does not exist")


def order_cases(workdir: Path) -> Iterator[Case]:
    parts = proj.assemble(proj.outlines(), proj.placements())
    base, wall, gusset = proj.MOVES

    def found(*moves: Move) -> list[str]:
        return assembly_order.order_problems(parts, moves)

    yield Case("gusset straight down", lambda: found(base, wall, Move((3,), ((0, 0, 20),))), "hits parede")
    yield Case("path that starts inside the wall", lambda: found(base, wall, Move((3,), ((0, 0, 0.5),))), "hits parede")
    yield Case("wall after the gusset", lambda: found(base, Move((3,), gusset.path), wall), "hits mao francesa")
    yield Case("move without a path", lambda: found(base, Move((2,)), gusset), "no path")
    yield Case("segment of zero length", lambda: found(base, Move((2,), ((0, 0, 20), (0, 0, 0))), gusset), "zero length")
    yield Case("part never mounted", lambda: found(base, wall), "is never mounted")
    made = caixa.build(caixa.BoxSpec(80, 60, 40))
    front, left, right, back, bottom, lid = (move for step in caixa.steps(made) for move in step.moves)
    walls = joinery.solids(made.plates, made.outlines)
    late = [front, back, Move(left.parts, ((0, 0, 40),)), right, bottom, lid]
    yield Case("box side dropped in after front and back",
               lambda: assembly_order.order_problems(walls, late), "esquerda hits")
    stl = triangle_stl(workdir / "order.stl")
    shown = [mesh(1, "peca", stl, "#888888", (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))]
    yield Case("mesh in the assembly order", lambda: raised(
        lambda: assembly_order.order_problems(shown, [Move((1,))]), ValueError), "no assembly test for STL")


def manual_quiet(workdir: Path) -> list[str]:
    """The box manual has a cover and one page per step."""
    made = caixa.build(caixa.BoxSpec(80, 60, 40, lid=False))
    pages = manual.write_manual(workdir / "manual.pdf", "x", joinery.solids(made.plates, made.outlines), caixa.steps(made),
                                [1, 1, 1], [0, 0, 0], fake_render)
    return [] if pages == 3 else [f"manual has {pages} pages, expected 3"]


SUITES: tuple[Callable[[Path], Iterator[Case]], ...] = (joint_cases, sheet_cases, preflight_cases, print_cases,
                                                    fit_cases, robot_cases, file_cases,
                                                    box_cases, mesh_cases,
                                                    convert_cases, leftover_cases,
                                                    bom_cases, manual_cases,
                                                    order_cases)
def stack_quiet(workdir: Path) -> list[str]:
    """Layers that only touch share nothing, even when a face lands on a voxel centre and floats round it inwards."""
    layers = [part(k + 1, f"layer{k}", box(0, 0, 40, 40), (0, 0, 30.0 + 2.4 * (k + 1)), (1, 0, 0), (0, 1, 0),
                   (0, 0, 1), 2.4, "#000000") for k in range(40)]
    return [f"{a} and {b} only touch but collide ({mm3:.0f} mm3)"
            for (a, b), (mm3, _) in Collider().collisions(layers).items()]


QUIET: tuple[Callable[[Path], list[str]], ...] = (stack_quiet, preflight_quiet, print_quiet, fit_quiet, box_quiet, mesh_quiet, convert_quiet, leftover_quiet,
                                               bom_quiet, manual_quiet)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="autoteste-") as folder:
        workdir = Path(folder)
        failures = clean_runs(workdir)
        for good_inputs in QUIET:
            failures += good_inputs(workdir)
        total = 0
        for suite in SUITES:
            for case in suite(workdir):
                total += 1
                found = case.problems()
                if any(case.expect in problem for problem in found):
                    print(f"ok    {case.name}: caught '{case.expect}'")
                else:
                    failures.append(f"{case.name}: expected '{case.expect}', got {found or 'silence'}")
    for failure in failures:
        print(f"FAIL  {failure}")
    print(f"{total} broken inputs, {len(failures)} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
