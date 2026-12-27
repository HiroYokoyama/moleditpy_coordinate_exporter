"""Atoms to text, by a layout. No Qt and no RDKit here."""

from dataclasses import dataclass, field

from . import layout as layouts
from . import zmatrix

BOHR = 0.529177210903  # angstrom, CODATA 2018
#: A Z-matrix that gives the atoms back worse than this (angstrom) is reported.
TOLERANCE = 0.01
_VARIABLE = {"distance": "R", "angle": "A", "dihedral": "D"}


@dataclass
class Atom:
    symbol: str
    number: int
    point: tuple  # angstrom
    original: int = 0  # number in the molecule, from 1
    mass: float = 0.0
    formal: int = 0


@dataclass
class Output:
    text: str
    notes: list = field(default_factory=list)


def _fixed(value, decimals):
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and not text.strip("-0.") else text


def _join(rows, separator):
    """The lines of *rows* of cells (text, whether a mark replaces the separator after it).

    Aligned columns have the numbers to the right.
    """
    aligned = separator == "spaces"
    glue = {"tab": "\t", "comma": ",", "semicolon": ";", "space": " "}.get(
        separator, "  "
    )
    widths = [0] * max(map(len, rows))
    for row in rows if aligned else ():
        for n, (text, _) in enumerate(row):
            widths[n] = max(widths[n], len(text))
    lines = []
    for row in rows:
        line = ""
        for n, (text, marked) in enumerate(row):
            line += text.rjust(widths[n]) if n else text.ljust(widths[n])
            if n + 1 < len(row):
                line += (" " if aligned else "") if marked else glue
        lines.append(line.rstrip())
    return lines


def _with_marks(cells):
    """Cells for _join of [(column, text)], with the marks put on their neighbours."""
    result, before = [], ""
    for column, text in cells:
        if not column.startswith(layouts.MARK):
            result.append((before + text, False))
            before = ""
        elif text in layouts.OPENING or not result:
            before += text
        else:
            last, marked = result[-1]
            result[-1] = (last + text, marked or text in layouts.MARKS)
    if before and result:
        result[-1] = (result[-1][0] + before, result[-1][1])
    return result


def formula(atoms):
    """Hill formula of the elements."""
    counts = {}
    for atom in atoms:
        counts[atom.symbol] = counts.get(atom.symbol, 0) + 1
    order = sorted(counts)
    if "C" in counts:
        order.sort(key=lambda x: (x != "C", x != "H", x))
    return "".join(f"{x}{counts[x] if counts[x] > 1 else ''}" for x in order)


def _surround(text, atoms):
    return [
        line.replace("{count}", str(len(atoms))).replace("{formula}", formula(atoms))
        for line in layouts.lines_of(text)
    ]


def _notes(points, references, table, bonds, decimals, scale):
    """What the user should know about the Z-matrix."""

    def listed(positions):
        shown = ", ".join(str(n + 1) for n in positions[:8])
        return shown + (", ..." if len(positions) > 8 else "")

    notes = []
    far = [n for n, r in enumerate(references) if r and r[0] not in bonds.get(n, ())]
    if far:
        notes.append(
            f"Atom {listed(far)}: Ref 1 is not bonded to it. The order Along Bonds "
            "avoids this within a molecule."
        )
    straight = [n for n, row in enumerate(table) if n > 2 and not zmatrix.bent(row[1])]
    if straight:
        notes.append(
            f"Atom {listed(straight)}: the angle is near 0 or 180 degrees. An "
            "optimization in these coordinates may fail."
        )
    lines = [
        " ".join(["X", *(f"{r + 1} {v:.{decimals}f}" for r, v in zip(refs, row))])
        for refs, row in zip(references, table)
    ]
    rebuilt = [row[1:] for row in zmatrix.internal_rows(lines)]
    error = zmatrix.deviation(points, rebuilt) / scale
    if error > TOLERANCE:
        notes.append(
            f"With {decimals} decimals the atoms are off by up to {error:.3f} Å. "
            "Use more decimals."
        )
    return notes


def render(atoms, layout, bonds=None, references=None):
    """The Output for *atoms* in the order given.

    *bonds* maps a position in *atoms* to the bonded positions; *references* are the
    reference atoms of a Z-matrix, chosen automatically if not given. ValueError tells
    why nothing can be written.
    """
    layout, bonds = layouts.sanitize(layout), bonds or {}
    if not atoms:
        raise ValueError("No atoms are selected for the output.")
    if all(x.startswith(layouts.MARK) for x in layout["columns"]):
        raise ValueError("Add at least one column.")
    decimals = layout["decimals"]
    scale = 1 / BOHR if layout["unit"] == "bohr" else 1.0
    points = [tuple(x * scale for x in atom.point) for atom in atoms]
    notes, table = [], None
    if layouts.is_zmatrix(layout):
        if references is None:
            references = zmatrix.automatic_references(points, bonds)
        table = zmatrix.values(points, references)
        notes = _notes(points, references, table, bonds, decimals, scale)
    rows, variables = [], []
    for n, (atom, point) in enumerate(zip(atoms, points)):
        cells = {
            "symbol": atom.symbol,
            "upper": atom.symbol.upper(),
            "lower": atom.symbol.lower(),
            "label": f"{atom.symbol}{n + 1}",
            "number": str(atom.number),
            "charge": f"{atom.number}.0",
            "mass": _fixed(atom.mass, decimals),
            "formal": str(atom.formal),
            "index": str(n + 1),
            "index0": str(n),
            "original": str(atom.original),
            "flag": "1",
        }
        values = dict(zip(layouts.CARTESIAN, point))
        if table:
            values.update(zip(layouts.INTERNAL, table[n]))
            for key, ref in zip(layouts.REFERENCES, references[n]):
                cells[key] = str(ref + 1)
                cells[key + "_zero"] = str(ref)
                cells[key + "_label"] = f"{atoms[ref].symbol}{ref + 1}"
        row = []
        for column, present in layouts.row_columns(layout, n):
            negative, name = layouts.split(column)
            if column.startswith(layouts.TEXT):
                cell = column[len(layouts.TEXT) :]
            elif column.startswith(layouts.MARK):
                cell = column[len(layouts.MARK) :]
            elif not present:
                cell = _fixed(0.0, decimals) if name in layouts.INTERNAL else "0"
            elif name in values:
                cell = _fixed(-values[name] if negative else values[name], decimals)
                if layout["variables"] and name in _VARIABLE:
                    variable = [f"{_VARIABLE[name]}{n + 1}", cell]
                    if variable not in variables:
                        variables.append(variable)
                    cell = variable[0]
            else:
                cell = cells[name]
            row.append((column, cell))
        rows.append(_with_marks(row))
    lines = _surround(layout["header"], atoms) + _join(rows, layout["separator"])
    if variables:
        lines += ["", *_join([[(x, False) for x in v] for v in variables], "spaces")]
    lines += _surround(layout["footer"], atoms)
    signs = [layouts.split(x)[1] for x in set(layout["columns"]) if x[0] == "-"]
    if sum(x in layouts.CARTESIAN for x in signs) % 2 or "dihedral" in signs:
        notes.append("The changed sign makes this the mirror image of the molecule.")
    if layout["unit"] == "bohr":
        notes.append(
            "Lengths are in bohr. Most programs read angstrom unless told otherwise."
        )
    return Output("\n".join(lines) + "\n", notes)
