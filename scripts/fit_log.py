"""Log of how joints came out on REAL cuts and prints: `fit_log.csv`, one row per observation.

    ~/.venvs/laser/bin/python -B fit_log.py show [--material MDF] [--joint "Aba em janela"]
    ~/.venvs/laser/bin/python -B fit_log.py add --process laser --material MDF --thickness 2.3 \\
        --joint "Aba em janela" --drawn 2.4 --result snug --note "..." [--date 2026-01-31]
    ~/.venvs/laser/bin/python -B fit_log.py check

Only what somebody saw on a real piece goes in: never a preview, a guess or a value taken from a datasheet.
`drawn` = window width drawn on the DXF (laser) or clearance per side in the model (print), mm.
Joint names are the ones of `joints.md`. Standard library only.
"""
import argparse
import csv
import datetime
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple, cast

REFERENCES = Path(__file__).resolve().parent.parent / "references"
LOG, JOINTS = REFERENCES / "fit_log.csv", REFERENCES / "joints.md"
FIELDS = ("date", "process", "material", "thickness_mm", "joint", "drawn_mm", "result", "note")
PROCESSES = ("laser", "print")
RESULTS = {"snug": "held by friction, as wanted", "loose": "falls out or wobbles", "tight": "did not go in",
           "failed": "broke or does not work"}


class Fit(NamedTuple):
    date: str
    process: str
    material: str
    thickness_mm: str                # sheet thickness; may be empty for a printed joint
    joint: str
    drawn_mm: str
    result: str
    note: str


def joint_names(path: Path = JOINTS) -> list[str]:
    """The bold names that open a table row or a bullet of the joint catalog."""
    names: list[str] = []
    for line in path.read_text().splitlines():
        for mark in ("| **", "- **"):
            if line.startswith(mark):
                names.append(line[len(mark):].split("**", 1)[0].split(" (")[0])
    return names


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def problems(fit: Fit, today: datetime.date) -> list[str]:
    out: list[str] = []
    try:
        if datetime.date.fromisoformat(fit.date) > today:
            out.append(f"date {fit.date} is in the future")
    except ValueError:
        out.append(f"date '{fit.date}' is not YYYY-MM-DD")
    if fit.process not in PROCESSES:
        out.append(f"process '{fit.process}' is not one of {', '.join(PROCESSES)}")
    if not fit.material.strip():
        out.append("material is empty")
    thickness = _number(fit.thickness_mm)
    if fit.thickness_mm == "":
        if fit.process == "laser":
            out.append("a laser entry needs the sheet thickness")
    elif thickness is None or not 0 < thickness <= 20:
        out.append(f"thickness '{fit.thickness_mm}' is not a size in mm")
    drawn = _number(fit.drawn_mm)
    if drawn is None or not -1 <= drawn <= 20:
        out.append(f"drawn value '{fit.drawn_mm}' is not a size in mm")
    if fit.joint not in joint_names():
        out.append(f"joint '{fit.joint}' is not in joints.md (add it there first): {', '.join(joint_names())}")
    if fit.result not in RESULTS:
        out.append(f"result '{fit.result}' is not one of {', '.join(RESULTS)}")
    return out


def read(path: Path = LOG) -> list[Fit]:
    """Every row of the log; raises ValueError naming each bad one, so a damaged log is never summarised."""
    with path.open(newline="") as file:
        rows = list(csv.reader(file))
    if not rows or tuple(rows[0]) != FIELDS:
        raise ValueError(f"{path.name}: first line must be {','.join(FIELDS)}")
    fits: list[Fit] = []
    broken: list[str] = []
    for number, row in enumerate(rows[1:], 2):
        if len(row) != len(FIELDS):
            broken.append(f"line {number}: {len(row)} columns instead of {len(FIELDS)}")
            continue
        fits.append(Fit(*row))
        broken += [f"line {number}: {p}" for p in problems(fits[-1], datetime.date.today())]
    if broken:
        raise ValueError(f"{path.name}:\n  " + "\n  ".join(broken))
    return fits


def add(fit: Fit, path: Path = LOG) -> None:
    read(path)
    found = problems(fit, datetime.date.today())
    if found:
        raise ValueError("entry refused:\n  " + "\n  ".join(found))
    with path.open("a", newline="") as file:
        csv.writer(file, lineterminator="\n").writerow(fit)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--file", type=Path, default=LOG, help="another log (tests)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    show = commands.add_parser("show")
    show.add_argument("--material")
    show.add_argument("--joint")
    new = commands.add_parser("add")
    new.add_argument("--date", default=datetime.date.today().isoformat())
    for flag in ("--process", "--material", "--joint", "--drawn", "--result"):
        new.add_argument(flag, required=True)
    new.add_argument("--thickness", default="")
    new.add_argument("--note", default="")
    args = parser.parse_args(argv)
    path = cast(Path, args.file)
    try:
        if args.command == "add":
            add(Fit(args.date, args.process, args.material, args.thickness, args.joint, args.drawn, args.result,
                    args.note), path)
        fits = read(path)
    except ValueError as error:
        print(error)
        return 1
    if args.command == "show":
        chosen = [f for f in fits if (not args.material or f.material.lower() == args.material.lower())
                  and (not args.joint or f.joint.lower() == args.joint.lower())]
        for f in chosen:
            size = f"{f.thickness_mm} mm " if f.thickness_mm else ""
            print(f"{f.date}  {f.process:<5}  {size}{f.material}  {f.joint}  drawn {f.drawn_mm}  -> {f.result}  {f.note}")
        if not chosen:
            print("no real result recorded for this")
    else:
        print(f"{path.name}: {len(fits)} entries, all valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
