"""Printed part <-> laser MDF part: recommend the process of each part, with the reasons, and convert.

    ~/.venvs/laser/bin/python -B converter.py recomendar <file.dxf|file.stl>... [--flexivel] [--atrito]
    ~/.venvs/laser/bin/python -B converter.py para-stl <sheet.dxf> <outdir> [--t 2.4] [--folga 0.1]
    ~/.venvs/laser/bin/python -B converter.py para-mdf <part.stl> <outdir> [--t 2.3]

DXF -> STL extrudes the same CUT polygons; windows are redrawn for a printed tab. STL -> DXF works only for a flat plate of
constant thickness (1 to MAX_LAYERS times the stock). Any other shape has no automatic conversion: redesign it as plates
(`joinery`, `caixa.py`). A conversion changes the design (strength, thickness, fit): agree on it with the user first.
"""
import argparse
import struct
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal, NamedTuple

import numpy as np
import numpy.typing as npt
import shapely
from ezdxf.filemanagement import readfile
from ezdxf.path import make_path
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from imprimir_gcode import VOLUME
from laserlib import MARGIN, SHEET_H, SHEET_W, WIN, nest_and_write, widen_windows
from stl_bbox import vertices

STOCK = 2.3
LAYER_TOL = 0.3          # mm a plate may differ from a whole number of sheets
MAX_LAYERS = 4
THIN = 2.0               # MDF narrower than this breaks easily
PRESS = 0.1              # mm per side, printed press fit (joints.md, starting point)
Process = Literal["mdf", "impressao", "nenhum"]
Floats = npt.NDArray[np.float64]


class Piece(NamedTuple):
    outline: Polygon     # moved to the origin
    thickness: float | None      # None: a drawing, which has none


class Advice(NamedTuple):
    process: Process
    reasons: list[str]


def _at_origin(poly: Polygon) -> Polygon:
    return translate(poly, -poly.bounds[0], -poly.bounds[1])


def drawing_pieces(path: Path) -> list[Piece]:
    """Parts of the CUT layer: closed paths, even-odd nesting (outline, holes, parts cut inside a hole)."""
    rings: list[Polygon] = []
    for entity in readfile(path).modelspace():
        if entity.dxf.layer != "CUT":
            continue
        points = [(p.x, p.y) for p in make_path(entity).flattening(0.05)]
        if len(points) < 4 or abs(points[0][0] - points[-1][0]) + abs(points[0][1] - points[-1][1]) > 0.01:
            raise ValueError(f"{path.name}: open path on CUT ({entity.dxftype()}); close it or remove it")
        rings.append(Polygon(points))
    if not rings:
        raise ValueError(f"{path.name}: nothing on the CUT layer")
    rings.sort(key=lambda r: -r.area)
    inside = [[j for j in range(i) if rings[j].contains(ring)] for i, ring in enumerate(rings)]
    pieces: list[Piece] = []
    for i, ring in enumerate(rings):
        if len(inside[i]) % 2 == 0:
            holes = [rings[j].exterior.coords for j in range(len(rings))
                     if i in inside[j] and len(inside[j]) == len(inside[i]) + 1]
            pieces.append(Piece(_at_origin(Polygon(ring.exterior.coords, holes)), None))
    return pieces


def _cap(triangles: Floats, plane: tuple[int, int]) -> list[Polygon]:
    union = unary_union([Polygon(t[:, plane]) for t in triangles]).buffer(1e-4, join_style="mitre")
    clean = union.buffer(-1e-4, join_style="mitre").simplify(0.01)
    found = clean.geoms if isinstance(clean, MultiPolygon) else [clean]
    return [p for p in found if isinstance(p, Polygon) and p.area > 0.5]


def mesh_size(path: Path) -> tuple[float, float, float]:
    points = np.asarray(vertices(path.read_bytes()), dtype=np.float64)
    if not len(points):
        raise ValueError(f"{path.name}: no triangles")
    x, y, z = (float(v) for v in points.max(0) - points.min(0))
    return x, y, z


