"""Shared helpers for laser-MDF DXF generators (single source of truth).

Import from a project script with:
    import sys; sys.path.insert(0, str(__import__("pathlib").Path.home() / ".claude/skills/modelagem/scripts"))
    from laserlib import *

Conventions (see laser.md): layers CUT (red) and ENGRAVE (blue) only; every drawn
line becomes a LINE_W-wide solid stroke on ENGRAVE; text becomes glyph outlines.
Needs: ezdxf shapely matplotlib (create a venv, they are not global).
"""
import math
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import combinations
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict, cast, overload

import numpy as np
import rectpack
from ezdxf.document import Drawing
from ezdxf import units
from ezdxf.filemanagement import new, readfile
from ezdxf.layouts.layout import Modelspace
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import LinearRing
from shapely.ops import unary_union

from dxf_preflight import Sheet, check_doc

T = 2.4                       # MDF thickness, ALWAYS 2.4 (unless a source file imposes its own)
STOCK = 2.3                   # MDF as measured: tabs are this long, windows are drawn WIN wide
WIN = 2.4                     # drawn window / slot width for stock measured 2.3: 2.4 fits better
SHEET_W, SHEET_H = 280.0, 200.0   # real stock is 20x28 cm (corrected 2026-11-19; was 300)
MARGIN, GAP = 5.0, 5.0
SHEET = Sheet(SHEET_W, SHEET_H, MARGIN)
CUT_COLOR, ENGRAVE_COLOR = 1, 5   # ACI red / blue, set on every entity (AutoLaser/RDWorks-style software maps by entity color)


def set_entity_colors(cut: int, engrave: int) -> None:
    """Override the ACI colors of CUT / ENGRAVE (layers and entities). AutoLaser reads the DXF with red and blue
    swapped (CUT shows blue, ENGRAVE red), so for it use set_entity_colors(cut=5, engrave=1)."""
    global CUT_COLOR, ENGRAVE_COLOR
    CUT_COLOR, ENGRAVE_COLOR = cut, engrave


LINE_W = 0.4                  # drawn lines -> 0.4 mm solid strokes on ENGRAVE (the laser cuts green/open lines)
FONT = "/System/Library/Fonts/Avenir Next.ttc"


XY = tuple[float, float]


def rect(x0: float, y0: float, x1: float, y1: float) -> list[XY]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def flat(polys: Iterable[BaseGeometry]) -> list[Polygon]:
    """The polygons of a list of (Multi)Polygons."""
    out: list[Polygon] = []
    for g in polys:
        out.extend(cast("list[Polygon]", list(g.geoms) if hasattr(g, "geoms") else [g]))
    return out


def text_poly(txt: str, cap_h: float, x: float, y: float) -> BaseGeometry:
    """Glyph outlines (even-odd) as a shapely geometry; baseline-left at (x, y)."""
    fp = FontProperties(fname=FONT) if Path(FONT).exists() else FontProperties(family="DejaVu Sans", weight="bold")
    cap = TextPath((0, 0), "H", size=100, prop=fp).get_extents().height
    tp = TextPath((0, 0), txt, size=100, prop=fp)
    poly: BaseGeometry | None = None
    for ring in tp.to_polygons(closed_only=True):
        p = Polygon(np.asarray(ring, dtype=np.float64)).buffer(0)
        poly = p if poly is None else poly.symmetric_difference(p)
    if poly is None:                                      # no glyph outline (blank text)
        return Polygon()
    poly = affinity.scale(poly, cap_h / cap, cap_h / cap, origin=(0, 0))
    return affinity.translate(poly, x, y)


def stroke(points: Sequence[XY], closed: bool = False) -> BaseGeometry:
    """Polyline -> solid LINE_W-wide polygon."""
    pts = list(points) + ([points[0]] if closed else [])
    return LineString(pts).buffer(LINE_W / 2, cap_style="flat", join_style="mitre")


def ellipse(cx: float, cy: float, a: float, b: float, ang: float = 0.0) -> Polygon:
    """Filled ellipse, semi-axes a/b, rotated `ang` degrees about its centre."""
    e = affinity.scale(Point(0, 0).buffer(1, 40), a, b)
    return affinity.translate(affinity.rotate(e, ang, origin=(0, 0)), cx, cy)


def ring_stroke(cx: float, cy: float, r: float) -> BaseGeometry:
    return Point(cx, cy).buffer(r + LINE_W / 2, 48).difference(Point(cx, cy).buffer(r - LINE_W / 2, 48))


