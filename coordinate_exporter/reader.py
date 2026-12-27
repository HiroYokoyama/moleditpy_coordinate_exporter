"""Text to atoms, by the same layout that writes it. No Qt and no RDKit here."""

import math
import re

from . import layout as layouts
from . import zmatrix
from .writer import BOHR

_SECTION = re.compile(r"\s*(variables|constants)\s*:?\s*$", re.IGNORECASE)
_SPLIT = {"spaces": None, "space": None, "tab": "\t", "comma": ",", "semicolon": ";"}
MAX_BYTES = 50_000_000


def _symbol(cell, column, elements):
    """The element symbol in *cell*; dummy atoms are "X"."""
    if column in ("number", "charge") or re.fullmatch(r"\d+(\.0*)?", cell):
        value = float(cell)
        if value != int(value) or not 0 <= value < len(elements):
            raise ValueError(f"{cell} is not an atomic number")
        return elements[int(value)] if value else "X"
    # C1 and H: (a ghost atom) are fine; CA must not become a carbon.
    match = re.fullmatch(r"([A-Za-z]{1,2})[^A-Za-z]*", cell)
    name = match[1].capitalize() if match else ""
    if name in ("X", "Xx"):
        return "X"
    if name in elements:
        return name
    raise ValueError(f"{cell} is not an element")


def _cells(line, columns, separator):
    """([cells without the marks], extra cells) of *line*, or None if marks are missing."""
    if not any(x.startswith(layouts.MARK) for x in columns):
        cells = [x.strip() for x in line.split(_SPLIT[separator])]
        return cells[: len(columns)], cells[len(columns) :]
    glue = _SPLIT[separator]
    gap = r"\s+" if glue is None else rf"\s*{re.escape(glue)}\s*"
    marks = {x[len(layouts.MARK) :] for x in columns if x.startswith(layouts.MARK)}
    cell = r"([^\s" + re.escape("".join(marks) + (glue or "")) + "]+)"
    pattern, needs_gap = r"\s*", False
    for column in columns:
        mark = column[len(layouts.MARK) :] if column.startswith(layouts.MARK) else ""
        if mark and mark in layouts.CLOSING:
            pattern += r"\s*" + re.escape(mark)
        elif mark and mark in layouts.MARKS:
            pattern += rf"\s*{re.escape(mark)}\s*"
            needs_gap = False
        else:
            pattern += gap if needs_gap else ""
            pattern += re.escape(mark) + r"\s*" if mark else cell
            needs_gap = not mark
    match = re.fullmatch(pattern + r"(\s.*)?", line)
    if match is None:
        return None
    *cells, rest = match.groups()
    return cells, (rest or "").split()


def _finite(cell):
    value = float(re.sub("[dD]", "E", cell))
    if not math.isfinite(value):
        raise ValueError(f"{cell} is not a number")
    return value


def _atoms_end(lines, layout):
    """Where the atoms stop: at an empty line, the variables or the footer."""
    footer = [x.strip() for x in layouts.lines_of(layout["footer"])]
    for n, line in enumerate(lines):
        text = line.strip()
        if not text or _SECTION.match(text) or (footer and text == footer[0]):
            return n
    return len(lines)


def parse(text, layout, elements):
    """([(symbol, x, y, z)] in angstrom, notes) of *text*.

    *elements* are the symbols by atomic number. ValueError names the line that does
    not fit the layout.
    """
    layout = layouts.sanitize(layout)
    columns = layout["columns"]
    source = next((x for x in columns if x in layouts.ELEMENT), None)
    cartesian = layouts.has_cartesian(columns)
    if source is None or not (cartesian or layouts.has_internal(columns)):
        raise ValueError(
            "This preset cannot be read back. It needs the element and either X, Y, Z "
            "or Ref 1 to 3 with Distance, Angle and Dihedral."
        )
    lines = text.lstrip("\ufeff").splitlines()
    header = layouts.lines_of(layout["header"])
    count, notes = None, []
    for n, line in enumerate(header):
        if "{count}" in line:
            pattern = re.escape(line.strip()).replace(r"\{count\}", r"(\d+)", 1)
            pattern = re.sub(r"\\\{(count|formula)\\\}", ".*", pattern)
            found = re.fullmatch(pattern, lines[n].strip()) if n < len(lines) else None
            if found is None:
                raise ValueError(f"Line {n + 1} does not hold the number of atoms.")
            count = int(found[1])
    start = len(header)
    body = lines[start:]
    if count is None:
        while body and not body[0].strip():
            body, start = body[1:], start + 1
    end = _atoms_end(body, layout)
    if count is not None:
        if end < count:
            raise ValueError(f"The file gives {count} atoms but has only {end}.")
        if end > count or any(x.strip() for x in body[end:] if cartesian):
            footer = [x.strip() for x in layouts.lines_of(layout["footer"])]
            if [x.strip() for x in body[count:] if x.strip()] != [
                x for x in footer if x
            ]:
                notes.append("Only the first structure of the file was read.")
        end = count
    rows, labels = [], {}
    for n, line in enumerate(body[:end]):
        where = f"Line {start + n + 1}: "
        expected = [column for column, _ in layouts.row_columns(layout, n)]
        found = _cells(line, expected, layout["separator"])
        if found is None:
            raise ValueError(f"{where}the separators of the preset do not fit.")
        cells, extra = found
        expected = [x for x in expected if not x.startswith(layouts.MARK)]
        if len(cells) < len(expected):
            raise ValueError(
                f"{where}{len(cells)} columns, but the preset has {len(expected)}."
            )
        if extra and not cartesian and extra != ["0"]:
            # A trailing 1 of Gaussian means two angles in place of the dihedral.
            raise ValueError(f"{where}unexpected {' '.join(extra)} at the end.")
        row = {}
        for column, cell in zip(expected, cells):
            negative, key = layouts.split(column)
            if layouts.reference(key):
                place, style = layouts.reference(key)
                if style == "zero" and cell.isdecimal():
                    cell = str(int(cell) + 1)
                key = layouts.REFERENCES[place]
            elif negative:
                cell = cell[1:] if cell.startswith("-") else "-" + cell.lstrip("+")
            row.setdefault(key, cell)
        try:
            symbol = _symbol(row[source], source, elements)
            if cartesian:
                rows.append((symbol, *(_finite(row[x]) for x in "xyz")))
            else:
                parts = [symbol]
                for ref, value in list(zip(layouts.REFERENCES, layouts.INTERNAL))[:n]:
                    parts += [str(labels.get(row[ref], row[ref])), row[value]]
                rows.append(" ".join(parts))
        except ValueError as exc:
            raise ValueError(f"{where}{exc}.") from None
        for name in (row[source], f"{symbol}{n + 1}"):
            if not name[0].isdecimal():  # an atomic number is no name of an atom
                labels.setdefault(name, n + 1)
    if not rows:
        raise ValueError("No atoms were found.")
    if not cartesian:
        rows = zmatrix.internal_rows(rows, "\n".join(body[end:]))
    scale = BOHR if layout["unit"] == "bohr" else 1.0
    atoms = [(s, *(x * scale for x in xyz)) for s, *xyz in rows]
    if not all(math.isfinite(x) for atom in atoms for x in atom[1:]):
        raise ValueError("The coordinates are not finite numbers.")
    real = [atom for atom in atoms if atom[0] != "X"]
    if len(real) < len(atoms):
        notes.append(f"{len(atoms) - len(real)} dummy atoms were left out.")
    if not real:
        raise ValueError("No atoms were found.")
    return real, notes
