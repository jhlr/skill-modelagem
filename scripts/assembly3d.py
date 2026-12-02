"""3D assembly viewer from the SAME shapely polygons that become the DXF.

Each part = one flat polygon (outline + holes, in its own face-up frame) placed in 3D by
an origin `o` and three axes (u, v, n); it is extruded `t` along n. Explode slider offset `ex`.
See viewer.md. Template: assets/assembly3d_template.html (three.js r128 from CDN).
"""
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast, get_args

from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import LinearRing

from stl_bbox import vertices

ASSETS = Path(__file__).resolve().parent.parent / "assets"
MAX_TRIANGLES = 150_000                  # about 8 MB of HTML; above it the page crawls
Material = Literal["mdf", "acrylic", "printed", "bought"]


class Shape(TypedDict):
    ext: list[list[float]]
    holes: list[list[list[float]]]


class Part(TypedDict):
    """One 3D part of an assembly, as `part` and `mesh` build it. A flat part has `shape`, an STL part has `mesh`."""
    num: int
    label: str
    shape: list[Shape]
    mesh: NotRequired[list[float]]
    o: list[float]
    u: list[float]
    v: list[float]
    n: list[float]
    color: str
    ex: list[float]
    t: float
    noedge: bool
    badge: bool
    material: str
    group: NotRequired[str]             # parts of one group never collide with each other


def _ring(ring: LinearRing) -> list[list[float]]:
    return [[round(x, 2), round(y, 2)] for x, y in list(ring.coords)[:-1]]


def shape_data(geom: BaseGeometry, simplify: float = 0.0) -> list[Shape]:
    """shapely (Multi)Polygon -> [{'ext': [[x,y]..], 'holes': [[[x,y]..]..]}] (2 decimals)."""
    out: list[Shape] = []
    for g in (geom.geoms if hasattr(geom, "geoms") else [geom]):
        if g.is_empty or not isinstance(g, Polygon):
            continue
        if simplify:
            g = cast(Polygon, g.simplify(simplify))
        out.append({"ext": _ring(g.exterior), "holes": [_ring(i) for i in g.interiors]})
    return out


def part(num: int, label: str, geom: BaseGeometry, o: Sequence[float], u: Sequence[float], v: Sequence[float], n: Sequence[float],
         t: float, color: str, ex: Sequence[float] = (0, 0, 0), noedge: bool = False, simplify: float = 0.0, badge: bool = True,
         material: Material = "mdf") -> Part:
    """o = 3D position of the polygon's (0,0); u,v = in-plane axes; n = extrusion direction; t = thickness (mm).
    Wall rule: put the OUTER face on the plane and extrude inward (n points into the box).
    badge=False hides the number sprite (extra pieces of one physical part, e.g. wheel rollers).
    material sets the look (matte MDF, see-through acrylic, glossy printed or bought plastic) and the "by material" colours."""
    assert material in get_args(Material), f"unknown material {material!r}"
    return {"num": num, "label": label, "shape": shape_data(geom, simplify), "o": list(o), "u": list(u),
            "v": list(v), "n": list(n), "color": color, "ex": list(ex), "t": t, "noedge": noedge, "badge": badge,
            "material": material}


BURNT = "#3b2a18"                        # colour of engraved art
ENGRAVING_T = 0.3                        # drawn thickness of the art layer
ENGRAVING_OUT = 0.25                     # how far it sticks out of the face; the rest sinks in so no gap shows


def faces_along_n(u: Sequence[float], v: Sequence[float], n: Sequence[float]) -> bool:
    """True when u x v points the same way as n, which puts the readable side of the art on the far face of the plate."""
    (a, b, c), (d, e, f) = u, v
    normal = (b * f - c * e, c * d - a * f, a * e - b * d)
    return sum(x * y for x, y in zip(normal, n)) > 0


def engraving(num: int, label: str, art: BaseGeometry, o: Sequence[float], u: Sequence[float], v: Sequence[float],
              n: Sequence[float], t: float, far_face: bool, ex: Sequence[float] = (0, 0, 0)) -> Part:
    """The burnt art layer of a plate whose body is `part(..., o, u, v, n, t, ...)`. far_face: the art goes on the face at
    o + t*n (True) or at o (False)."""
    shift = t - (ENGRAVING_T - ENGRAVING_OUT) if far_face else -ENGRAVING_OUT
    origin = [coord + shift * k for coord, k in zip(o, n)]
    return part(num, label, art, origin, u, v, n, ENGRAVING_T, BURNT, ex=ex, noedge=True)


def solid_only(parts: Iterable[Part]) -> list[Part]:
    """The parts that take up room: everything except the engraved art layers (`noedge`)."""
    return [p for p in parts if not p.get("noedge")]


def mesh(num: int, label: str, stl: str | Path, color: str, o: Sequence[float] = (0, 0, 0), u: Sequence[float] = (1, 0, 0),
         v: Sequence[float] = (0, 1, 0), n: Sequence[float] = (0, 0, 1), ex: Sequence[float] = (0, 0, 0), badge: bool = True,
         material: Material = "printed") -> Part:
    """An STL as a viewer part: its point (x, y, z) goes to o + x*u + y*v + z*n. For looking only: `collide` refuses
    mesh parts, so test collisions on extruded stand-ins."""
    assert material in get_args(Material), f"unknown material {material!r}"
    points = vertices(Path(stl).read_bytes())
    assert points, f"{stl}: no triangles"
    assert len(points) <= 3 * MAX_TRIANGLES, (f"{stl}: {len(points) // 3} triangles, the viewer takes {MAX_TRIANGLES}; "
                                              "export a coarser mesh")
    return {"num": num, "label": label, "shape": [], "mesh": [round(c, 2) for point in points for c in point],
            "o": list(o), "u": list(u), "v": list(v), "n": list(n), "color": color, "ex": list(ex), "t": 0, "noedge": False,
            "badge": badge, "material": material}


def write_html(path: str | Path, title: str, parts: Sequence[Part], legend: Sequence[Sequence[object]],
               cam_pos: Sequence[float], cam_target: Sequence[float], hide: Sequence[int] = (), hide_label: str = "Tampa",
               hide_on: bool = True) -> int:
    """legend rows: [num, name, sheet, where, how, tag]; tag in ok | solto | sem | estudo."""
    data = {"inst": parts, "legend": legend, "cam": {"pos": cam_pos, "target": cam_target},
            "hide": list(hide), "hideLabel": hide_label, "hideOn": hide_on}
    html = (ASSETS / "assembly3d_template.html").read_text()
    html = html.replace("__TITLE__", title).replace("__DATA__", json.dumps(data, ensure_ascii=False))
    Path(path).write_text(html)
    return len(html)
