"""Collision test between the 3D parts of an assembly (the dicts built by `assembly3d.part`), on a voxel grid.

    from collide import Collider
    check = Collider(spinning={"wheel"}, allowed=[{"wedge", "side plate"}])
    for (a, b), (mm3, indices) in check.collisions(parts).items():
        ...

A part's owner is its `group` key, or its `num` when it has none; parts of one owner never collide. Pass only solid parts
(no `noedge` art). Parts whose label is in `spinning` rotate: they fill their whole outline, holes included. `allowed` lists
label pairs that may interpenetrate (a wedge locked inside its pin). Overlaps below `min_volume` mm3 are ignored.
STL parts (`assembly3d.mesh`) are refused. Not covered: cables, clearances, assembly order
(`assembly_order`), strength; interferences smaller than a voxel can be missed.
Needs numpy and shapely >= 2.
"""
import json
from collections.abc import Iterable, Sequence
from functools import cache
from typing import TypedDict, cast

import numpy as np
import numpy.typing as npt
import shapely
from shapely.geometry import Polygon

VOXEL = 0.8                              # voxel side, mm (a third of a 2.4 mm sheet)
MIN_VOLUME = 6.0                         # shared mm3 from which it counts as a collision
Part = dict[str, object]
Vec = npt.NDArray[np.float64]
Voxels = frozenset[tuple[int, int, int]]


class Shape(TypedDict):
    ext: list[list[float]]
    holes: list[list[list[float]]]


def frame(p: Part) -> tuple[Vec, Vec, Vec, Vec, float]:
    """Origin, axes and thickness of a part."""
    o, u, v, n = (np.asarray(p[k], dtype=np.float64) for k in "ouvn")
    return o, u, v, n, float(cast(float, p["t"]))


def corners(p: Part) -> Vec:
    """World coordinates of the prism's vertices (bounding boxes, heights, sizes)."""
    o, u, v, n, t = frame(p)
    if "mesh" in p:                                          # STL part: its own points
        xyz = np.asarray(p["mesh"], dtype=np.float64).reshape(-1, 3)
        placed: Vec = o + xyz[:, :1] * u + xyz[:, 1:2] * v + xyz[:, 2:] * n
        return placed
    pts = np.asarray([pt for shape in cast(list[Shape], p["shape"]) for pt in shape["ext"]], dtype=np.float64)
    flat: Vec = o + pts[:, :1] * u + pts[:, 1:] * v
    return np.concatenate([flat, flat + t * n])


def inside(p: Part, points: Vec) -> npt.NDArray[np.bool_]:
    """Which world points (N x 3) lie in the material of the part."""
    o, u, v, n, t = frame(p)
    rel = points - o
    depth = rel @ n
    keep = (depth > 0) & (depth < t)
    a, b = (rel @ u)[keep], (rel @ v)[keep]
    hit = np.zeros(len(a), dtype=bool)
    for shape in cast(list[Shape], p["shape"]):
        hit |= shapely.contains_xy(Polygon(shape["ext"], shape["holes"]).buffer(-0.05), a, b)
    out = np.zeros(len(points), dtype=bool)
    out[keep] = hit
    return out


@cache
def _rasterize(geometry: str, voxel: float) -> Voxels:
    p: Part = json.loads(geometry)
    c = corners(p)
    lo, hi = np.floor(c.min(0) / voxel).astype(int), np.ceil(c.max(0) / voxel).astype(int)
    grid = np.stack(np.meshgrid(*(np.arange(a, b) for a, b in zip(lo, hi)), indexing="ij"), -1).reshape(-1, 3)
    grid = grid[inside(p, (grid + 0.5) * voxel)]
    return frozenset(map(tuple, grid.tolist()))


def owner(p: Part) -> str:
    return str(p.get("group", p["num"]))


class Collider:
    def __init__(self, spinning: Iterable[str] = (), allowed: Iterable[set[str]] = (), voxel: float = VOXEL,
                 min_volume: float = MIN_VOLUME) -> None:
        self.spinning = frozenset(spinning)
        self.allowed = tuple(frozenset(pair) for pair in allowed)
        self.voxel = voxel
        self.min_volume = min_volume

    def voxels(self, p: Part) -> Voxels:
        """Occupied voxels; cached by geometry, so rebuilding the same assembly many times stays cheap."""
        shapes = cast(list[Shape], p["shape"])
        if p["label"] in self.spinning:
            shapes = [Shape(ext=s["ext"], holes=[]) for s in shapes]
        geometry = {"shape": shapes, **{k: p[k] for k in ("o", "u", "v", "n", "t")}}
        return _rasterize(json.dumps(geometry, sort_keys=True), self.voxel)

    def centres(self, p: Part) -> Vec:
        """World coordinates (N x 3) of the centres of the part's voxels."""
        cells = np.asarray(sorted(self.voxels(p)), dtype=np.float64).reshape(-1, 3)
        return (cells + 0.5) * self.voxel

    def shared(self, a: Part, b: Part) -> float:
        """mm3 occupied by both parts; zero if their boxes do not even touch."""
        ca, cb = corners(a), corners(b)
        if np.any(np.minimum(ca.max(0), cb.max(0)) - np.maximum(ca.min(0), cb.min(0)) <= 0):
            return 0.0
        return len(self.voxels(a) & self.voxels(b)) * self.voxel**3

    def collisions(self, parts: Sequence[Part]) -> dict[tuple[str, str], tuple[float, set[int]]]:
        """{(owner, owner): (mm3, indices into `parts`)} for parts of different owners that occupy the same place."""
        meshes = sorted({str(p["label"]) for p in parts if "mesh" in p})
        if meshes:
            raise ValueError(f"no collision test for STL meshes ({', '.join(meshes)}): pass extruded stand-ins")
        found: dict[tuple[str, str], tuple[float, set[int]]] = {}
        for i, a in enumerate(parts):
            for j in range(i + 1, len(parts)):
                b = parts[j]
                if owner(a) == owner(b) or {a["label"], b["label"]} in self.allowed:
                    continue
                volume = self.shared(a, b)
                if volume >= self.min_volume:
                    first, second = sorted((owner(a), owner(b)))
                    total, who = found.get((first, second), (0.0, set()))
                    found[first, second] = (total + volume, who | {i, j})
        return found
