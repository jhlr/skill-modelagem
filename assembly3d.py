"""3D assembly viewer from the SAME shapely polygons that become the DXF.

Each part = one flat polygon (outline + holes, in its own face-up frame) placed in 3D by
an origin `o` and three axes (u, v, n); it is extruded `t` along n. Explode slider offset `ex`.
See SKILL.md "3D assembly viewer". Template: assembly3d_template.html (three.js r128 from CDN).
"""
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, cast, get_args

from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import LinearRing

HERE = Path(__file__).parent
Material = Literal["mdf", "acrylic", "printed", "bought"]


def _ring(ring: LinearRing) -> list[list[float]]:
    return [[round(x, 2), round(y, 2)] for x, y in list(ring.coords)[:-1]]


def shape_data(geom: BaseGeometry, simplify: float = 0.0) -> list[dict[str, list[object]]]:
    """shapely (Multi)Polygon -> [{'ext': [[x,y]..], 'holes': [[[x,y]..]..]}] (2 decimals)."""
    out: list[dict[str, list[object]]] = []
    for g in (geom.geoms if hasattr(geom, "geoms") else [geom]):
        if g.is_empty or not isinstance(g, Polygon):
            continue
        if simplify:
            g = cast(Polygon, g.simplify(simplify))
        out.append({"ext": list(_ring(g.exterior)), "holes": [_ring(i) for i in g.interiors]})
    return out


def part(num: int, label: str, geom: BaseGeometry, o: Sequence[float], u: Sequence[float], v: Sequence[float], n: Sequence[float],
         t: float, color: str, ex: Sequence[float] = (0, 0, 0), noedge: bool = False, simplify: float = 0.0, badge: bool = True,
         material: Material = "mdf") -> dict[str, object]:
    """o = 3D position of the polygon's (0,0); u,v = in-plane axes; n = extrusion direction; t = thickness (mm).
    Wall rule: put the OUTER face on the plane and extrude inward (n points into the box).
    badge=False hides the number sprite (extra pieces of one physical part, e.g. wheel rollers).
    material sets the look (matte MDF, see-through acrylic, glossy printed or bought plastic) and the "by material" colours."""
    assert material in get_args(Material), f"unknown material {material!r}"
    return {"num": num, "label": label, "shape": shape_data(geom, simplify), "o": list(o), "u": list(u),
            "v": list(v), "n": list(n), "color": color, "ex": list(ex), "t": t, "noedge": noedge, "badge": badge,
            "material": material}


def write_html(path: str | Path, title: str, parts: Sequence[dict[str, object]], legend: Sequence[Sequence[object]],
               cam_pos: Sequence[float], cam_target: Sequence[float], hide: Sequence[int] = (), hide_label: str = "Tampa",
               hide_on: bool = True) -> int:
    """legend rows: [num, name, sheet, where, how, tag]; tag in ok | solto | sem | estudo."""
    data = {"inst": parts, "legend": legend, "cam": {"pos": cam_pos, "target": cam_target},
            "hide": list(hide), "hideLabel": hide_label, "hideOn": hide_on}
    html = (HERE / "assembly3d_template.html").read_text()
    html = html.replace("__TITLE__", title).replace("__DATA__", json.dumps(data, ensure_ascii=False))
    Path(path).write_text(html)
    return len(html)
