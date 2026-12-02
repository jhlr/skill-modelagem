"""Joint audit: every tab, read from the final part outlines, against the window it enters, plus 3D
interference between the standing parts. Run it from the generator before any DXF is written (assert `not report.problems`),
so a failing model never becomes a DXF.

Model: one flat base (xy, z in [-t, 0]); every other part stands vertically on a plane normal to x or y.
Part polygons live in their own (u, z) frame; z < 0 is a bottom tab, u < 0 on a side-tab part is its side tab.
"""
from collections import Counter
from functools import partial
from itertools import combinations
from typing import NamedTuple, TypeVar

import numpy as np
import numpy.typing as npt
import shapely
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from dxf_preflight import TOL

MIN_OVERLAP = 0.05      # mm (or mm2) below which two touching parts do not count as crossing
Bounds = tuple[float, float, float, float]
Vec3 = tuple[float, float, float]
Coord = TypeVar("Coord", float, np.ndarray)


class Place(NamedTuple):
    axis: str            # "x" or "y": normal of the standing plane
    start: float         # the part occupies [start, start + t] along that axis
    origin: float        # world coordinate of local u = 0 along the plane
    sign: float = 1.0    # direction of local u in the world (+1 / -1)

    def world(self, u: Coord) -> Coord:
        return self.origin + self.sign * u

    def frame(self) -> tuple[Vec3, Vec3, Vec3, Vec3]:
        """3D origin and axes (o, u, v, n) of the standing part, for `assembly3d.part` and the collision test."""
        if self.axis == "y":
            return (self.origin, self.start, 0.0), (self.sign, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)
        return (self.start, self.origin, 0.0), (0.0, self.sign, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)


class Report(NamedTuple):
    problems: list[str]
    tabs: int
    windows: int


