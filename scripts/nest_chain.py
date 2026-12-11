"""Nesting of ONE repeated piece by its real shape (zig-zag chain + first-fit fill), for pieces that interlock:
wings, V shapes, anything the bounding-box packer of `laserlib.nest_and_write` wastes (it packs boxes, so the
interlocking space is lost; 14 one-hand book holders of 107x33 mm fit a 20x28 sheet this way, 2026-12-09).

    from nest_chain import nest_chain
    placed = nest_chain(cut, art, sheet_w=280, sheet_h=200, margin=5, gap=4)   # [(cut, art), ...] in sheet mm

`cut` is the piece outline (one Polygon, mm, y up), `art` its engraving (any geometry, same frame). Each copy comes
back moved/rotated onto the sheet; write them with the usual CUT / raster code. Slow on purpose (~90 s for a 107x33 mm
piece on 280x200: every setup is packed for real); `fast=True` skips the fine fill pass and the lateral-offset search
(~10 s, usually 1-2 pieces fewer).

How it works:
1. Two copies, one rotated 180 degrees, interlock when the second sits `off` mm to the side and is pushed along the
   chain axis until the first free spot. Repeating A, B, A, B... gives a zig-zag chain with a pitch far below the box size.
2. Chains tried: vertical (0/180 degrees) and horizontal (90/270, both start orders), several lateral offsets `off`.
3. The leftover sheet is filled first-fit (0/90/180/270 degrees), scanning bottom to top, each copy then slid down/left
   until it touches. The setup that yields most pieces wins and gets a finer fill pass.
The gap is kept by buffering each piece by gap/2: two buffers that touch = `gap` mm between the cuts.
Geometry only: run `dxf_preflight.py` on the DXF you write from the result.
"""
from collections.abc import Iterable

from shapely import affinity
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

Placed = tuple[Polygon, BaseGeometry]

ROTS = (0.0, 90.0, 180.0, 270.0)
OFFSETS = tuple(float(o) for o in range(60, 96, 8))   # lateral offsets of the chain tried, mm
STEP = 2.0            # mm, free-spot scan step; the winner is rescanned at STEP / 2
SLIDE_STEP = 0.1      # mm, how far a copy slides toward the margins until it touches
ADVANCE_STEP = 0.25   # mm, chain advance step


def normalized(cut: Polygon, art: BaseGeometry, rot: float) -> Placed:
    """Rotate (cut, art) `rot` degrees about the outline centre and move the outline's lower-left corner to (0, 0)."""
    c = cut.centroid
    g = affinity.rotate(cut, rot, origin=c)
    a = affinity.rotate(art, rot, origin=c)
    x0, y0 = g.bounds[:2]
    moved = affinity.translate(g, -x0, -y0)
    assert isinstance(moved, Polygon)
    return moved, affinity.translate(a, -x0, -y0)


def nest_chain(cut: Polygon, art: BaseGeometry, sheet_w: float, sheet_h: float, margin: float = 5.0,
               gap: float = 4.0, offsets: Iterable[float] = OFFSETS, fast: bool = False) -> list[Placed]:
    variants = {r: normalized(cut, art, r) for r in ROTS}
    halos = {r: v[0].buffer(gap / 2) for r, v in variants.items()}

    def pack(axis: str, ra: float, rb: float, off: float, fine: bool) -> list[Placed]:
        placed: list[Polygon] = []
        result: list[Placed] = []

        def put(r: float, x: float, y: float) -> None:
            placed.append(affinity.translate(halos[r], x, y))
            result.append((affinity.translate(variants[r][0], x, y), affinity.translate(variants[r][1], x, y)))

        def free(r: float, x: float, y: float) -> bool:
            hx0, hy0, hx1, hy1 = halos[r].bounds
            near = [p for p in placed if not (x + hx1 < p.bounds[0] or p.bounds[2] < x + hx0
                                              or y + hy1 < p.bounds[1] or p.bounds[3] < y + hy0)]
            if not near:
                return True
            h = affinity.translate(halos[r], x, y)
            return not any(h.intersects(p) for p in near)

        def slide(r: float, x: float, y: float) -> tuple[float, float]:
            moved = True
            while moved:
                moved = False
                if y - SLIDE_STEP >= margin and free(r, x, y - SLIDE_STEP):
                    y, moved = y - SLIDE_STEP, True
                if x - SLIDE_STEP >= margin and free(r, x - SLIDE_STEP, y):
                    x, moved = x - SLIDE_STEP, True
            return x, y

        # chain: A (ra) `off` to the side, B (rb) against the margin, each advancing along `axis` to the first free spot
        adv, k = margin, 0
        while True:
            r, lat = (ra, margin + off) if k % 2 == 0 else (rb, margin)
            vw, vh = variants[r][0].bounds[2:]
            along, across, span, side = (vh, vw, sheet_h, sheet_w) if axis == "y" else (vw, vh, sheet_w, sheet_h)
            if lat + across > side - margin:
                break
            while adv + along <= span - margin and not free(r, *((lat, adv) if axis == "y" else (adv, lat))):
                adv += ADVANCE_STEP
            if adv + along > span - margin:
                break
            put(r, *((lat, adv) if axis == "y" else (adv, lat)))
            k += 1

        for step in ((STEP, STEP / 2) if fine else (STEP,)):
            while True:
                spot: tuple[float, float, float] | None = None
                yy = margin
                while spot is None and yy <= sheet_h - margin:
                    xx = margin
                    while spot is None and xx <= sheet_w - margin:
                        for r in ROTS:
                            vw, vh = variants[r][0].bounds[2:]
                            if xx + vw <= sheet_w - margin and yy + vh <= sheet_h - margin and free(r, xx, yy):
                                spot = (r, xx, yy)
                                break
                        xx += step
                    yy += step
                if spot is None:
                    break
                r, xx, yy = spot
                put(r, *slide(r, xx, yy))
        return result

    chains = (("y", 0.0, 180.0), ("x", 90.0, 270.0), ("x", 270.0, 90.0))
    setups = [(axis, ra, rb, off) for axis, ra, rb in chains for off in (list(offsets)[:1] if fast else offsets)]
    axis, ra, rb, off = max(setups, key=lambda s: len(pack(s[0], s[1], s[2], s[3], fine=False)))
    return pack(axis, ra, rb, off, fine=not fast)
