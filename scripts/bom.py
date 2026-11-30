"""Shopping list, mass, centre of mass, current and battery time of an assembly, from its 3D parts and `robot_parts`.

    r = report(parts, keys={"wheel": "tt_wheel_65"}, densities={"mdf": 0.8}, support=[(x, y), ...])
    print(to_text(r))

Bought parts are matched to the catalog by label (or through `keys`); cut and printed parts weigh area x thickness x the
density YOU measured (g/cm3: weigh an offcut). Nothing is estimated: a value nobody recorded is listed as MEDIR, a total
with something missing is marked partial, and a total that cannot be trusted at all is not given.
"""
from collections.abc import Mapping, Sequence
from typing import NamedTuple, cast

from shapely.geometry import MultiPoint, Point, Polygon

from collide import Part, Shape, corners, frame, owner
from robot_parts import PARTS, Bought

Vec3 = tuple[float, float, float]


class Line(NamedTuple):
    key: str
    quantity: int
    status: str
    source: str


class Report(NamedTuple):
    shopping: list[Line]
    mass_g: float                    # of everything with a known mass
    centre: Vec3 | None              # of the same
    current_ma: float | None         # None: some part's draw is unknown
    peak_ma: float | None
    hours: float | None              # battery capacity over typical current, ideal
    missing: list[str]               # MEDIR
    problems: list[str]


def _solid_centre(p: Part) -> tuple[float, Vec3]:
    """(volume in mm3, centroid) of an extruded part."""
    o, u, v, n, t = frame(p)
    polys = [Polygon(s["ext"], s["holes"]) for s in cast("list[Shape]", p["shape"])]
    area = sum(poly.area for poly in polys)
    cu = sum(poly.area * poly.centroid.x for poly in polys) / area
    cv = sum(poly.area * poly.centroid.y for poly in polys) / area
    at = o + cu * u + cv * v + t / 2 * n
    return area * t, (float(at[0]), float(at[1]), float(at[2]))


def _mean(points: Sequence[tuple[float, Vec3]]) -> Vec3:
    total = sum(weight for weight, _ in points)
    x, y, z = (sum(weight * at[i] for weight, at in points) / total for i in range(3))
    return x, y, z


def _total(values: Mapping[str, float | None], counts: Mapping[str, int]) -> float | None:
    known = [(v, counts[k]) for k, v in values.items() if v is not None]
    return sum(v * n for v, n in known) if len(known) == len(values) else None


def report(parts: Sequence[Part], keys: Mapping[str, str] | None = None, densities: Mapping[str, float] | None = None,
           support: Sequence[tuple[float, float]] = (), catalog: Mapping[str, Bought] = PARTS) -> Report:
    keys, densities = keys or {}, densities or {}
    missing: list[str] = []
    problems: list[str] = []
    bought: dict[tuple[str, str], list[Part]] = {}
    masses: list[tuple[float, Vec3]] = []
    for p in (p for p in parts if not p.get("noedge")):
        label, material = str(p["label"]), str(p["material"])
        if material == "bought":
            key = keys.get(label, label)
            if key in catalog:
                bought.setdefault((key, owner(p)), []).append(p)
            else:
                problems.append(f"{label}: '{key}' is not in the catalog (add it, or map the label in keys)")
        elif "mesh" in p:
            missing.append(f"massa de {label} (peca STL: pesar)")
        elif material not in densities:
            missing.append(f"densidade de {material} (para {label})")
        else:
            volume, inside = _solid_centre(p)
            masses.append((volume / 1000 * densities[material], inside))
    counts: dict[str, int] = {}
    for (key, _), pieces in bought.items():
        counts[key] = counts.get(key, 0) + 1
        mass = catalog[key].mass_g
        if mass is None:
            continue
        middles = [(1.0, (float(c[0]), float(c[1]), float(c[2])))
                   for c in ((corners(p).min(0) + corners(p).max(0)) / 2 for p in pieces)]
        masses.append((mass, _mean(middles)))
    for key in counts:
        item = catalog[key]
        values = (item.mass_g, item.current_ma, item.peak_ma, item.capacity_mah)
        if any(v for v in values) and not item.data_source:
            problems.append(f"{key}: mass or electrical value sem fonte (data_source)")
        if item.mass_g is None:
            missing.append(f"massa de {key}")
        if item.current_ma is None:
            missing.append(f"consumo de {key}")
        if item.peak_ma is None:
            missing.append(f"corrente de pico de {key}")
    total = sum(mass for mass, _ in masses)
    centre = _mean(masses) if total > 0 else None
    current = _total({k: catalog[k].current_ma for k in counts}, counts)
    peak = _total({k: catalog[k].peak_ma for k in counts}, counts)
    capacity = sum((catalog[k].capacity_mah or 0.0) * n for k, n in counts.items())
    hours = capacity / current if capacity and current else None
    if support and centre is not None and not any(m.startswith(("massa", "densidade")) for m in missing):
        if not MultiPoint(list(support)).convex_hull.covers(Point(centre[0], centre[1])):
            problems.append(f"centro de massa ({centre[0]:.0f}, {centre[1]:.0f}) fora do apoio")
    shopping = [Line(k, n, catalog[k].status, catalog[k].source) for k, n in counts.items()]
    return Report(shopping, total, centre, current, peak, hours, missing, problems)


def to_text(r: Report) -> str:
    partial = " (PARCIAL: falta medir)" if any(m.startswith(("massa", "densidade")) for m in r.missing) else ""
    lines = ["Lista de compras:"]
    lines += [f"- {line.quantity} x {line.key} [{line.status}] {line.source or '(sem link)'}" for line in r.shopping]
    lines.append(f"Massa: {r.mass_g:.0f} g{partial}")
    if r.centre is not None:
        lines.append(f"Centro de massa: x {r.centre[0]:.0f}, y {r.centre[1]:.0f}, z {r.centre[2]:.0f} mm{partial}")
    amps = (("Consumo", r.current_ma), ("Pico", r.peak_ma))
    lines += [f"{name}: {'desconhecido' if value is None else f'{value:.0f} mA'}" for name, value in amps]
    lines.append("Bateria: sem estimativa" if r.hours is None else f"Bateria: {r.hours:.1f} h no maximo (conta ideal)")
    if r.missing:
        lines += ["MEDIR:", *[f"- {m}" for m in r.missing]]
    return "\n".join([*lines, *[f"PROBLEMA: {p}" for p in r.problems]])
