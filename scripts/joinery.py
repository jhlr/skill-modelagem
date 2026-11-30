"""Tab-and-window joints declared once: each `Joint` cuts the window in the host AND adds the tab to the guest.

    outlines = cut_joints(plates, joints)           # final 2D outlines, windows widened for the fit
    problems = joint_problems(plates, outlines, joints)
    parts = solids(plates, outlines)                # for `collide.Collider` and the 3D viewer

Plates are flat, perpendicular or parallel to the world axes. Each has a bare body in its own (u, v) frame, the world
position of (0, 0) on one face, and two in-plane unit axes; it is extruded along u x v. Make u x v point to the visible
face, so art drawn in the part's frame is not mirrored. For hand-drawn base-and-wall layouts there is `joint_audit`.
Not covered: assembly order (`assembly_order`), strength, wedges, slide-in slots.
"""
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry

from assembly3d import Material, part
from collide import Part
from laserlib import WIN, widen_windows

Vec3 = tuple[float, float, float]
Span = tuple[float, float]
MIN_EDGE = 4.0           # mm between a window and the outer edge of its part (laser.md)
EDGE_SLACK = 0.1         # what `widen_windows` may eat of that margin
OVERLAP = 0.5            # a tab reaches this far into its own body, so the union is one piece
TOL = 0.01
WOOD = "#c99a63"


class Plate(NamedTuple):
    body: Polygon        # outline without any joint, in the plate's own (u, v) frame
    origin: Vec3         # world position of (u, v) = (0, 0), on the face the extrusion starts from
    u: Vec3
    v: Vec3
    t: float             # stock thickness

    @property
    def normal(self) -> Vec3:
        (a, b, c), (d, e, f) = self.u, self.v
        return (b * f - c * e, c * d - a * f, a * e - b * d)


class Joint(NamedTuple):
    guest: str           # gets the tab
    host: str            # gets the window
    at: float            # centre of the tab, on the world axis the two plates share
    width: float         # tab width along that axis


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _axis(direction: Vec3) -> int:
    hits = [i for i, c in enumerate(direction) if abs(abs(c) - 1.0) < TOL]
    assert len(hits) == 1, f"plate axis {direction} is not parallel to a world axis"
    return hits[0]


def _slab(plate: Plate) -> tuple[int, Span]:
    """World axis normal to the plate and the range it occupies on it."""
    axis = _axis(plate.normal)
    a = plate.origin[axis]
    b = a + plate.t * plate.normal[axis]
    return axis, (min(a, b), max(a, b))


def _project(plate: Plate, spans: Mapping[int, Span]) -> Polygon:
    """A world box (one range per axis) seen as a rectangle in the plate's (u, v) frame."""
    us: list[float] = []
    vs: list[float] = []
    for end in (0, 1):
        corner = (spans[0][end], spans[1][end], spans[2][end])
        rel = (corner[0] - plate.origin[0], corner[1] - plate.origin[1], corner[2] - plate.origin[2])
        us.append(_dot(rel, plate.u))
        vs.append(_dot(rel, plate.v))
    return box(min(us), min(vs), max(us), max(vs))


def pair(plates: Mapping[str, Plate], joint: Joint) -> tuple[Polygon, Polygon]:
    """(tab in the guest's frame, window in the host's frame) of one joint: the same world box seen from both sides."""
    guest, host = plates[joint.guest], plates[joint.host]
    guest_axis, guest_span = _slab(guest)
    host_axis, host_span = _slab(host)
    assert guest_axis != host_axis, f"{joint.guest} -> {joint.host}: the plates must be perpendicular"
    shared = 3 - guest_axis - host_axis
    spans = {guest_axis: guest_span, host_axis: host_span,
             shared: (joint.at - joint.width / 2, joint.at + joint.width / 2)}
    centre = guest.body.centroid
    middle = guest.origin[host_axis] + centre.x * guest.u[host_axis] + centre.y * guest.v[host_axis]
    low, high = host_span
    reach = (low - OVERLAP, high) if middle < low else (low, high + OVERLAP)
    return _project(guest, spans | {host_axis: reach}), _project(host, spans)


