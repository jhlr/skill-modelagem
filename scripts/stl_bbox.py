"""Bounding box of STL files (binary or ASCII), in the file's units (normally mm). Standard library only.

    python3 -I stl_bbox.py folder_or_file [more...]

Use -I when the files were downloaded. Identical parts are grouped with a count.
"""
import struct
import sys
from collections import Counter
from pathlib import Path

Point = tuple[float, float, float]


def vertices(raw: bytes) -> list[Point]:
    count = int.from_bytes(raw[80:84], "little")
    if len(raw) == 84 + 50 * count:                                  # binary: header, count, 50 bytes per triangle
        return [struct.unpack_from("<3f", raw, 84 + 50 * i + 12 * k) for i in range(count) for k in (1, 2, 3)]
    rows = (line.split() for line in raw.decode().splitlines() if line.strip().startswith("vertex"))
    return [(float(r[1]), float(r[2]), float(r[3])) for r in rows]


def size(path: Path) -> tuple[float, ...]:
    points = vertices(path.read_bytes())
    assert points, f"{path}: no triangles"
    return tuple(round(max(axis) - min(axis), 2) for axis in zip(*points))


def main(args: list[str]) -> None:
    assert args, __doc__
    files: list[Path] = []
    for arg in map(Path, args):
        files += sorted(p for p in arg.rglob("*") if p.suffix.lower() == ".stl") if arg.is_dir() else [arg]
    boxes = [(size(p), p.name) for p in files]
    counts = Counter(box for box, _ in boxes)
    shown: set[tuple[float, ...]] = set()
    for box, name in boxes:
        if box not in shown:
            shown.add(box)
            print(f"{' x '.join(f'{v:g}' for v in box):>24}  x{counts[box]}  {name}")


if __name__ == "__main__":
    main(sys.argv[1:])
