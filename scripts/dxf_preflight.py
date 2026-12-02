"""Pre-flight of a final DXF, as the laser will see it. `laserlib.nest_and_write` runs it before writing any sheet.

    ~/.venvs/laser/bin/python -B dxf_preflight.py sheet.dxf [folder ...] [--margem 5]

`--margem 0` is for a single piece drawn at the origin and cut from scrap.

Reports: anything outside layers CUT and ENGRAVE (layers switched off are ignored); open or unfilled geometry on
ENGRAVE (the laser would cut it); the same path cut twice; geometry past the sheet minus its margin; and a tab window
closer than `MIN_EDGE` to the edge of its part. Exit 1 if any file has a problem.
Not covered: raster PNG files, distances between two holes, art leaving its part (the generator checks that).
"""
import argparse
import sys
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import NamedTuple, cast

from ezdxf.document import Drawing
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.entities.hatch import Hatch
from ezdxf.entities.insert import Insert
from ezdxf.filemanagement import readfile
from ezdxf.path import from_hatch, make_path
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Polygon
from shapely.ops import linemerge, unary_union

CUT, ENGRAVE = "CUT", "ENGRAVE"
CURVES = frozenset({"LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"})
FLAT = 0.01                  # mm, curve flattening
SAME = 0.03                  # mm: two paths closer than this burn the same line
MIN_REPEAT = 1.0             # mm of shared path from which a double cut counts (crossings and corners stay below)
TOL = 0.01
WINDOW_SHORT = (2.0, 3.2)    # short side of a tab window, mm (MDF, acrylic and the fit coupon)
MIN_EDGE = 4.0               # a tab window keeps this distance to the edge of its part (laser.md)
EDGE_SLACK = 0.1             # what `widen_windows` takes from that distance (2.3 window drawn 2.4)
SHOWN = 5                    # problems of one kind listed before "and N more"


class Sheet(NamedTuple):
    w: float
    h: float
    margin: float


def _entities(items: Iterable[DXFGraphic]) -> Iterator[DXFGraphic]:
    for entity in items:
        if isinstance(entity, Insert):
            yield from _entities(entity.virtual_entities())
        else:
            yield entity


def _points(entity: DXFGraphic) -> list[tuple[float, float]]:
    return [(p.x, p.y) for p in make_path(entity).flattening(FLAT)]


def _at(line: LineString) -> str:
    x0, y0, x1, y1 = line.bounds
    return f"x {x0:.1f}..{x1:.1f}, y {y0:.1f}..{y1:.1f}"


def _closed(points: Sequence[tuple[float, float]]) -> bool:
    return len(points) > 3 and abs(points[0][0] - points[-1][0]) <= TOL and abs(points[0][1] - points[-1][1]) <= TOL


def _limit(found: list[str], kind: str) -> list[str]:
    return found if len(found) <= SHOWN else [*found[:SHOWN], f"{kind}: and {len(found) - SHOWN} more"]


def _engrave_problems(outlines: list[LineString], fills: list[LineString]) -> list[str]:
    tree = STRtree(fills)
    unfilled = [f"unfilled outline on ENGRAVE (it would be cut): {_at(o)}" for o in outlines
                if not any(o.hausdorff_distance(fills[i]) <= SAME for i in tree.query(o))]
    return _limit(unfilled, "unfilled outline on ENGRAVE")


def _repeat_problems(cuts: list[LineString]) -> list[str]:
    found = [f"path cut twice (it runs over itself): {_at(line)}" for line in cuts
             if line.length - unary_union(line).length > MIN_REPEAT]
    tree = STRtree(cuts)
    for i, line in enumerate(cuts):
        for j in sorted(int(k) for k in tree.query(line.buffer(SAME))):
            if j <= i:
                continue
            shared = line.intersection(cuts[j].buffer(SAME))
            if shared.length > MIN_REPEAT:
                x0, y0, x1, y1 = shared.bounds
                found.append(f"path cut twice: {shared.length:.1f} mm shared near x {x0:.1f}..{x1:.1f}, y {y0:.1f}..{y1:.1f}")
    return _limit(found, "path cut twice")


def _sheet_problems(lines: list[tuple[str, LineString]], sheet: Sheet) -> list[str]:
    low, right, top = sheet.margin - TOL, sheet.w - sheet.margin + TOL, sheet.h - sheet.margin + TOL
    out = [f"outside the {sheet.w:g} x {sheet.h:g} sheet with its {sheet.margin:g} mm margin, on {layer}: {_at(line)}"
           for layer, line in lines
           if line.bounds[0] < low or line.bounds[1] < low or line.bounds[2] > right or line.bounds[3] > top]
    return _limit(out, "outside the sheet")


