"""Self-test of the skill: the two examples run clean, and every check complains about a broken input.

    ~/.venvs/laser/bin/python -B autoteste.py

A case passes only if its check reports the expected message; a check that stays quiet, or complains about something
else, fails the run (exit 1). Everything is written to a temporary folder. The printer is never touched.
"""
import contextlib
import io
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry

import exemplo_projeto as proj
import exemplo_robo as robot
import render3d
import stl_bbox
from assembly3d import part
from collide import Collider
from joint_audit import Place
from laserlib import nest_and_write
from robot_parts import holes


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


def robot_cases(workdir: Path) -> Iterator[Case]:
    yield Case("battery pushed onto the board", lambda: robot.check(robot.layout(battery_y=40.0, battery_z=6.0)),
               "occupy the same place")
    yield Case("wheels inside the motors", lambda: robot.check(robot.layout(wheel_gap=-3.0)), "occupy the same place")
    yield Case("battery hanging under the deck", lambda: robot.check(robot.layout(battery_z=-40.0)), "from the ground")

    def refuses(out: Path) -> list[str]:
        found = raised(lambda: robot.main(out, robot.layout(wheel_gap=-3.0)))
        return [f"left files behind in {out}"] if out.exists() else found

    yield Case("failed robot writes nothing", lambda: refuses(workdir / "refused-robot"), "checks failed")

    def box_part(num: int, label: str, geom: BaseGeometry, z: float) -> dict[str, object]:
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


SUITES: tuple[Callable[[Path], Iterator[Case]], ...] = (joint_cases, sheet_cases, robot_cases, file_cases)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="autoteste-") as folder:
        workdir = Path(folder)
        failures = clean_runs(workdir)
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