def plate_pieces(path: Path) -> list[Piece] | None:
    """The outlines of an STL that is a flat plate of constant thickness along some axis; None for any other shape."""
    mesh_size(path)
    tri = np.asarray(vertices(path.read_bytes()), dtype=np.float64).reshape(-1, 3, 3)
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    length = np.linalg.norm(normal, axis=1)
    tri, normal = tri[length > 1e-6], normal[length > 1e-6] / length[length > 1e-6, None]
    for axis in (2, 1, 0):
        along = np.abs(normal[:, axis])
        cap = along > 0.999
        if not np.all(cap | (along < 0.001)) or not cap.any():
            continue
        low, high = float(tri[:, :, axis].min()), float(tri[:, :, axis].max())
        level = tri[cap][:, :, axis]
        top, bottom = np.all(np.abs(level - high) < 0.01, axis=1), np.all(np.abs(level - low) < 0.01, axis=1)
        if not np.all(top | bottom):
            continue
        plane = ((axis + 1) % 3, (axis + 2) % 3)
        upper, lower = _cap(tri[cap][top], plane), _cap(tri[cap][bottom], plane)
        if upper and unary_union(upper).symmetric_difference(unary_union(lower)).area <= 0.005 * unary_union(upper).area:
            return [Piece(_at_origin(p), high - low) for p in upper]
    return None


def _fits(width: float, height: float, w: float, h: float) -> bool:
    return (width <= w and height <= h) or (width <= h and height <= w)


def layers_for(thickness: float, t: float) -> int | None:
    n = round(thickness / t)
    return n if 1 <= n <= MAX_LAYERS and abs(thickness - n * t) <= LAYER_TOL else None


def advise(piece: Piece, flexible: bool = False, friction: bool = False, t: float = STOCK) -> Advice:
    """Process for a flat piece. Friction and flex advice are general practice, not tested here."""
    x0, y0, x1, y1 = piece.outline.bounds
    w, h = x1 - x0, y1 - y0
    on_sheet = _fits(w, h, SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN)
    on_bed = _fits(w, h, VOLUME[0], VOLUME[1])
    size = f"{w:.0f} x {h:.0f} mm"
    printed: list[str] = []
    if flexible:
        printed.append("precisa dobrar ou amortecer: MDF quebra (imprimir em TPU ou PETG)")
    if friction:
        printed.append("rola ou desliza: peca impressa (pratica geral, nao testada aqui)")
    if piece.thickness is not None and layers_for(piece.thickness, t) is None:
        printed.append(f"espessura {piece.thickness:.2f} mm nao e multiplo da chapa de {t:g} mm")
    if not on_sheet:
        printed.append(f"{size} nao cabe na chapa {SHEET_W:g} x {SHEET_H:g}")
    if printed:
        if on_bed:
            return Advice("impressao", printed)
        return Advice("nenhum", [*printed, f"{size} tambem nao cabe na mesa de impressao: dividir a peca"])
    reasons = [f"placa plana de {size}: o laser corta em minutos, a impressao leva muito mais"]
    thin = piece.outline.difference(piece.outline.buffer(-THIN / 2, join_style="mitre")
                                    .buffer(THIN / 2, join_style="mitre")).area
    if thin > 3.0:
        reasons.append(f"atencao: ha trechos com menos de {THIN:g} mm, frageis em MDF")
    if piece.thickness is not None and (n := layers_for(piece.thickness, t)) is not None and n > 1:
        reasons.append(f"{n} camadas empilhadas: precisam de pinos de alinhamento (mudanca de projeto)")
    return Advice("mdf", reasons)


def recommend(path: Path, flexible: bool = False, friction: bool = False, t: float = STOCK) -> list[Advice]:
    if path.suffix.lower() == ".dxf":
        return [advise(piece, flexible, friction, t) for piece in drawing_pieces(path)]
    pieces = plate_pieces(path)
    if pieces is not None:
        return [advise(piece, flexible, friction, t) for piece in pieces]
    size = mesh_size(path)
    text = " x ".join(f"{v:.0f}" for v in size) + " mm"
    reason = f"forma 3D de {text}: em MDF so redesenhando como placas"
    if all(a <= b for a, b in zip(sorted(size), sorted(VOLUME))):
        return [Advice("impressao", [reason])]
    return [Advice("nenhum", [reason, "maior que o volume de impressao: dividir a peca"])]