def _window_problems(cuts: list[LineString]) -> list[str]:
    """Closed cut paths (drawn whole or stitched from segments) -> outline/hole tree -> windows near their part's edge."""
    rings = [line for line in cuts if line.is_closed]
    loose = [LineString([(round(x, 3), round(y, 3)) for x, y in line.coords]) for line in cuts if not line.is_closed]
    if loose:
        merged = linemerge(MultiLineString(loose))
        rings += [g for g in cast("list[LineString]", getattr(merged, "geoms", [merged])) if g.is_closed]
    shapes = sorted((Polygon(r) for r in rings if len(r.coords) > 3), key=lambda p: p.area)
    shapes = [p for p in shapes if p.is_valid and p.area > 0]
    tree = STRtree(shapes)
    parents: list[int | None] = []
    for i, shape in enumerate(shapes):                       # parent = smallest strictly larger outline around it
        around = [int(j) for j in tree.query(shape, predicate="within") if shapes[int(j)].area > shape.area + TOL]
        parents.append(min(around, default=None))
    out: list[str] = []
    for i, shape in enumerate(shapes):
        parent, depth, up = parents[i], 0, parents[i]
        while up is not None:
            depth, up = depth + 1, parents[up]
        if parent is None or depth % 2 == 0:
            continue
        frame = cast(Polygon, shape.minimum_rotated_rectangle)
        corner = list(frame.exterior.coords)
        short = min(LineString(corner[0:2]).length, LineString(corner[1:3]).length)
        if shape.area < 0.99 * frame.area or not WINDOW_SHORT[0] - TOL <= short <= WINDOW_SHORT[1] + TOL:
            continue
        gap = shape.exterior.distance(shapes[parent].exterior)
        if gap < MIN_EDGE - EDGE_SLACK - TOL:
            c = shape.centroid
            out.append(f"window at x {c.x:.1f}, y {c.y:.1f} is {gap:.2f} mm from the edge of its part, minimum {MIN_EDGE:g}")
    return _limit(out, "window near an edge")


def check_doc(doc: Drawing, sheet: Sheet) -> list[str]:
    """Problems of the drawing in modelspace; empty if it can be cut as it is."""
    off = {layer.dxf.name for layer in doc.layers if layer.is_off()}
    problems: list[str] = []
    strangers: list[str] = []
    cuts: list[LineString] = []
    outlines: list[LineString] = []
    fills: list[LineString] = []
    for entity in _entities(doc.modelspace()):
        layer, kind = entity.dxf.layer, entity.dxftype()
        if layer in off:
            continue
        if layer not in (CUT, ENGRAVE):
            strangers.append(f"{kind} on layer '{layer}': only CUT and ENGRAVE are allowed")
        elif layer == ENGRAVE and isinstance(entity, Hatch):
            if not entity.dxf.solid_fill:
                problems.append("pattern HATCH on ENGRAVE: only solid fill engraves as an area")
                continue
            for path in from_hatch(entity):
                points = [(p.x, p.y) for p in path.flattening(FLAT)]
                if len(points) > 3:
                    fills.append(LineString(points))
        elif kind not in CURVES:
            problems.append(f"{kind} on {layer}: use closed filled outlines on ENGRAVE and plain paths on CUT")
        else:
            points = _points(entity)
            if len(points) < 2:
                continue
            if layer == CUT:
                cuts.append(LineString(points))
            elif _closed(points):
                outlines.append(LineString(points))
            else:
                problems.append(f"open geometry on ENGRAVE (it would be cut): {kind}, {_at(LineString(points))}")
    every = [(CUT, line) for line in cuts] + [(ENGRAVE, line) for line in [*outlines, *fills]]
    return [*_limit(strangers, "unknown layer"), *_limit(problems, "bad entity"), *_engrave_problems(outlines, fills),
            *_repeat_problems(cuts), *_sheet_problems(every, sheet), *_window_problems(cuts)]


def check_file(path: Path, sheet: Sheet) -> list[str]:
    return check_doc(readfile(path), sheet)


def main(argv: Sequence[str]) -> int:
    from laserlib import MARGIN, SHEET_H, SHEET_W      # here only: laserlib imports this module
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("paths", type=Path, nargs="+", help="DXF files, or folders of them")
    parser.add_argument("--margem", type=float, default=MARGIN, help="free border of the sheet, mm")
    args = parser.parse_args(argv)
    files: list[Path] = []
    for path in cast("list[Path]", args.paths):
        files += sorted(path.glob("*.dxf")) if path.is_dir() else [path]
    if not files:
        parser.error("no .dxf file found")
    bad = 0
    for file in files:
        problems = check_file(file, Sheet(SHEET_W, SHEET_H, args.margem))
        bad += bool(problems)
        print(f"{'FAIL' if problems else 'ok'}    {file.name}")
        for problem in problems:
            print(f"      {problem}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
