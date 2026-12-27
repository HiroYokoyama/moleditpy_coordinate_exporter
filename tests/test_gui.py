"""The window, with real PySide6 and RDKit and a stand-in for the host."""

import types

import pytest

pytest.importorskip("PySide6")
Chem = pytest.importorskip("rdkit.Chem")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
from rdkit.Chem import AllChem

from coordinate_exporter import settings


def build(smiles):
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    AllChem.EmbedMolecule(mol, randomSeed=1)
    return mol


class Context:
    def __init__(self, mol):
        self.current_molecule = mol
        self.shown = None
        io = types.SimpleNamespace(show_xyz_data=self._show)
        self.window = types.SimpleNamespace(io_manager=io, view_3d_manager=None)

    def _show(self, text, _name):
        self.shown = text
        self.current_molecule = Chem.MolFromXYZBlock(text)
        return self.current_molecule

    def get_main_window(self):
        return self.window

    def get_current_file(self):
        return None

    def reset_3d_camera(self):
        pass


@pytest.fixture
def dialog(qapp):
    from coordinate_exporter.gui import ExporterDialog

    window = ExporterDialog(Context(build("CO")))
    window.show()
    yield window
    window.close()


def words(dialog, text):
    QTest.keyClicks(dialog.tags.input, text)


def test_starts_with_xyz(dialog):
    assert dialog.windowTitle() == "Coordinate Exporter (v0.1.0)"
    assert dialog.preview.toPlainText().startswith("6\nCH4O\nC ")


def test_reorder_leaves_the_molecule_alone(dialog):
    before = Chem.MolToMolBlock(dialog.mol)
    dialog._select([1])
    dialog._move_to(0)
    assert dialog.order[:2] == [1, 0] and dialog.selected() == [1]
    dialog._rows_dropped(6)
    assert dialog.order[-1] == 1
    dialog._only_selected()
    assert dialog.preview.toPlainText().splitlines()[0] == "1"
    dialog._all_atoms()
    assert Chem.MolToMolBlock(dialog.mol) == before


def test_backbone_first(dialog):
    dialog.context.current_molecule = build("CC(N)O")
    dialog.follow_molecule()
    dialog._reorder(dialog.order[::-1])
    dialog._select([0])
    dialog._sort_backbone()
    numbers = [dialog.atoms[i].number for i in dialog.order]
    assert dialog.order[0] == 0 and 1 not in numbers[:4]


def test_leaving_an_atom_out(dialog):
    dialog.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    QApplication.processEvents()
    assert dialog.included() == [1, 2, 3, 4, 5]
    assert dialog.preview.toPlainText().startswith("5\n")


def test_numbering_by_clicks(dialog):
    dialog.pick_check.setChecked(True)
    dialog._picked(3)
    dialog._picked(1)
    dialog._picked(3)  # has its number already
    assert dialog.order == [3, 1, 0, 2, 4, 5]


def test_references_by_hand(dialog):
    dialog.select_preset("ORCA Z-Matrix (* int)")
    dialog.table.item(5, 8).setText("4")
    QApplication.processEvents()
    chosen = dialog.references[5]
    assert chosen[2] == 3
    dialog.table.item(2, 6).setText("6")  # below the atom
    QApplication.processEvents()
    assert 2 not in dialog.references and "above it" in dialog.message.text()
    dialog._reorder(dialog.order[::-1])
    assert dialog.references == {} and "reset" in dialog.message.text()


def test_typed_tags(dialog):
    dialog.tags.set_columns([])
    dialog.tags.edited.emit()
    words(dialog, 'symbol -x y foo "a b" z ')
    assert dialog.tags.columns() == ["symbol", "-x", "y", "text:a b", "z"]
    assert dialog.tags.unknown() == ["foo"]
    assert not dialog.save_button.isEnabled() and "foo" in dialog.message.text()
    assert not dialog.preset_save_as.isEnabled()
    box = dialog.tags.visualItemRect(dialog.tags.item(3))
    spot = box.center() - QPoint(8, 0)
    QTest.mouseDClick(dialog.tags.viewport(), Qt.MouseButton.LeftButton, pos=spot)
    assert dialog.tags.input.text() == "foo"
    dialog.tags.input.clear()
    assert dialog.save_button.isEnabled()
    QTest.keyClick(dialog.tags.input, Qt.Key.Key_Backspace)
    assert dialog.tags.columns() == ["symbol", "-x", "y", "text:a b"]


def test_enter_in_the_tags_presses_no_button(dialog):
    words(dialog, "mass")
    QTest.keyClick(dialog.tags.input, Qt.Key.Key_Return)
    assert dialog.isVisible() and dialog.layout_now["columns"][-1] == "mass"


