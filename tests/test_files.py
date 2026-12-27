"""Writing, reading and the Z-matrix, without Qt."""

import re

import pytest

pytest.importorskip("numpy")
Chem = pytest.importorskip("rdkit.Chem")
from rdkit.Chem import AllChem

from coordinate_exporter import layout as layouts
from coordinate_exporter import ordering, zmatrix
from coordinate_exporter.reader import parse
from coordinate_exporter.writer import Atom, render

_WORDS = re.compile(r'"[^"]*"|\S+')
TABLE = Chem.GetPeriodicTable()
ELEMENTS = ["X"] + [TABLE.GetElementSymbol(n) for n in range(1, 119)]
GAUSSIAN = layouts.BUILT_IN["Gaussian / GAMESS Z-Matrix"]


def molecule(smiles):
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    assert AllChem.EmbedMolecule(mol, randomSeed=1) == 0
    points = mol.GetConformer().GetPositions()
    atoms = [
        Atom(a.GetSymbol(), a.GetAtomicNum(), tuple(p), a.GetIdx() + 1, a.GetMass())
        for a, p in zip(mol.GetAtoms(), points)
    ]
    bonds = {a.GetIdx(): {x.GetIdx() for x in a.GetNeighbors()} for a in mol.GetAtoms()}
    return atoms, bonds


def back(atoms, layout, bonds=None):
    """Largest deviation after writing and reading; the elements must agree."""
    read, _ = parse(render(atoms, layout, bonds).text, layout, ELEMENTS)
    assert [x[0] for x in read] == [a.symbol for a in atoms]
    return zmatrix.deviation([a.point for a in atoms], [x[1:] for x in read])


@pytest.mark.parametrize("name", layouts.BUILT_IN)
@pytest.mark.parametrize(
    "smiles",
    [
        "C[C@H](F)Cl",
        "CC#N",
        "N#Cc1ccccc1",
        "O=C=O",
        "O",
        "[H][H]",
        "CC(=O)O.O",
        "C1CC2CCC1C2",
    ],
)
def test_presets_read_what_they_write(name, smiles):
    atoms, bonds = molecule(smiles)
    assert back(atoms, layouts.BUILT_IN[name], bonds) < 1e-4


@pytest.mark.parametrize("separator", layouts.SEPARATORS)
@pytest.mark.parametrize(
    "words",
    [
        "label -x z y 0",
        '"at the front" symbol x "a, b" y z',
        "charge index0 x y z mass formal original",
        "lower ref1 distance ref2 angle ref3 dihedral",
        'number ref1zero distance "fix" ref2label angle ref3 -dihedral',
    ],
)
def test_own_columns(separator, words):
    atoms, bonds = molecule("C[C@H](F)Cl")
    for unit in layouts.UNITS:
        for empty in layouts.EMPTY:
            own = layouts.sanitize(
                {
                    "columns": [layouts.typed(x) for x in _WORDS.findall(words)],
                    "separator": separator,
                    "unit": unit,
                    "empty": empty,
                    "header": "first {count}\n\nthird",
                    "footer": "end {formula}",
                }
            )
            assert back(atoms, own, bonds) < 1e-4


def test_mirror_image_is_seen():
    atoms, _ = molecule("C[C@H](F)Cl")
    points = [a.point for a in atoms]
    assert zmatrix.deviation(points, [(-x, y, z) for x, y, z in points]) > 0.5
    output = render(atoms, {"columns": ["symbol", "-x", "y", "z"]})
    assert "mirror image" in " ".join(output.notes)
    output = render(atoms, {"columns": ["symbol", "-x", "-y", "z"]})
    assert "mirror image" not in " ".join(output.notes)


