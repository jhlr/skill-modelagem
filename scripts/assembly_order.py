"""Assembly order: can every part really travel to its place past what is already mounted?

    from assembly_order import Move, order_problems
    moves = [Move((1,)), Move((2,), ((0, 0, 20),)), Move((3,), ((0, -3, 20), (0, -3, 0)))]   # drop, then slide
    problems = order_problems(parts, moves)

`parts` are the dicts of `assembly3d.part`, in their FINAL positions. A move carries the parts with those numbers
together, along straight segments through `path`: offsets from the final position, farthest first, the final (0, 0, 0)
implied. The first segment is extended backwards until the moving parts are clear of everything mounted, so a path cannot
start already inside a window. `allowed` has the meaning it has in `collide.Collider`.
Not covered: rotating or tilting a part in, flexing, hand and tool access, parts falling before the next one holds them,
cables; interferences smaller than a voxel can be missed.
"""
from collections.abc import Iterable, Sequence
from typing import NamedTuple, cast

import numpy as np

from collide import Collider, Part, Vec, corners, inside, owner

Offset = tuple[float, float, float]
TOL = 1e-6


class Move(NamedTuple):
    parts: tuple[int, ...]                 # part numbers that travel together
    path: tuple[Offset, ...] = ()          # empty only when nothing is mounted yet


def number_problems(parts: Sequence[Part], moves: Sequence[Move]) -> list[str]:
    """Every part number is mounted by exactly one move."""
    numbers = {cast(int, p["num"]) for p in parts}
    used = [n for move in moves for n in move.parts]
    out = [f"part {n} is never mounted" for n in sorted(numbers - set(used))]
    out += [f"part {n} is mounted twice" for n in sorted({n for n in used if used.count(n) > 1})]
    return out + [f"a move uses part {n}, which does not exist" for n in sorted(set(used) - numbers)]


def _run_in(points: list[Vec], moving: Vec, mounted: Vec) -> list[Vec]:
    """`points` preceded by the position, back along the first segment, where the moving box leaves the mounted one."""
    direction = points[0] - points[1]
    low, high = moving.min(0) + points[0], moving.max(0) + points[0]
    needed = [(float(mounted.max(0)[i] - low[i]) if d > 0 else float(mounted.min(0)[i] - high[i])) / float(d)
              for i, d in enumerate(direction) if abs(d) > TOL]
    reach = max(0.0, min(needed))
    return [points[0] + reach * direction, *points] if reach > 0 else points


def _positions(points: Sequence[Vec], step: float) -> list[Vec]:
    """Offsets along the path, no two further apart than `step`."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        count = int(np.ceil(np.linalg.norm(b - a) / step))
        out += [a + (b - a) * (i / count) for i in range(1, count + 1)]
    return out


def _blocked(check: Collider, moving: Sequence[Part], mounted: Sequence[Part], path: Sequence[Offset]) -> list[str]:
    """The first place along the path where each pair of owners would have to share material."""
    points = [np.asarray(p, dtype=np.float64) for p in (*path, (0.0, 0.0, 0.0))]
    if any(np.linalg.norm(b - a) <= TOL for a, b in zip(points, points[1:])):
        return ["the path has a segment of zero length (the final position is implied)"]
    points = _run_in(points, np.concatenate([corners(p) for p in moving]),
                     np.concatenate([corners(p) for p in mounted]))
    pairs = [(a, b, corners(a), corners(b), check.centres(b)) for a in moving for b in mounted
             if owner(a) != owner(b) and {a["label"], b["label"]} not in check.allowed]
    found: dict[tuple[str, str], str] = {}
    for offset in _positions(points, check.voxel):
        for a, b, box_a, box_b, centres in pairs:
            key = (str(a["label"]), str(b["label"]))
            overlap = np.minimum(box_a.max(0) + offset, box_b.max(0)) - np.maximum(box_a.min(0) + offset, box_b.min(0))
            if key in found or np.any(overlap <= 0):
                continue
            volume = int(inside(a, centres - offset).sum()) * check.voxel**3
            if volume >= check.min_volume:
                where = ", ".join(f"{v:.1f}" for v in offset + 0.0)
                found[key] = f"{key[0]} hits {key[1]} at offset ({where}), {volume:.0f} mm3"
    return list(found.values())


def order_problems(parts: Sequence[Part], moves: Sequence[Move], allowed: Iterable[set[str]] = ()) -> list[str]:
    """Wrong part numbers, or every move that cannot be made. Art (`noedge`) rides along and is not tested."""
    wrong = number_problems(parts, moves)
    if wrong:
        return wrong
    meshes = sorted({str(p["label"]) for p in parts if "mesh" in p})
    if meshes:
        raise ValueError(f"no assembly test for STL meshes ({', '.join(meshes)}): pass extruded stand-ins")
    check = Collider(allowed=allowed)
    solid = [p for p in parts if not p.get("noedge")]
    mounted: list[Part] = []
    problems: list[str] = []
    for number, move in enumerate(moves, 1):
        moving = [p for p in solid if p["num"] in move.parts]
        if mounted and moving:
            found = (_blocked(check, moving, mounted, move.path) if move.path
                     else ["no path: say where the part comes from"])
            names = ", ".join(str(n) for n in move.parts)
            problems += [f"move {number} (part {names}): {text}" for text in found]
        mounted += moving
    return problems