def prism(outline: Polygon, thickness: float) -> bytes:
    """Binary STL of the polygon extruded along z: closed, normals outward."""
    shape = orient(outline, 1.0)
    faces: list[list[tuple[float, float, float]]] = []
    for part in shapely.constrained_delaunay_triangles(shape).geoms:
        assert isinstance(part, Polygon)
        a, b, c = list(orient(part, 1.0).exterior.coords)[:3]
        faces.append([(a[0], a[1], thickness), (b[0], b[1], thickness), (c[0], c[1], thickness)])
        faces.append([(a[0], a[1], 0.0), (c[0], c[1], 0.0), (b[0], b[1], 0.0)])
    for ring in (shape.exterior, *shape.interiors):
        points = list(ring.coords)
        for p, q in zip(points, points[1:]):
            low_p, low_q = (p[0], p[1], 0.0), (q[0], q[1], 0.0)
            high_p, high_q = (p[0], p[1], thickness), (q[0], q[1], thickness)
            faces += [[low_p, low_q, high_q], [low_p, high_q, high_p]]
    body = bytearray(80) + struct.pack("<I", len(faces))
    for face in faces:
        u, v = np.subtract(face[1], face[0]), np.subtract(face[2], face[0])
        n = np.cross(u, v)
        n = n / (np.linalg.norm(n) or 1.0)
        body += struct.pack("<12fH", *n, *(c for point in face for c in point), 0)
    return bytes(body)


def _grouped(outlines: Iterable[Polygon]) -> list[tuple[Polygon, int]]:
    groups: list[tuple[Polygon, int]] = []
    for outline in outlines:
        for i, (kept, count) in enumerate(groups):
            if kept.symmetric_difference(outline).area <= 0.05:
                groups[i] = (kept, count + 1)
                break
        else:
            groups.append((outline, 1))
    return groups


def to_stl(dxf: Path, out: Path, t: float = 2.4, clearance: float = PRESS) -> list[Path]:
    """One STL per different part of the sheet, quantity in the name; windows become t + 2 * clearance wide."""
    outlines = [widen_windows(piece.outline, WIN, t + 2 * clearance) for piece in drawing_pieces(dxf)]
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for number, (outline, count) in enumerate(_grouped(outlines), 1):
        path = out / f"{dxf.stem} - peca {number} - imprimir {count}.stl"
        path.write_bytes(prism(outline, t))
        written.append(path)
    return written


def to_mdf(stl: Path, out: Path, t: float = STOCK) -> dict[str, list[str]]:
    """Sheets for a plate STL. Raises ValueError for a shape or thickness that has no direct conversion."""
    pieces = plate_pieces(stl)
    if pieces is None:
        raise ValueError(f"{stl.name}: nao e uma placa de espessura constante; sem conversao automatica "
                         "(redesenhar como placas: caixa.py ou joinery)")
    parts: list[tuple[str, Polygon, list[shapely.LineString], None]] = []
    for number, piece in enumerate(pieces, 1):
        assert piece.thickness is not None
        layers = layers_for(piece.thickness, t)
        if layers is None:
            raise ValueError(f"{stl.name}: espessura {piece.thickness:.2f} mm nao e de 1 a {MAX_LAYERS} chapas de {t:g} mm")
        outline = widen_windows(piece.outline, WIN, WIN, tol=0.4)       # printed windows get the laser fit
        parts += [(f"{number}.{k}", outline, [], None) for k in range(1, layers + 1)]
    return nest_and_write(parts, out, first_index=1, stem="convertido", caption=stl.stem[:20], label=False)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Converte entre peca impressa e peca de MDF, ou recomenda o processo.")
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("recomendar")
    ask.add_argument("arquivos", type=Path, nargs="+")
    ask.add_argument("--flexivel", action="store_true")
    ask.add_argument("--atrito", action="store_true")
    stl = commands.add_parser("para-stl")
    stl.add_argument("dxf", type=Path)
    stl.add_argument("saida", type=Path)
    stl.add_argument("--t", type=float, default=2.4)
    stl.add_argument("--folga", type=float, default=PRESS, help="por lado, nas janelas")
    mdf = commands.add_parser("para-mdf")
    mdf.add_argument("stl", type=Path)
    mdf.add_argument("saida", type=Path)
    mdf.add_argument("--t", type=float, default=STOCK)
    a = parser.parse_args(argv)
    try:
        if a.command == "recomendar":
            for path in a.arquivos:
                for number, advice in enumerate(recommend(path, a.flexivel, a.atrito), 1):
                    print(f"{path.name} peca {number}: {advice.process.upper()} - {'; '.join(advice.reasons)}")
        elif a.command == "para-stl":
            for path in to_stl(a.dxf, a.saida, a.t, a.folga):
                print(path)
            print("Gravacao nao passa para o STL. Folga e ponto de partida: imprima um encaixe de teste.")
        else:
            print(to_mdf(a.stl, a.saida, a.t))
            if any((layers_for(p.thickness or 0, a.t) or 1) > 1 for p in plate_pieces(a.stl) or []):
                print("Camadas empilhadas: faltam os pinos de alinhamento, a definir.")
    except ValueError as error:
        raise SystemExit(f"erro: {error}") from error


if __name__ == "__main__":
    main()