def cut_joints(plates: Mapping[str, Plate], joints: Sequence[Joint], win: float = WIN) -> dict[str, Polygon]:
    """Final outlines: bodies plus every tab, minus every window, windows widened to `win` (the fit, ONE place)."""
    shapes: dict[str, BaseGeometry] = {name: plate.body for name, plate in plates.items()}
    windows: dict[str, list[Polygon]] = {name: [] for name in plates}
    for joint in joints:
        tab, window = pair(plates, joint)
        shapes[joint.guest] = shapes[joint.guest].union(tab)
        windows[joint.host].append(window)
    out: dict[str, Polygon] = {}
    for name, shape in shapes.items():
        for window in windows[name]:
            shape = shape.difference(window)
        assert isinstance(shape, Polygon), f"{name}: floating piece (a tab does not reach its body, or a window cuts it)"
        thickness = {plates[j.guest].t for j in joints if j.host == name}
        for t in sorted(thickness):
            shape = widen_windows(shape, t, win)
        out[name] = shape
    return out


def _window_for(plates: Mapping[str, Plate], joint: Joint, win: float) -> Polygon:
    """The window a joint needs after the fit: the drawn one, `win` wide across the guest's thickness."""
    host, guest = plates[joint.host], plates[joint.guest]
    window = pair(plates, joint)[1]
    x0, y0, x1, y1 = window.bounds
    across_u = abs(_dot(guest.normal, host.u)) > 0.5
    grow = (win - guest.t) / 2
    return box(x0 - grow, y0, x1 + grow, y1) if across_u else box(x0, y0 - grow, x1, y1 + grow)


def joint_problems(plates: Mapping[str, Plate], outlines: Mapping[str, Polygon], joints: Sequence[Joint],
                   win: float = WIN) -> list[str]:
    """The final outlines against the declared joints: every window present, used and far enough from the edge, every
    tab present. A tab crossing solid material elsewhere is the collision test's job."""
    problems: list[str] = []
    for name, outline in outlines.items():
        outer = Polygon(outline.exterior).exterior
        holes = [Polygon(ring) for ring in outline.interiors]
        wanted = [(j, _window_for(plates, j, win)) for j in joints if j.host == name]
        used = [0] * len(holes)
        for joint, window in wanted:
            found = [i for i, hole in enumerate(holes) if hole.symmetric_difference(window).area <= TOL]
            if found:
                used[found[0]] += 1
            else:
                problems.append(f"{joint.guest} -> {name}: window missing or the wrong size at {joint.at:g}")
        for hole, count in zip(holes, used):
            where = [round(v, 1) for v in hole.bounds]
            if count != 1:
                problems.append(f"{name}: window {where} receives {count} tabs, expected 1")
            elif outer.distance(hole) < MIN_EDGE - EDGE_SLACK:
                problems.append(f"{name}: window {where} is {outer.distance(hole):.2f} mm from the edge, "
                                f"minimum {MIN_EDGE:g}")
    for joint in joints:
        tab = pair(plates, joint)[0]
        if tab.difference(outlines[joint.guest]).area > TOL:
            problems.append(f"{joint.guest} -> {joint.host}: tab missing or cut at {joint.at:g}")
    return problems


def solids(plates: Mapping[str, Plate], outlines: Mapping[str, Polygon], colors: Mapping[str, str] | None = None,
           explode: float = 0.0, material: Material = "mdf") -> list[Part]:
    """3D parts for the viewer and the collision test; `explode` moves each one outward along its normal."""
    out: list[Part] = []
    for num, (name, plate) in enumerate(plates.items(), 1):
        n = plate.normal
        out.append(part(num, name, outlines[name], plate.origin, plate.u, plate.v, n, plate.t,
                        (colors or {}).get(name, WOOD), ex=[explode * c for c in n], material=material))
    return out
