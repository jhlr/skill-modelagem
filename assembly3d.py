"""3D assembly viewer from the SAME shapely polygons that become the DXF.

Each part = one flat polygon (outline + holes, in its own face-up frame) placed in 3D by
an origin `o` and three axes (u, v, n); it is extruded `t` along n. Explode slider offset `ex`.
See SKILL.md "3D assembly viewer". Template: assembly3d_template.html (three.js r128 from CDN).
"""
import json
from pathlib import Path
from typing import Literal, get_args

HERE = Path(__file__).parent
Material = Literal["mdf", "acrylic", "printed", "bought"]


def shape_data(geom, simplify=0.0):
    """shapely (Multi)Polygon -> [{'ext': [[x,y]..], 'holes': [[[x,y]..]..]}] (2 decimals)."""
    out = []
    for g in (geom.geoms if hasattr(geom, "geoms") else [geom]):
        if g.is_empty or g.geom_type != "Polygon":
            continue
        if simplify:
            g = g.simplify(simplify)
        r = lambda ring: [[round(x, 2), round(y, 2)] for x, y in list(ring.coords)[:-1]]
        out.append({"ext": r(g.exterior), "holes": [r(i) for i in g.interiors]})
    return out


def part(num, label, geom, o, u, v, n, t, color, ex=(0, 0, 0), noedge=False, simplify=0.0, badge=True,
         material: Material = "mdf"):
    """o = 3D position of the polygon's (0,0); u,v = in-plane axes; n = extrusion direction; t = thickness (mm).
    Wall rule: put the OUTER face on the plane and extrude inward (n points into the box).
    badge=False hides the number sprite (extra pieces of one physical part, e.g. wheel rollers).
    material sets the look (matte MDF, see-through acrylic, glossy printed or bought plastic) and the "by material" colours."""
    assert material in get_args(Material), f"unknown material {material!r}"
    return {"num": num, "label": label, "shape": shape_data(geom, simplify), "o": list(o), "u": list(u),
            "v": list(v), "n": list(n), "color": color, "ex": list(ex), "t": t, "noedge": noedge, "badge": badge,
            "material": material}


def write_html(path, title, parts, legend, cam_pos, cam_target, hide=(), hide_label="Tampa", hide_on=True):
    """legend rows: [num, name, sheet, where, how, tag]; tag in ok | solto | sem | estudo."""
    data = {"inst": parts, "legend": legend, "cam": {"pos": cam_pos, "target": cam_target},
            "hide": list(hide), "hideLabel": hide_label, "hideOn": hide_on}
    html = (HERE / "assembly3d_template.html").read_text()
    html = html.replace("__TITLE__", title).replace("__DATA__", json.dumps(data, ensure_ascii=False))
    Path(path).write_text(html)
    return len(html)