def test_formats_to_the_letter():
    water = [
        Atom("O", 8, (0.0, 0.0, 0.0)),
        Atom("H", 1, (0.0, 0.0, 1.0)),
        Atom("H", 1, (0.0, 1.0, 0.0)),
    ]
    bonds = {0: {1, 2}, 1: {0}, 2: {0}}

    def text(name):
        return render(water, {**layouts.BUILT_IN[name], "decimals": 2}, bonds).text

    assert text("XYZ").splitlines()[:3] == ["3", "H2O", "O  0.00  0.00  0.00"]
    assert text("CSV Table").splitlines()[:2] == ["element,x,y,z", "O,0.00,0.00,0.00"]
    assert text("Gaussian / GAMESS Z-Matrix").splitlines() == [
        "O",
        "H  1  R2",
        "H  1  R3  2  A3",
        "",
        "R2   1.00",
        "R3   1.00",
        "A3  90.00",
    ]
    assert [x.split() for x in text("ORCA Z-Matrix (* int)").splitlines()] == [
        ["O", "0", "0", "0", "0.00", "0.00", "0.00"],
        ["H", "1", "0", "0", "1.00", "0.00", "0.00"],
        ["H", "1", "2", "0", "1.00", "90.00", "0.00"],
    ]
    assert [x.split() for x in text("MOPAC Z-Matrix").splitlines()] == [
        ["O", "0.00", "0", "0.00", "0", "0.00", "0", "0", "0", "0"],
        ["H", "1.00", "1", "0.00", "0", "0.00", "0", "1", "0", "0"],
        ["H", "1.00", "1", "90.00", "1", "0.00", "0", "1", "2", "0"],
    ]


def test_dihedral_sign():
    # Seen along b-c, d is a quarter turn clockwise from a: +90 (IUPAC).
    points = [(1, 0, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1)]
    assert zmatrix.dihedral(*points) == pytest.approx(90)


def test_linear_molecule_is_explained():
    atoms = [Atom("C", 6, (0.0, 0.0, 1.2 * n)) for n in range(4)]
    with pytest.raises(ValueError, match="dummy atoms"):
        render(atoms, GAUSSIAN)
    assert render(atoms, layouts.BUILT_IN["XYZ"]).text


def test_wrong_references_and_places():
    atoms, bonds = molecule("O")
    with pytest.raises(ValueError, match="above it"):
        render(atoms, GAUSSIAN, bonds, [(), (0,), (0, 2)])
    with pytest.raises(ValueError, match="same place"):
        render([atoms[0], atoms[0]], GAUSSIAN)
    with pytest.raises(ValueError, match="No atoms"):
        render([], GAUSSIAN)


def test_few_decimals_are_reported():
    atoms, bonds = molecule("CCCCCCCC")
    notes = render(atoms, {**GAUSSIAN, "decimals": 1}, bonds).notes
    assert any("Use more decimals" in x for x in notes)
    assert render(atoms, GAUSSIAN, bonds).notes == []


@pytest.mark.parametrize(
    "text, name, message",
    [
        ("2\n\nC 0 0 0\n", "XYZ", "gives 2 atoms"),
        ("C 0 0 0\n", "XYZ", "Line 1"),
        ("1\n\nC 0 0\n", "XYZ", "Line 3: 3 columns"),
        ("1\n\nQq 0 0 0\n", "XYZ", "Line 3: Qq is not an element"),
        ("1\n\nCA 0 0 0\n", "XYZ", None),
        ("1\n\nC 0 nan 0\n", "XYZ", "nan is not a number"),
        ("", "Coordinates Only", "No atoms"),
        ("C\nH 1 R\n", "Gaussian / GAMESS Z-Matrix", "Unresolved variable: R"),
        ("C\nH 2 1.0\n", "Gaussian / GAMESS Z-Matrix", "above it"),
        (
            "C\nH 1 1.\nH 1 1. 2 90.\nH 1 1. 2 90. 3 90. 1\n",
            "Gaussian / GAMESS Z-Matrix",
            "unexpected 1",
        ),
    ],
)
def test_reading_errors(text, name, message):
    if message is None:
        assert parse(text, layouts.BUILT_IN[name], ELEMENTS)[0][0][0] == "Ca"
        return
    with pytest.raises(ValueError, match=message):
        parse(text, layouts.BUILT_IN[name], ELEMENTS)


