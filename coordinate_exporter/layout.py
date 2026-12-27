"""What a coordinate file looks like. One layout serves for writing and for reading.

A layout is a dict (see DEFAULTS); its columns are the names in FIELDS or ``text:...``
for a fixed word. The presets are layouts. No Qt and no RDKit here.
"""

#: column: (tag in the window, explanation)
FIELDS = {
    "symbol": ("Symbol", "Element symbol: Cl"),
    "upper": ("Symbol, capitals", "Element symbol in capitals: CL"),
    "lower": ("Symbol, small", "Element symbol in small letters: cl (Turbomole)"),
    "label": ("Label", "Symbol with the new number: Cl5"),
    "number": ("Atomic no.", "Atomic number: 17"),
    "charge": ("Nuclear charge", "Atomic number with a decimal: 17.0"),
    "mass": ("Mass", "Atomic mass in u, of the isotope if one is set"),
    "formal": ("Formal charge", "Formal charge of the atom: -1, 0, 1"),
    "index": ("No.", "New number of the atom, from 1"),
    "index0": ("No. from 0", "New number of the atom, from 0"),
    "original": ("Original no.", "Number of the atom in MoleditPy, from 1"),
    "x": ("X", "Cartesian coordinate"),
    "y": ("Y", "Cartesian coordinate"),
    "z": ("Z", "Cartesian coordinate"),
    "ref1": ("Ref 1", "Number of the atom that the distance is measured to"),
    "distance": ("Distance", "Distance to Ref 1"),
    "ref2": ("Ref 2", "Number of the atom of the angle"),
    "angle": ("Angle", "Angle atom - Ref 1 - Ref 2 in degrees"),
    "ref3": ("Ref 3", "Number of the atom of the dihedral angle"),
    "dihedral": ("Dihedral", "Dihedral atom - Ref 1 - Ref 2 - Ref 3 in degrees"),
    "flag": ("Flag 1", "1 after a value, 0 after a missing one (MOPAC: optimize)"),
    "ref1_label": ("Ref 1 label", "The same atom as its label: C1"),
    "ref2_label": ("Ref 2 label", "The same atom as its label: C1"),
    "ref3_label": ("Ref 3 label", "The same atom as its label: C1"),
    "ref1_zero": ("Ref 1 from 0", "The same atom, counted from 0"),
    "ref2_zero": ("Ref 2 from 0", "The same atom, counted from 0"),
    "ref3_zero": ("Ref 3 from 0", "The same atom, counted from 0"),
}
#: Columns that begin a group in the list of tags.
GROUPS = {
    "symbol": "Element",
    "index": "Number",
    "x": "Cartesian",
    "ref1": "Z-matrix",
    "ref1_label": "Z-matrix references, written in another way",
}
#: Other names that can be typed for a column.
ALIASES = {
    "element": "symbol",
    "atom": "symbol",
    "capitals": "upper",
    "small": "lower",
    "no": "index",
    "n": "index",
    "na": "ref1",
    "nb": "ref2",
    "nc": "ref3",
    "r": "distance",
    "bond": "distance",
    "a": "angle",
    "d": "dihedral",
    "torsion": "dihedral",
}
TEXT = "text:"
MARK = "mark:"
#: Characters that can stand between two columns in place of the usual separator.
MARKS = ",;:/|=_&"
#: Characters that enclose columns; the usual separator stays.
OPENING, CLOSING = "([{<", ")]}>"
MINUS = "-"
CARTESIAN = ("x", "y", "z")
REFERENCES = ("ref1", "ref2", "ref3")
INTERNAL = ("distance", "angle", "dihedral")
ELEMENT = ("symbol", "upper", "lower", "label", "number", "charge")
#: Columns whose sign can be changed; the others are never negative or no quantities.
SIGNED = (*CARTESIAN, "dihedral")

UNITS = {"angstrom": "Å", "bohr": "bohr"}
SEPARATORS = {
    "spaces": "Aligned columns",
    "space": "One space",
    "tab": "Tab",
    "comma": "Comma",
    "semicolon": "Semicolon",
}
#: The first three atoms of a Z-matrix have no angle or dihedral.
EMPTY = {"omit": "Left out", "zero": "Written as 0"}
CHOICES = {"unit": UNITS, "separator": SEPARATORS, "empty": EMPTY}

DEFAULTS = {
    "columns": ["symbol", "x", "y", "z"],
    "unit": "angstrom",
    "decimals": 6,
    "separator": "spaces",
    "empty": "omit",
    "variables": False,
    "header": "",
    "footer": "",
    "ending": ".txt",
}
_GAUSSIAN = ["symbol", "ref1", "distance", "ref2", "angle", "ref3", "dihedral"]
_MOPAC = ["symbol", "distance", "flag", "angle", "flag", "dihedral", "flag"]
BUILT_IN = {
    name: {**DEFAULTS, **values}
    for name, values in {
        "XYZ": {"header": "{count}\n{formula}", "ending": ".xyz"},
        "Coordinates Only": {},
        "CSV Table": {
            "separator": "comma",
            "header": "element,x,y,z",
            "ending": ".csv",
        },
        "GAMESS Cartesian": {"columns": ["symbol", "charge", "x", "y", "z"]},
        "Gaussian / GAMESS Z-Matrix": {
            "columns": _GAUSSIAN,
            "variables": True,
            "ending": ".zmat",
        },
        "ORCA Z-Matrix (* gzmt)": {"columns": _GAUSSIAN, "ending": ".zmat"},
        "ORCA Z-Matrix (* int)": {
            "columns": ["symbol", *REFERENCES, *INTERNAL],
            "empty": "zero",
            "ending": ".zmat",
        },
        "MOPAC Z-Matrix": {
            "columns": [*_MOPAC, *REFERENCES],
            "empty": "zero",
            "ending": ".zmat",
        },
    }.items()
}
FIRST = "XYZ"
MAX_COLUMNS = 40
_NAME_LENGTH = 40


