"""Worked example of a robot assembly with bought parts sized from `robot_parts`: two-motor deck with board and battery.

    ~/.venvs/laser/bin/python exemplo_robo.py <output folder>

Shows the order: parts from the catalog -> plate holes from the same data -> collision test -> ground check -> viewer ->
shopping list / mass / current report and list of what to measure. The motors are only placed, not fastened: it is a layout study, not a cutting file.
"""
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".claude/skills/modelagem/scripts"))
from shapely.geometry import Point, box
from shapely.ops import unary_union

from assembly3d import Part, part, write_html
from bom import report, to_text
from collide import Collider, corners
from laserlib import T
from robot_parts import PARTS, holes, to_measure, volume

DECK_W, DECK_L = 110.0, 150.0
UNO_AT, BATTERY_Y = (28.0, 6.0), 84.0
SPACER = 4.0                             # board above the deck
MOTOR_Y = 40.0
WHEEL_GAP = 1.0
BELLY_CLEAR = 5.0                        # nothing but the wheels closer than this to the ground
USED = ["arduino_uno", "battery_4xaa_open", "tt_motor", "tt_wheel_65"]


def layout(battery_y: float = BATTERY_Y, battery_z: float = T, wheel_gap: float = WHEEL_GAP) -> list[Part]:
    motor, wheel = PARTS["tt_motor"], PARTS["tt_wheel_65"].dims
    deck = box(0, 0, DECK_W, DECK_L).difference(unary_union(holes("arduino_uno", UNO_AT, 3.2)))
    parts: list[Part] = [part(1, "deck", deck, (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), T, "#c99a63"),
             volume(2, "arduino_uno", (*UNO_AT, T + SPACER), "#127a80", ex=(0, 0, 40)),
             volume(3, "battery_4xaa_open", ((DECK_W - PARTS["battery_4xaa_open"].dims["x"]) / 2, battery_y, battery_z),
                    "#2f3640", ex=(0, 0, 40))]
    mx, _, mz = motor.box()
    axle_y, axle_z = MOTOR_Y + motor.dims["axle_from_end"], -mz / 2
    disc = Point(axle_y, axle_z).buffer(wheel["diameter"] / 2, 72)
    for num, (x, wheel_x, side) in enumerate(((0.0, -wheel_gap - wheel["width"], -1), (DECK_W - mx, DECK_W + wheel_gap, 1))):
        parts.append(volume(4 + 2 * num, "tt_motor", (x, MOTOR_Y, -mz), "#e0b212", ex=(side * 25, 0, -30)))
        parts.append(part(5 + 2 * num, "wheel", disc, (wheel_x, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0), wheel["width"],
                          "#222428", ex=(side * 60, 0, -30), material="bought"))
    return parts


def belly(parts: Sequence[Part]) -> float:
    """Height of the lowest part that is not a wheel above the ground the wheels touch."""
    def lowest(wheels: bool) -> float:
        return min(float(corners(p)[:, 2].min()) for p in parts if (p["label"] == "wheel") == wheels)
    return lowest(False) - lowest(True)


def check(parts: Sequence[Part]) -> list[str]:
    problems = [f"parts {a} and {b} occupy the same place ({mm3:.0f} mm3)"
                for (a, b), (mm3, _) in Collider(spinning={"wheel"}).collisions(parts).items()]
    clearance = belly(parts)
    if clearance < BELLY_CLEAR:
        problems.append(f"a part is {clearance:.1f} mm from the ground, minimum {BELLY_CLEAR:g}")
    return problems


def main(out: Path, parts: list[Part] | None = None) -> None:
    parts = layout() if parts is None else parts
    problems = check(parts)
    assert not problems, "checks failed:\n  " + "\n  ".join(problems)

    out.mkdir(parents=True, exist_ok=True)
    legend = [[p["num"], str(p["label"]), "-", "-", "-", "estudo"] for p in parts]
    write_html(out / "montagem_robo.html", "Exemplo de robo", parts, legend, [300, -220, 160],
               [DECK_W / 2, DECK_L / 2, -5])
    print(f"no collision; belly {belly(parts):.1f} mm above the ground. Measure before cutting:")
    print("\n".join(f"- {line}" for line in to_measure(USED)))
    print(to_text(report(parts, keys={"wheel": "tt_wheel_65"})))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