def test_reading_details():
    xyz = layouts.BUILT_IN["XYZ"]
    two = "1\na\nHe 0 0 0 9.9\n1\nb\nHe 1 0 0\n"
    atoms, notes = parse(two, xyz, ELEMENTS)
    assert atoms == [("He", 0, 0, 0)] and "first structure" in notes[0]
    gaussian = "x\nC1 1 1.0\nH5 C1 r 1 90.\n Variables:\n r=1.1D0\n"
    atoms, notes = parse(gaussian, GAUSSIAN, ELEMENTS)
    assert [a[0] for a in atoms] == ["C", "H"] and "dummy" in notes[0]
    with pytest.raises(ValueError, match="cannot be read back"):
        parse("x", {"columns": ["symbol", "x"]}, ELEMENTS)


def test_typed_names():
    for word, column in {
        "X": "x",
        "-X": "-x",
        "\u2212y": "-y",
        "Ref1": "ref1",
        "ref1label": "ref1_label",
        "NA": "ref1",
        '"a,b"': "text:a,b",
        "0": "text:0",
        "foo": None,
        "-ref1": None,
        "-": None,
    }.items():
        assert layouts.typed(word) == column, word
    for column, (name, _) in layouts.FIELDS.items():
        assert layouts.typed(column) == layouts.typed(name.replace(" ", "")) == column


def test_sanitize_and_names():
    bad = {
        "columns": ["x", "-ref1", 3, "text:", "text:a\nb", "no"],
        "decimals": 99,
        "unit": "mile",
    }
    clean = layouts.sanitize(bad)
    assert clean["columns"] == ["x"] and clean["decimals"] == 12
    assert clean["unit"] == "angstrom" and layouts.sanitize(None) == layouts.DEFAULTS
    assert layouts.preset_name(" my  one ") == "my one"
    assert layouts.preset_name("xyz") == ""


def test_orders():
    # C0 H1 C2 H3 O4, bonded C0-H1 C0-C2 C2-H3 C2-O4
    numbers = [6, 1, 6, 1, 8]
    bonds = {0: {1, 2}, 1: {0}, 2: {0, 3, 4}, 3: {2}, 4: {2}}
    order = [4, 3, 2, 1, 0]
    assert ordering.along_bonds(order, numbers, bonds, 0) == [0, 1, 2, 3, 4]
    assert ordering.along_bonds(order, numbers, bonds) == [4, 2, 3, 0, 1]
    assert ordering.hydrogens_last(order, numbers) == [4, 2, 0, 3, 1]
    assert ordering.hydrogens_after_parent(order, numbers, bonds) == [4, 2, 3, 0, 1]
    assert ordering.by_element(order, numbers) == [4, 2, 0, 3, 1]
    assert ordering.move(order, [3, 1], 5) == [4, 2, 0, 3, 1]
    assert ordering.move(order, [1], 0) == [1, 4, 3, 2, 0]
    assert ordering.step(order, [4, 3], 1) == [2, 4, 3, 1, 0]
    assert ordering.step(order, [4, 2], -1) == [4, 2, 3, 1, 0]


def test_along_bonds_gives_real_bonds():
    atoms, bonds = molecule("N#Cc1ccccc1CC(C)O")
    order = ordering.along_bonds(range(len(atoms)), [a.number for a in atoms], bonds, 5)
    place = {atom: n for n, atom in enumerate(order)}
    moved = {place[a]: {place[x] for x in near} for a, near in bonds.items()}
    output = render([atoms[i] for i in order], GAUSSIAN, moved)
    assert not any("not bonded" in note for note in output.notes)