def _stand(place: Place, coords: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Local (u, z) points of a standing part -> (horizontal world coordinate, z)."""
    return np.column_stack([place.world(coords[:, 0]), coords[:, 1]])


def _pieces(g: BaseGeometry) -> list[BaseGeometry]:
    return [q for q in getattr(g, "geoms", [g]) if q.area > 0.3]


def _windows(poly: Polygon, t: float, win: float) -> list[Bounds]:
    """Rectangular holes with short side within t - 0.2 .. win + 0.2 (pipe holes and decoration are not windows)."""
    out: list[Bounds] = []
    for ring in poly.interiors:
        hole = Polygon(ring)
        x0, y0, x1, y1 = hole.bounds
        if hole.area >= 0.99 * (x1 - x0) * (y1 - y0) and t - 0.2 <= min(x1 - x0, y1 - y0) <= win + 0.2:
            out.append((x0, y0, x1, y1))
    return out


def _check_slack(label: str, along: float, across: float, allowed: tuple[float, ...], gap: float) -> list[str]:
    out: list[str] = []
    if not any(abs(along - a) <= TOL for a in allowed):
        out.append(f"{label}: slack along the tab is {along:.2f}, expected {' or '.join(f'{a:.2f}' for a in allowed)}")
    if abs(across - gap) > TOL:
        out.append(f"{label}: slack across the thickness is {across:.2f}, expected {gap:.2f}")
    return out


def _bottom_tabs(parts: dict[str, Polygon], placed: dict[str, Place], sides: dict[str, str], base: str,
                 windows: list[Bounds], used: Counter[int], t: float, win: float, slide: float) -> tuple[list[str], int]:
    problems: list[str] = []
    count = 0
    for name, place in placed.items():
        tabs = _pieces(parts[name].intersection(box(-1e4, -1e4, 1e4, -TOL)))
        if not tabs:
            problems.append(f"{name}: no bottom tab")
        for tab in tabs:
            count += 1
            u0, z0, u1, _ = tab.bounds
            lo, hi = sorted((place.world(u0), place.world(u1)))
            foot = (lo, place.start, hi, place.start + t) if place.axis == "y" else (place.start, lo, place.start + t, hi)
            hit = [i for i, w in enumerate(windows) if box(*w).buffer(1e-6).contains(box(*foot))]
            label = f"{name} tab at {[round(v, 1) for v in foot]} -> {base}"
            if len(hit) != 1:
                problems.append(f"{label}: no window under it")
                continue
            used[hit[0]] += 1
            wx0, wy0, wx1, wy1 = windows[hit[0]]
            along, across = (wx1 - wx0, wy1 - wy0) if place.axis == "y" else (wy1 - wy0, wx1 - wx0)
            allowed = (0.0, slide) if name in sides else (0.0,)     # side-tab parts slide in along the base slot
            problems += _check_slack(label, along - (hi - lo), across - t, allowed, win - t)
            if abs(-z0 - t) > TOL:
                problems.append(f"{label}: tab length {-z0:.2f}, base thickness {t}")
    return problems, count


def _side_tabs(parts: dict[str, Polygon], placed: dict[str, Place], sides: dict[str, str],
               windows: dict[str, list[Bounds]], used: dict[str, Counter[int]], t: float, win: float) -> tuple[list[str], int]:
    problems: list[str] = []
    count = 0
    for name, host in sides.items():
        place, target = placed[name], placed[host]
        tabs = _pieces(parts[name].intersection(box(-1e4, TOL, -TOL, 1e4)))
        if len(tabs) != 1:
            problems.append(f"{name}: expected one side tab, found {len(tabs)}")
            continue
        count += 1
        u0, z0, _, z1 = tabs[0].bounds
        if abs(place.world(0) - target.start) > TOL:
            problems.append(f"{name}: body does not touch the face of {host}")
        if not target.start - TOL <= place.world(u0) <= target.start + t + TOL:
            problems.append(f"{name}: side tab points away from {host}")
        hit: list[tuple[int, float, float, float]] = []
        for i, (a, wz0, b, wz1) in enumerate(windows[host]):
            lo, hi = sorted((target.world(a), target.world(b)))
            if lo - 1e-6 <= place.start and place.start + t <= hi + 1e-6 and wz0 - 1e-6 <= z0 and z1 <= wz1 + 1e-6:
                hit.append((i, hi - lo, wz1 - wz0, (lo + hi) / 2 - (place.start + t / 2)))
        if len(hit) != 1:
            problems.append(f"{name}: side tab has no window in {host}")
            continue
        i, width, height, off = hit[0]
        used[host][i] += 1
        label = f"{name} side tab -> {host}"
        problems += _check_slack(label, height - (z1 - z0), width - t, (0.0,), win - t)
        if abs(off) > TOL:
            problems.append(f"{label}: window is {off:.2f} off centre")
        if abs(-u0 - t) > TOL:
            problems.append(f"{label}: tab length {-u0:.2f}, panel thickness {t}")
    return problems, count


def _interference(parts: dict[str, Polygon], placed: dict[str, Place], base_poly: Polygon, t: float) -> list[str]:
    x_max, y_max = base_poly.bounds[2], base_poly.bounds[3]
    problems: list[str] = []
    world: dict[str, BaseGeometry] = {}     # (horizontal world coordinate, z), above the base only
    for name, p in placed.items():
        u0, _, u1, _ = parts[name].bounds
        lo, hi = sorted((p.world(u0), p.world(u1)))
        across = (p.start, p.start + t)
        (x0, x1), (y0, y1) = ((lo, hi), across) if p.axis == "y" else (across, (lo, hi))
        if x0 < -TOL or y0 < -TOL or x1 > x_max + TOL or y1 > y_max + TOL:
            problems.append(f"{name}: overhangs the base (x {x0:.1f}..{x1:.1f}, y {y0:.1f}..{y1:.1f})")
        moved = shapely.transform(parts[name], partial(_stand, p))
        world[name] = moved.intersection(box(-1e4, TOL, 1e4, 1e4))

    def heights(name: str, at: float) -> list[tuple[float, float]]:
        strip = world[name].intersection(box(at + TOL, -1, at + t - TOL, 1e4))
        return [(g.bounds[1], g.bounds[3]) for g in getattr(strip, "geoms", [strip]) if g.area > MIN_OVERLAP]

    for a, b in combinations(placed, 2):
        pa, pb = placed[a], placed[b]
        if pa.axis == pb.axis:
            if abs(pa.start - pb.start) < t - 1e-6 and world[a].intersection(world[b]).area > MIN_OVERLAP:
                problems.append(f"{a} and {b} overlap in the same plane")
            continue
        if any(min(i[1], j[1]) - max(i[0], j[0]) > MIN_OVERLAP for i in heights(a, pb.start) for j in heights(b, pa.start)):
            problems.append(f"{a} and {b} cross each other")
    return problems


def audit(parts: dict[str, Polygon], placed: dict[str, Place], sides: dict[str, str], *,
          t: float, win: float, slide: float, base: str = "B") -> Report:
    """parts: final outlines by name. placed: every non-base part. sides: {part with a side tab: host part}."""
    missing = set(parts) ^ (set(placed) | {base})
    if missing:
        return Report([f"parts without a placement (or the reverse): {sorted(missing)}"], 0, 0)
    windows = {n: _windows(parts[n], t, win) for n in (base, *dict.fromkeys(sides.values()))}
    windows |= {n: _windows(poly, t, win) for n, poly in parts.items() if n not in windows}
    used: dict[str, Counter[int]] = {n: Counter() for n in windows}
    bottom, n_bottom = _bottom_tabs(parts, placed, sides, base, windows[base], used[base], t, win, slide)
    side, n_side = _side_tabs(parts, placed, sides, windows, used, t, win)
    miscounted = [f"{n}: window {[round(v, 1) for v in w]} receives {used[n][i]} tabs, expected 1"
                  for n, found in windows.items() for i, w in enumerate(found) if used[n][i] != 1]
    problems = bottom + side + miscounted + _interference(parts, placed, parts[base], t)
    return Report(problems, n_bottom + n_side, sum(len(w) for w in windows.values()))