def test_mouse_on_tags(dialog):
    def spot(n, right):
        box = dialog.tags.visualItemRect(dialog.tags.item(n))
        x = box.right() - 10 if right else box.left() + 10
        return QPoint(x, box.center().y())

    view, left = dialog.tags.viewport(), Qt.MouseButton.LeftButton
    QTest.mouseDClick(view, left, pos=spot(1, False))
    assert dialog.layout_now["columns"] == ["symbol", "-x", "y", "z"]
    QTest.mouseClick(view, left, pos=spot(0, True))
    assert dialog.layout_now["columns"] == ["-x", "y", "z"]


def test_help_lists_every_tag(dialog):
    from coordinate_exporter import layout as layouts

    dialog.show_help()
    table = dialog._help.table
    names = {table.item(n, 0).text() for n in range(table.rowCount())}
    assert names.issuperset(name for name, _ in layouts.FIELDS.values())


def test_presets(dialog, monkeypatch, qapp):
    from coordinate_exporter.gui import ExporterDialog

    monkeypatch.setattr(QInputDialog, "getText", lambda *a: ("Mine", True))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes
    )
    assert not dialog.preset_save.isEnabled()
    dialog.decimals.setValue(3)
    assert dialog.preset_box.currentText() == "XYZ (modified)"
    dialog.save_preset()  # a built-in one: asks for a name
    assert dialog.preset == "Mine" and dialog.presets["Mine"]["decimals"] == 3
    dialog.decimals.setValue(4)
    dialog.save_preset()
    other = ExporterDialog(dialog.context)
    assert other.preset == "Mine" and other.layout_now["decimals"] == 4
    other.close()
    dialog.delete_preset()
    assert dialog.preset == "XYZ" and settings.load()[2] == {}


def test_broken_settings_are_ignored(tmp_path):
    with open(settings.SETTINGS_FILE, "w", encoding="utf-8") as handle:
        handle.write('{"preset": 3, "presets": {"a": 1, "XYZ": {}}, "layout": []}')
    name, layout, presets = settings.load()
    assert name == "XYZ" and layout["header"] and presets == {}


def test_save_and_load(dialog, tmp_path, monkeypatch):
    path = tmp_path / "any.name"
    dialog.select_preset("MOPAC Z-Matrix")
    dialog._reorder(dialog.order[::-1])
    assert dialog.write(str(path)) and b"\r" not in path.read_bytes()
    dialog.references = {5: (0, 1, 2)}
    assert dialog.load_file(str(path))
    assert dialog.context.shown.startswith("6\n\nH ")
    assert dialog.order == list(range(6)) and dialog.references == {}
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a[2]))
    dialog.select_preset("CSV Table")
    assert not dialog.load_file(str(path)) and "Choose the preset" in warnings[0]


def test_follows_the_molecule(dialog):
    dialog._reorder(dialog.order[::-1])
    conformer = dialog.mol.GetConformer()
    conformer.SetAtomPosition(0, (9.0, 9.0, 9.0))
    dialog.follow_molecule()
    assert "9.000000" in dialog.preview.toPlainText() and dialog.order[0] == 5
    dialog.context.current_molecule = build("O")
    dialog.follow_molecule()
    assert dialog.order == [0, 1, 2]
    dialog.context.current_molecule = None
    dialog.follow_molecule()
    assert not dialog.save_button.isEnabled() and "no 3D" in dialog.message.text()


_ACTIONS = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction


def drop(view, point):
    """Drop what is selected in *view* at *point*, as at the end of a drag."""

    class Drop(QDropEvent):
        def source(self):
            return view

    data = view.model().mimeData(view.selectedIndexes())
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    event = Drop(point.toPointF(), _ACTIONS, data, left, none)
    view.dropEvent(event)
    assert event.dropAction() == Qt.DropAction.CopyAction


def test_drag_tags(dialog):
    tags = dialog.tags

    def side(n, right):
        box = tags.visualItemRect(tags.item(n))
        return QPoint(box.right() - 3 if right else box.left() + 3, box.center().y())

    tags.setCurrentRow(0)
    drop(tags, side(2, True))
    assert dialog.layout_now["columns"] == ["x", "y", "symbol", "z"]
    tags.setCurrentRow(3)
    drop(tags, side(0, False))
    assert dialog.layout_now["columns"] == ["z", "x", "y", "symbol"]
    tags.setCurrentRow(0)
    drop(tags, QPoint(5, 500))  # behind all
    assert dialog.layout_now["columns"] == ["x", "y", "symbol", "z"]


def test_drag_rows(dialog):
    table = dialog.table

    def spot(row, low):
        box = table.visualItemRect(table.item(row, 1))
        return QPoint(box.center().x(), box.bottom() - 2 if low else box.top() + 2)

    table.selectRow(0)
    drop(table, spot(3, True))
    assert dialog.order == [1, 2, 3, 0, 4, 5] and dialog.selected() == [0]
    table.selectRow(5)
    drop(table, spot(1, False))
    assert dialog.order == [1, 5, 2, 3, 0, 4] and table.rowCount() == 6