def tag(column):
    """The name of *column* in the window."""
    if column.startswith(TEXT):
        return f'"{column[len(TEXT) :]}"'
    if column.startswith(MARK):
        return column[len(MARK) :]
    negative, name = split(column)
    return ("\u2212" if negative else "") + FIELDS[name][0]


def is_mark(text):
    return len(text) == 1 and text in MARKS + OPENING + CLOSING


def _plain(text):
    return "".join(c for c in text.lower() if c.isalnum())


def typed(text):
    """The column that the typed word *text* means, or None if there is none.

    Names of the tags and of FIELDS count in any case and without spaces. A minus
    changes the sign; a number or a word in quotes is fixed text.
    """
    text = text.strip()
    if len(text) > 2 and text[0] == text[-1] and text[0] in "\"'":
        return text_column(text[1:-1])
    if text.isdecimal():
        return text_column(text)
    negative = text[:1] in ("-", "\u2212")
    if is_mark(text):
        return MARK + text
    word = _plain(text)
    names = {**ALIASES}
    for column, (name, _) in FIELDS.items():
        names.setdefault(_plain(name), column)
        names[_plain(column)] = column
    column = names.get(word)
    if column is None or not negative:
        return column
    return turned(column)


def split(column):
    """(whether the sign is changed, the column without that sign)."""
    if column.startswith(MINUS):
        return True, column[len(MINUS) :]
    return False, column


def turned(column):
    """*column* with the other sign, or None if it has none."""
    negative, name = split(column)
    if name not in SIGNED:
        return None
    return name if negative else MINUS + name


def reference(column):
    """(0 to 2, "" or "label" or "zero") for a reference column, else None."""
    name, _, style = column.partition("_")
    return (REFERENCES.index(name), style) if name in REFERENCES else None


def has_internal(columns):
    """Whether *columns* hold a complete Z-matrix."""
    names = {split(x)[1] for x in columns}
    places = {reference(x)[0] for x in names if reference(x)}
    return places == {0, 1, 2} and names.issuperset(INTERNAL)


def has_cartesian(columns):
    return {split(x)[1] for x in columns}.issuperset(CARTESIAN)


def text_column(text):
    """The column for the fixed word *text*, or None if it is not one word."""
    text = text.strip()
    return (
        TEXT + text if text and not any(c.isspace() or c == "," for c in text) else None
    )


def is_column(value):
    if not isinstance(value, str):
        return False
    if value.startswith(TEXT):
        return text_column(value[len(TEXT) :]) == value
    if value.startswith(MARK):
        return is_mark(value[len(MARK) :])
    negative, name = split(value)
    return name in (SIGNED if negative else FIELDS)


def sanitize(data):
    """*data* as a layout; what is missing or unusable gets its default."""
    result = {**DEFAULTS, "columns": list(DEFAULTS["columns"])}
    if not isinstance(data, dict):
        return result
    for key, default in DEFAULTS.items():
        value = data.get(key)
        if type(value) is not type(default):
            continue
        if key == "columns":
            result[key] = [x for x in value if is_column(x)][:MAX_COLUMNS]
        elif key == "decimals":
            result[key] = min(max(value, 1), 12)
        elif key not in CHOICES or value in CHOICES[key]:
            result[key] = value
    return result


def preset_name(text):
    """*text* as the name of a preset; empty if it cannot be one."""
    name = " ".join(str(text).split())[:_NAME_LENGTH].strip()
    return "" if name.lower() in {x.lower() for x in BUILT_IN} else name


def is_zmatrix(layout):
    names = [split(x)[1] for x in layout["columns"]]
    return any(x in INTERNAL or reference(x) for x in names)


def lines_of(text):
    """The lines of a header or footer; none if it is empty."""
    return text.split("\n") if text else []


def row_columns(layout, position):
    """[(column, whether it has a value)] in the line of the atom at *position*.

    With "omit", columns without a value are not in the line at all, and neither are
    the marks that belong to them.
    """
    result, filled = [], True
    for column in layout["columns"]:
        name = split(column)[1]
        if name in INTERNAL:
            present = filled = INTERNAL.index(name) < position
        elif reference(name):
            present = reference(name)[0] < position
        else:
            present = filled or name != "flag"
        if present or layout["empty"] == "zero":
            result.append((column, present))
        else:
            result.append((None, False))
    kept = []
    for n, (column, present) in enumerate(result):
        if column is None:
            continue
        if column.startswith(MARK):
            back = column[len(MARK) :] in CLOSING
            side = result[:n][::-1] if back else result[n + 1 :]
            # The column that the mark belongs to; at an end of the line there is none.
            owner = next((x for x in side if not (x[0] or "").startswith(MARK)), None)
            if owner == (None, False) or (
                owner is None and any(x[0] is None for x in result)
            ):
                continue
        kept.append((column, present))
    return kept