def new_doc() -> Drawing:
    doc = new("R2010")
    doc.units = units.MM
    doc.layers.add("CUT", color=CUT_COLOR)
    doc.layers.add("ENGRAVE", color=ENGRAVE_COLOR)
    doc.layers.add("FOLHA_20x30_REF", color=8).off()
    return doc


def ref_outline(msp: Modelspace) -> None:
    msp.add_lwpolyline(rect(0, 0, SHEET_W, SHEET_H), close=True,
                       dxfattribs={"layer": "FOLHA_20x30_REF"})


def emit_engrave(msp: Modelspace, geom: BaseGeometry | None, dx: float = 0.0, dy: float = 0.0) -> None:
    """Filled area on ENGRAVE for every polygon of geom: a closed LWPOLYLINE per ring (outer and holes) plus one solid HATCH.
    Some laser software (AutoLaser) ignores a HATCH without its boundary polylines, so both are written, same color."""
    if geom is None:
        return
    for g in flat([geom]):
        hatch = msp.add_hatch(color=ENGRAVE_COLOR, dxfattribs={"layer": "ENGRAVE"})   # explicit blue: laser software maps by entity color, not layer
        for rg in [g.exterior, *g.interiors]:
            pts = [(x + dx, y + dy) for x, y in list(rg.coords)[:-1]]
            hatch.paths.add_polyline_path(pts, is_closed=True)
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "ENGRAVE", "color": ENGRAVE_COLOR})


def render_dxf(path: Path, out_dir: Path, sheet_ref: bool = True) -> None:
    """Render a DXF to PNG (white background, dashed SHEET_W x SHEET_H outline)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
    from ezdxf.addons.drawing.frontend import Frontend
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.properties import RenderContext

    doc = readfile(path)
    fig = plt.figure(figsize=(12, 8), facecolor="white")
    ax = fig.add_axes((0.02, 0.02, 0.96, 0.96))
    ax.set_facecolor("white")
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(doc.modelspace())
    if sheet_ref:
        ax.plot([0, SHEET_W, SHEET_W, 0, 0], [0, 0, SHEET_H, SHEET_H, 0], "--", color="gray", lw=0.8)
    ax.set_aspect("equal")
    out_dir.mkdir(exist_ok=True)
    fig.savefig(out_dir / (Path(path).stem + ".png"), dpi=110, facecolor="white")
    plt.close(fig)


def _refuse(checked: dict[str, list[str]]) -> None:
    """Stop before any file is written if the pre-flight found something."""
    found = [f"{name}: {problem}" for name, problems in checked.items() for problem in problems]
    if found:
        raise ValueError("DXF pre-flight failed:\n  " + "\n  ".join(found))


def make_coupon(path: Path, center: float = T, steps: int = 13, step: float = 0.05) -> None:
    """Fit coupon card: `steps` windows 14 mm long, heights center +/- 0.30 in `step` mm,
    engraved value labels, the design value boxed. Cut it first with a scrap of the same MDF."""
    doc = new_doc()
    msp = doc.modelspace()
    vals = [round(center - step * (steps // 2) + step * i, 2) for i in range(steps)]
    pitch, cw = 6.5, 46.0
    ch = pitch * len(vals) + 6
    m = MARGIN
    msp.add_lwpolyline(rect(m, m, m + cw, m + ch), close=True, dxfattribs={"layer": "CUT", "color": CUT_COLOR})
    for i, v in enumerate(vals):
        cy = m + ch - 3 - pitch * (i + 0.5)
        msp.add_lwpolyline(rect(m + 26, cy - v / 2, m + 40, cy + v / 2), close=True, dxfattribs={"layer": "CUT", "color": CUT_COLOR})
        emit_engrave(msp, text_poly(f"{v:.2f}", 2.6, m + 6, cy - 1.3))
        if abs(v - center) < 1e-9:
            emit_engrave(msp, stroke(rect(m + 3, cy - 3.0, m + 43, cy + 3.0), closed=True))
    _refuse({Path(path).name: check_doc(doc, SHEET)})
    doc.saveas(path)


# ---------------------------------------------------------------- nesting (added 2026-11-19)
PACK_SCALE = 10                   # rectpack works in integers: tenths of a mm
REGION_INSET = 1.0                # kept inside a measured free area: the tape measure is not exact
ALGOS = (rectpack.MaxRectsBssf, rectpack.MaxRectsBaf, rectpack.MaxRectsBl)
Region = tuple[float, float, float, float]      # free rectangle of a leftover sheet: x0, y0, x1, y1 from its bottom-left


def grid_positions(bounds: Region, width: float, height: float, step: float) -> Iterator[tuple[float, float]]:
    """Lower-left corners for a `width` x `height` item inside `bounds`, bottom row first, left to right."""
    x0, y0, x1, y1 = bounds
    y = y0
    while y + height <= y1:
        x = x0
        while x + width <= x1:
            yield x, y
            x += step
        y += step


def first_fit(item: BaseGeometry, positions: Iterable[tuple[float, float]], fits: Callable[[BaseGeometry], bool]) -> BaseGeometry | None:
    """Copy of `item` moved so its lower-left bound sits at the first position where `fits(copy)` is true; None if none does."""
    left, bottom, _, _ = item.bounds
    for x, y in positions:
        moved = affinity.translate(item, x - left, y - bottom)
        if fits(moved):
            return moved
    return None


def place_label(poly: Polygon, txt: str, cap: float = 2.6, avoid: BaseGeometry | None = None) -> BaseGeometry | None:
    """Engrave-label geometry placed inside `poly` (>= 2 mm from its edge, >= 1.5 mm from `avoid`). None if no room."""
    from shapely.prepared import prep
    t0 = text_poly(txt, cap, 0, 0)
    if t0.is_empty:
        return None
    tx0, ty0, tx1, ty1 = t0.bounds
    free: BaseGeometry = poly.buffer(-2.0)
    if avoid is not None and not avoid.is_empty:
        free = free.difference(avoid.buffer(1.5))
    if free.is_empty:
        return None
    step = 2.0 if poly.area < 8000 else 5.0
    return first_fit(t0, grid_positions(poly.bounds, tx1 - tx0, ty1 - ty0, step), prep(free).contains)


NestPart = (tuple[str, BaseGeometry, Sequence[LineString]]
            | tuple[str, BaseGeometry, Sequence[LineString], BaseGeometry | None])


class _Item(TypedDict):
    name: str
    poly: Polygon
    lines: list[LineString]
    art: BaseGeometry | None
    w: float
    h: float


class _Placement(NamedTuple):
    item: _Item
    rot: bool
    x: float
    y: float


class _Sheet(NamedTuple):
    path: Path
    doc: Drawing
    engraved: list[BaseGeometry]
    outlines: list[Polygon]
    spots: list[_Placement]


@overload
def nest_and_write(parts: Sequence[NestPart], out_dir: Path | str, first_index: int = 2, stem: str = "folha",
                   max_sheets: int = 12, gap: float = 4.0, label: bool = True, dry: Literal[False] = False,
                   sheet_label: bool = True, caption: str = "", raster_art: bool = False,
                   blank: Sequence[str] = (), free: Sequence[Region] | None = None) -> dict[str, list[str]]: ...
@overload
def nest_and_write(parts: Sequence[NestPart], out_dir: Path | str, first_index: int = 2, stem: str = "folha",
                   max_sheets: int = 12, gap: float = 4.0, label: bool = True, *, dry: Literal[True],
                   sheet_label: bool = True, caption: str = "", raster_art: bool = False,
                   blank: Sequence[str] = (), free: Sequence[Region] | None = None) -> int: ...
def nest_and_write(parts: Sequence[NestPart], out_dir: Path | str, first_index: int = 2, stem: str = "folha",
                   max_sheets: int = 12, gap: float = 4.0, label: bool = True, dry: bool = False,
                   sheet_label: bool = True, caption: str = "", raster_art: bool = False,
                   blank: Sequence[str] = (), free: Sequence[Region] | None = None) -> dict[str, list[str]] | int:
    """parts = [(name, polygon, [LineString..], art_or_None)] (each polygon ONE valid Polygon, own frame).
    Packs on SHEET_W x SHEET_H sheets (5 mm margin, rotation allowed), writes NN_stem_K.dxf (CUT = polygon rings + lines,
    ENGRAVE = filled art + id label) and previews/*.png. Returns {file name: [part names]}.
    raster_art=True: previews still show the art, but the DXF is CUT only and the engraving goes to
    NN_stem_K_raster.png (whole sheet, 254 dpi) plus NN_stem_K_k40.svg (engrave + cut registered).
    Parts named in `blank` get no id label, and their sheet gets no FOLHA label (visible art faces).
    free=[(x0, y0, x1, y1), ..]: use ONE leftover sheet, packing only inside these free rectangles (measured from its
    bottom-left corner, non-overlapping); one DXF, no FOLHA label.
    Every sheet passes `dxf_preflight.check_doc` before the first file is written.
    Raises ValueError if parts do not fit `max_sheets` or a sheet fails the pre-flight; dry=True only returns the number of sheets used (no files)."""
    out_dir = Path(out_dir)
    items: list[_Item] = []
    for p in parts:
        name, raw, raw_lines = p[0], p[1], list(p[2])
        raw_art = p[3] if len(p) > 3 else None
        assert isinstance(raw, Polygon) and raw.is_valid, f"{name}: {raw.geom_type} (floating piece or invalid)"
        every: list[BaseGeometry] = [raw, *raw_lines]
        minx, miny = min(g.bounds[0] for g in every), min(g.bounds[1] for g in every)
        poly = affinity.translate(raw, -minx, -miny)
        lines = [affinity.translate(line, -minx, -miny) for line in raw_lines]
        art = affinity.translate(raw_art, -minx, -miny) if raw_art is not None and not raw_art.is_empty else None
        moved: list[BaseGeometry] = [poly, *lines]
        items.append(_Item(name=name, poly=poly, lines=lines, art=art,
                           w=max(g.bounds[2] for g in moved), h=max(g.bounds[3] for g in moved)))
    placed: dict[int, list[_Placement]] = {}
    if free is not None:
        placed[0] = _pack_free(items, free, gap)
        sheet_label = False
    else:
        usable = (SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN)
        every_item = dict(enumerate(items))
        # no single heuristic wins always: keep the packing that places most parts on fewest sheets (ties -> BSSF)
        found = min((_pack(algo, every_item, usable, max_sheets, gap, (MARGIN, MARGIN)) for algo in ALGOS),
                    key=lambda spots: (-len(spots), len({sheet for sheet, _, _ in spots})))
        if len(found) != len(items):
            raise ValueError(f"parts do not fit {max_sheets} sheets")
        for sheet, _, spot in found:
            placed.setdefault(sheet, []).append(spot)
    if dry:
        return len(placed)

    sheets: list[_Sheet] = []
    for n, b in enumerate(sorted(placed), first_index):
        path = out_dir / f"{n:02d}_{stem}_{n - first_index + 1}.dxf"
        doc = new_doc()
        msp = doc.modelspace()
        ref_outline(msp)
        engraved: list[BaseGeometry] = []

        def engrave(g: BaseGeometry | None) -> None:
            if g is not None:
                engraved.append(g)
                emit_engrave(msp, g)

        outlines: list[Polygon] = []
        for spot in placed[b]:
            outlines += _cut(msp, spot)
            it = spot.item
            if it["art"] is not None:
                engrave(_put(it["art"], spot))
            if label and it["name"] not in blank:
                lab = place_label(it["poly"], it["name"], avoid=it["art"])
                if lab is not None:
                    engrave(_put(lab, spot))
        if sheet_label and not any(spot.item["name"] in blank for spot in placed[b]):
            engrave(_sheet_label([_put(spot.item["poly"], spot) for spot in placed[b]],
                                 f"FOLHA {n - first_index + 1}/{len(placed)}" + (f" {caption}" if caption else ""),
                                 engraved=list(engraved)))
        sheets.append(_Sheet(path, doc, engraved, outlines, placed[b]))

    _refuse({sheet.path.name: check_doc(sheet.doc, SHEET) for sheet in sheets})
    out_dir.mkdir(exist_ok=True)
    index: dict[str, list[str]] = {}
    for path, doc, engraved, outlines, spots in sheets:
        doc.saveas(path)
        render_dxf(path, out_dir / "previews")
        if raster_art and engraved:
            art_all = unary_union(engraved)
            msp = doc.modelspace()
            msp.delete_all_entities()
            ref_outline(msp)
            for spot in spots:
                _cut(msp, spot)
            doc.saveas(path)
            raster(art_all, box(0, 0, SHEET_W, SHEET_H), path.with_name(path.stem + "_raster.png"))
            write_k40_svg(path.with_name(path.stem + "_k40.svg"), art_all, outlines)
        index[path.name] = [spot.item["name"] for spot in spots]
    return index


def _pack(algo: type[rectpack.MaxRects], items: dict[int, _Item], size: XY, bins: int, gap: float,
          origin: XY) -> list[tuple[int, int, _Placement]]:
    """One heuristic over `bins` areas of `size`: (bin, item id, placement) of every part that found room."""
    pk = rectpack.newPacker(mode=rectpack.PackingMode.Offline, rotation=True, pack_algo=algo,
                            sort_algo=rectpack.SORT_AREA)
    for _ in range(bins):
        pk.add_bin(int((size[0] + gap) * PACK_SCALE), int((size[1] + gap) * PACK_SCALE))
    for i, it in items.items():
        pk.add_rect(int(round((it["w"] + gap) * PACK_SCALE)), int(round((it["h"] + gap) * PACK_SCALE)), rid=i)
    pk.pack()
    out: list[tuple[int, int, _Placement]] = []
    for b, x, y, w, h, rid in pk.rect_list():
        it = items[rid]
        upright = int(round((it["w"] + gap) * PACK_SCALE))
        rot = w != upright and h == upright
        out.append((b, rid, _Placement(it, rot, origin[0] + x / PACK_SCALE, origin[1] + y / PACK_SCALE)))
    return out


def _pack_free(items: Sequence[_Item], free: Sequence[Region], gap: float) -> list[_Placement]:
    """Fill the free rectangles of a leftover sheet, largest first; raises ValueError naming what is left over."""
    for a, b in combinations(free, 2):
        if box(*a).intersection(box(*b)).area > 0:
            raise ValueError(f"free areas overlap: {a} and {b}")
    left = dict(enumerate(items))
    spots: list[_Placement] = []
    for x0, y0, x1, y1 in sorted(free, key=lambda r: -(r[2] - r[0]) * (r[3] - r[1])):
        low = (max(x0 + REGION_INSET, MARGIN), max(y0 + REGION_INSET, MARGIN))
        size = (min(x1 - REGION_INSET, SHEET_W - MARGIN) - low[0], min(y1 - REGION_INSET, SHEET_H - MARGIN) - low[1])
        if not left or min(size) <= 0:
            continue
        best = max((_pack(algo, left, size, 1, gap, low) for algo in ALGOS),
                   key=lambda found: sum(spot.item["w"] * spot.item["h"] for _, _, spot in found))
        for _, rid, spot in best:
            spots.append(spot)
            del left[rid]
    if left:
        raise ValueError(f"parts do not fit the free areas: {', '.join(it['name'] for it in left.values())}")
    return spots


def _put(g: BaseGeometry, spot: _Placement) -> BaseGeometry:
    """Geometry from a part's own frame to its place on the sheet."""
    if spot.rot:
        g = affinity.rotate(g, 90, origin=(0, 0))
    return affinity.translate(g, spot.x + (spot.item["h"] if spot.rot else 0), spot.y)


def _cut(msp: Modelspace, spot: _Placement) -> list[Polygon]:
    """Draw a placed part on CUT (outline, holes, extra lines); returns its placed polygons."""
    outlines = flat([_put(spot.item["poly"], spot)])
    for g in outlines:
        for rg in [g.exterior, *g.interiors]:
            msp.add_lwpolyline(list(rg.coords)[:-1], close=True, dxfattribs={"layer": "CUT", "color": CUT_COLOR})
    for line in spot.item["lines"]:
        msp.add_lwpolyline(list(cast(LineString, _put(line, spot)).coords), dxfattribs={"layer": "CUT", "color": CUT_COLOR})
    return outlines


def _sheet_label(polys: Sequence[BaseGeometry], text: str, engraved: Sequence[BaseGeometry] = ()) -> BaseGeometry | None:
    """Geometry of `text` (cap 6 mm, else 4) in free sheet area >= 3 mm from every part. If the sheet is full, fall back
    to the free interior of a part (>= 3 mm from its holes, edges and existing engraving); warn if there is no room."""
    from shapely.prepared import prep
    busy = prep(unary_union([Polygon(g.exterior) for g in flat(polys)]).buffer(3.0))   # filled outlines: never label inside a part's own cut-outs
    inside: BaseGeometry = unary_union(flat(polys)).buffer(-3.0)             # parts minus their holes, inset 3 mm
    if engraved:
        inside = inside.difference(unary_union(list(engraved)).buffer(3.0))
    pin = prep(inside)
    sheet_area: Region = (MARGIN, MARGIN, SHEET_W - MARGIN, SHEET_H - MARGIN)
    for in_free_area in (True, False):      # first the free sheet, then the interior of a part
        for cap in (6.0, 4.0):
            label = text_poly(text, cap, 0, 0)
            left, bottom, right, top = label.bounds
            fits = (lambda g: not busy.intersects(g.envelope)) if in_free_area else pin.contains
            found = first_fit(label, grid_positions(sheet_area, right - left, top - bottom, 3.0), fits)
            if found is not None:
                return found
    print(f"WARNING: no free area for the sheet label '{text}'")
    return None


# ---------------------------------------------------------------- windows (added 2026-11-19)


def widen_windows(poly: Polygon, t: float, win: float = WIN, tol: float = 0.02) -> Polygon:
    """Rectangular holes whose short side is `t` (+-tol) grow to `win` about their centre, along the short side.
    Round holes, long cut-outs and oblique slots (short side != t) are left alone. Returns one Polygon."""
    new_holes: list[list[tuple[float, ...]]] = []
    for ring in poly.interiors:
        h = Polygon(ring)
        r = cast(Polygon, h.minimum_rotated_rectangle)
        pts = list(r.exterior.coords)[:4]
        e1 = ((pts[1][0] - pts[0][0]), (pts[1][1] - pts[0][1]))
        e2 = ((pts[2][0] - pts[1][0]), (pts[2][1] - pts[1][1]))
        l1, l2 = (e1[0] ** 2 + e1[1] ** 2) ** 0.5, (e2[0] ** 2 + e2[1] ** 2) ** 0.5
        short, short_dir = (l1, e1) if l1 <= l2 else (l2, e2)
        if abs(h.area - r.area) <= 0.01 * r.area and abs(short - t) <= tol and short != win:
            ang = math.degrees(math.atan2(short_dir[1], short_dir[0]))
            c = r.centroid
            g = affinity.rotate(h, -ang, origin=(c.x, c.y))
            g = affinity.scale(g, xfact=win / short, yfact=1.0, origin=(c.x, c.y))
            h = affinity.rotate(g, ang, origin=(c.x, c.y))
        new_holes.append(list(h.exterior.coords[:-1]))
    return Polygon(poly.exterior, new_holes)


# ---------------------------------------------------------------- raster engraving (added 2026-11-21)
def raster(art: BaseGeometry, outline: BaseGeometry, path: Path | str, dpi: int = 254, ss: int = 4) -> tuple[int, int]:
    """1-bit PNG of the art (black = burn), cropped to the outline bbox so the image registers with the
    CUT outline in the laser software. PIL ss-x supersample, LANCZOS, threshold 128, dpi metadata.
    Use for plaques, keychains, medals: any filled art/text. Raster first, cut last."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = outline.bounds
    s = dpi / 25.4 * ss
    W, H = round((x1 - x0) * s), round((y1 - y0) * s)
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)

    def pt(ring: LinearRing) -> list[XY]:
        return [((x - x0) * s, (y1 - y) * s) for x, y in ring.coords]

    for g in sorted(flat([art]), key=lambda g: -g.area):
        d.polygon(pt(g.exterior), fill=0)
        for hole in g.interiors:
            d.polygon(pt(hole), fill=255)
    img = img.resize((W // ss, H // ss), Image.Resampling.LANCZOS).point(lambda v: 0 if v < 128 else 255, mode="1")
    img.save(path, dpi=(dpi, dpi))
    return img.size


def write_k40_svg(path: Path | str, art: BaseGeometry, cut_geoms: Sequence[BaseGeometry], w: float = SHEET_W,
                  h: float = SHEET_H) -> None:
    """K40Whisperer-style SVG: group GRAVAR_RASTER = black evenodd fill of the art,
    group CORTE = red 0.1 mm strokes of the outlines. Y is flipped (SVG origin top-left). """
    def d(geom: BaseGeometry) -> str:
        out: list[str] = []
        for g in flat([geom]):
            for rg in [g.exterior, *g.interiors]:
                pts = list(rg.coords)[:-1]
                out.append("M " + " L ".join(f"{x:.3f},{h - y:.3f}" for x, y in pts) + " Z")
        return " ".join(out)
    cut = " ".join(f'<path d="{d(g)}" fill="none" stroke="#ff0000" stroke-width="0.1"/>' for g in cut_geoms)
    Path(path).write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
        f'viewBox="0 0 {w} {h}">\n<g id="GRAVAR_RASTER"><path d="{d(art)}" fill="#000000" fill-rule="evenodd" stroke="none"/></g>\n'
        f'<g id="CORTE">{cut}</g>\n</svg>\n')
