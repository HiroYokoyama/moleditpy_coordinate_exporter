"""The window: order of the atoms, layout of the file, preview."""

import logging
import os

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import PLUGIN_NAME, PLUGIN_VERSION, ordering, settings
from . import layout as layouts
from .picking import AtomPicker
from .reader import MAX_BYTES, parse
from .widgets import AtomTable, TagEdit, TagHelp
from .writer import Atom, render
from .zmatrix import automatic_references, check_references

_LOG = logging.getLogger(__name__)
_HEADERS = ["No.", "Element", "Original", "X", "Y", "Z", "Ref 1", "Ref 2", "Ref 3"]
_REF = 6  # first column of the reference atoms
_FOLLOW_MS = 500


def elements():
    """The element symbols by atomic number."""
    from rdkit import Chem

    table = Chem.GetPeriodicTable()
    return ["X"] + [table.GetElementSymbol(n) for n in range(1, 119)]


class ExporterDialog(QDialog):
    def __init__(self, context, parent=None):
        super().__init__(parent)
        self.context = context
        self.opening = False  # the reset of the host is our own doing
        self.mol = None
        self.atoms = []  # by the index in the molecule
        self.bonds = {}
        self.order = []  # indices, in the order of the output
        self.excluded = set()
        self.references = {}  # chosen by hand: {index: (index, ...)}
        self.output = None
        self._seen = None
        self._filling = False
        self._help = None
        self.preset, self.layout_now, self.presets = settings.load()
        self.picker = AtomPicker(context, self._picked, self)
        self.setWindowTitle(f"{PLUGIN_NAME} (v{PLUGIN_VERSION})")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.resize(1080, 700)
        self._build()
        self._show_presets()
        self._show_layout()
        self.follow_molecule(force=True)
        self._timer = QTimer(self)
        self._timer.setInterval(_FOLLOW_MS)
        self._timer.timeout.connect(self.follow_molecule)
        self._timer.start()

    # --- building -----------------------------------------------------------------

    def _build(self):
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._build_atoms())
        splitter.addWidget(self._build_file())
        splitter.setSizes([500, 580])
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.load_button = self._button("Load File...", self.choose_file)
        self.load_button.setToolTip(
            "Open the molecule of a file that has the columns of this preset"
        )
        self.copy_button = self._button("Copy", self.copy)
        self.save_button = self._button("Save As...", self.save_file)
        row = QHBoxLayout()
        row.addWidget(self.load_button)
        row.addStretch()
        row.addWidget(self.copy_button)
        row.addWidget(self.save_button)
        row.addWidget(self._button("Close", self.close))
        main = QVBoxLayout(self)
        main.addWidget(splitter, 1)
        main.addWidget(self.message)
        main.addLayout(row)

    def _button(self, text, slot, tip=""):
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        button.setToolTip(tip)
        button.clicked.connect(lambda _=False: slot())
        return button

    def _build_atoms(self):
        box = QGroupBox("Atoms (order of the file; the molecule is not changed)", self)
        self.table = AtomTable(self)
        self.table.setColumnCount(len(_HEADERS))
        self.table.setHorizontalHeaderLabels(_HEADERS)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.setToolTip(
            "Drag rows to move them. Clear the box to leave an atom out. "
            "Ref 1 to 3 can be changed for a Z-matrix."
        )
        self.table.dropped.connect(self._rows_dropped)
        self.table.itemChanged.connect(self._cell_changed)
        moves = QHBoxLayout()
        for text, slot, tip in (
            ("Top", lambda: self._move_to(0), "Move the selected atoms to the top"),
            ("Up", lambda: self._step(-1), "Alt+Up"),
            ("Down", lambda: self._step(1), "Alt+Down"),
            ("Bottom", lambda: self._move_to(len(self.order)), "Move to the end"),
            ("Move to No...", self._ask_position, "Move the selected atoms"),
        ):
            moves.addWidget(self._button(text, slot, tip))
        sort = QPushButton("Sort", self)
        sort.setAutoDefault(False)
        menu = QMenu(sort)
        for text, slot in (
            ("Along Bonds (from the selected atom)", self._sort_bonds),
            ("Along Bonds, Hydrogens Last", self._sort_backbone),
            ("Hydrogens Behind Their Atom", self._sort_hydrogens),
            (
                "Hydrogens Last",
                lambda: self._reorder(ordering.hydrogens_last(self.order, self._z())),
            ),
            (
                "By Element, Heaviest First",
                lambda: self._reorder(ordering.by_element(self.order, self._z())),
            ),
            ("Reverse", lambda: self._reorder(self.order[::-1])),
            ("Original Order", lambda: self._reorder(sorted(self.order))),
        ):
            menu.addAction(text).triggered.connect(lambda _=False, s=slot: s())
        sort.setMenu(menu)
        moves.insertWidget(0, sort)
        use = QHBoxLayout()
        use.addWidget(
            self._button(
                "Only Selected", self._only_selected, "Leave out all other atoms"
            )
        )
        use.addWidget(self._button("All Atoms", self._all_atoms))
        self.reset_refs = self._button(
            "Automatic Refs", self._automatic, "Forget the references set by hand"
        )
        use.addWidget(self.reset_refs)
        use.addStretch()
        self.pick_check = QCheckBox("Number by clicking in 3D", self)
        self.pick_check.setToolTip(
            "Click the atoms in the 3D view in the order wanted: the first one becomes "
            "No. 1, the next one No. 2 and so on"
        )
        self.pick_check.toggled.connect(self._picking)
        self.label_check = QCheckBox("Show numbers in 3D", self)
        self.label_check.toggled.connect(lambda _: self._draw_labels())
        view = QHBoxLayout()
        view.addWidget(self.label_check)
        view.addWidget(self.pick_check)
        view.addStretch()
        column = QVBoxLayout(box)
        column.addLayout(moves)
        column.addWidget(self.table, 1)
        column.addLayout(use)
        column.addLayout(view)
        return box

    def _build_file(self):
        side = QWidget(self)
        box = QGroupBox("File layout (for saving and loading)", side)
        self.preset_box = QComboBox(self)
        self.preset_box.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.preset_box.setMinimumContentsLength(24)
        self.preset_box.activated.connect(self._preset_chosen)
        self.preset_save = self._button(
            "Save", self.save_preset, "Save the changes in this preset"
        )
        self.preset_delete = self._button("Delete", self.delete_preset)
        presets = QHBoxLayout()
        presets.addWidget(self.preset_box, 1)
        presets.addWidget(self.preset_save)
        self.preset_save_as = self._button(
            "Save As...", self.save_preset_as, "Save as a new preset"
        )
        presets.addWidget(self.preset_save_as)
        presets.addWidget(self.preset_delete)
        self.tags = TagEdit(self)
        self.tags.edited.connect(self._layout_edited)
        self.add_button = QPushButton("Add", self)
        self.add_button.setAutoDefault(False)
        self.add_button.setMenu(self.tags.menu(self.add_button))
        columns = QHBoxLayout()
        columns.addWidget(self.tags, 1)
        buttons = QVBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self._button("Help", self.show_help, "What the tags mean"))
        buttons.addStretch()
        columns.addLayout(buttons)
        self.choices = {}
        for key, names in layouts.CHOICES.items():
            combo = QComboBox(self)
            for value, name in names.items():
                combo.addItem(name if isinstance(name, str) else name[0], value)
            combo.activated.connect(self._layout_edited)
            self.choices[key] = combo
        self.decimals = QSpinBox(self)
        self.decimals.setRange(1, 12)
        self.decimals.valueChanged.connect(self._layout_edited)
        self.variables = QCheckBox("Values as variables (R2, A3, D4)", self)
        self.variables.toggled.connect(self._layout_edited)
        self.ending = QLineEdit(self)
        self.ending.setMaximumWidth(80)
        self.ending.setToolTip("Suggested when saving; any other name can be typed")
        self.ending.editingFinished.connect(self._layout_edited)
        self.ends = {}
        for key in ("header", "footer"):
            edit = QPlainTextEdit(self)
            edit.setFixedHeight(46)
            edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            edit.setToolTip("{count} is the number of atoms, {formula} the formula")
            edit.textChanged.connect(self._layout_edited)
            self.ends[key] = edit
        numbers = QHBoxLayout()
        for text, widget in (
            ("Unit", self.choices["unit"]),
            ("Decimals", self.decimals),
            ("Separator", self.choices["separator"]),
            ("File ending", self.ending),
        ):
            numbers.addWidget(QLabel(text, self))
            numbers.addWidget(widget)
        numbers.addStretch()
        self.zmatrix_row = QWidget(self)
        zmatrix = QHBoxLayout(self.zmatrix_row)
        zmatrix.setContentsMargins(0, 0, 0, 0)
        zmatrix.addWidget(self.variables)
        zmatrix.addWidget(QLabel("Missing values of atoms 1 to 3", self))
        zmatrix.addWidget(self.choices["empty"])
        zmatrix.addStretch()
        form = QFormLayout(box)
        form.addRow("Preset", presets)
        form.addRow("Columns", columns)
        form.addRow(numbers)
        form.addRow(self.zmatrix_row)
        form.addRow("Lines before", self.ends["header"])
        form.addRow("Lines after", self.ends["footer"])
        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setFont(
            QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        )
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(box)
        column.addWidget(QLabel("Preview", self))
        column.addWidget(self.preview, 1)
        return side

    def show_help(self):
        if self._help is None:
            self._help = TagHelp(self)
        self._help.show()
        self._help.raise_()

    # --- presets and layout ----------------------------------------------------------

    def _known(self):
        return {**layouts.BUILT_IN, **self.presets}

    def _modified(self):
        return self.layout_now != self._known()[self.preset]

    def _show_presets(self):
        self.preset_box.clear()
        for name in self._known():
            changed = name == self.preset and self._modified()
            self.preset_box.addItem(name + (" (modified)" if changed else ""), name)
        self.preset_box.insertSeparator(len(layouts.BUILT_IN))
        self.preset_box.setCurrentIndex(self.preset_box.findData(self.preset))
        self.preset_delete.setEnabled(self.preset in self.presets)
        unknown = bool(self.tags.unknown())
        self.preset_save.setEnabled(self._modified() and not unknown)
        self.preset_save_as.setEnabled(not unknown)

    def _show_layout(self):
        """Put the current layout into the widgets."""
        now, self._filling = self.layout_now, True
        try:
            self.tags.set_columns(now["columns"])
            for key, combo in self.choices.items():
                combo.setCurrentIndex(combo.findData(now[key]))
            self.decimals.setValue(now["decimals"])
            self.variables.setChecked(now["variables"])
            self.ending.setText(now["ending"])
            for key, edit in self.ends.items():
                edit.setPlainText(now[key])
        finally:
            self._filling = False
        self.zmatrix_row.setVisible(layouts.is_zmatrix(now))

    def _layout_edited(self, *_):
        if self._filling:
            return
        self.layout_now = layouts.sanitize(
            {
                "columns": self.tags.columns(),
                "decimals": self.decimals.value(),
                "variables": self.variables.isChecked(),
                "ending": self.ending.text().strip(),
                **{key: combo.currentData() for key, combo in self.choices.items()},
                **{key: edit.toPlainText() for key, edit in self.ends.items()},
            }
        )
        self.zmatrix_row.setVisible(layouts.is_zmatrix(self.layout_now))
        self._show_presets()
        self.refresh()

    def _preset_chosen(self, _index):
        self.select_preset(self.preset_box.currentData())

    def select_preset(self, name):
        self.preset = name
        self.layout_now = layouts.sanitize(self._known()[name])
        self._show_layout()
        self._show_presets()
        self.refresh()

    def _store(self, name):
        self.presets[name] = layouts.sanitize(self.layout_now)
        self.preset = name
        self._show_presets()
        self._write_settings(f"Preset {name} saved.")

    def _write_settings(self, done):
        error = settings.save(self.preset, self.layout_now, self.presets)
        self.message.setText(
            f"The presets could not be saved: {error}" if error else done
        )

    def save_preset(self):
        if self.preset in self.presets:
            self._store(self.preset)
        else:  # the ones that come with the plugin stay as they are
            self.save_preset_as()

    def save_preset_as(self):
        suggested = self.preset if self.preset in self.presets else f"My {self.preset}"
        text, accepted = QInputDialog.getText(
            self,
            "Save Preset",
            "Name of the preset:",
            QLineEdit.EchoMode.Normal,
            suggested,
        )
        if not accepted:
            return
        name = layouts.preset_name(text)
        if not name:
            QMessageBox.information(
                self, "Save Preset", "Enter a name that no built-in preset has."
            )
            return
        if name in self.presets and name != self.preset:
            answer = QMessageBox.question(
                self, "Save Preset", f"Replace the preset {name}?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._store(name)

    def delete_preset(self):
        if self.preset not in self.presets:
            return
        answer = QMessageBox.question(
            self, "Delete Preset", f"Delete the preset {self.preset}?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            name = self.preset
            del self.presets[name]
            self.select_preset(layouts.FIRST)
            self._write_settings(f"Preset {name} deleted.")

    # --- molecule and order ----------------------------------------------------------

    def follow_molecule(self, force=False):
        """Take over the molecule of the host if it has changed.

        The order stays while the atoms and bonds are the same, as after moving an atom.
        """
        mol = self.context.current_molecule
        positions = None
        if mol is not None and mol.GetNumConformers():
            positions = mol.GetConformer().GetPositions()
        key = None if positions is None else (mol, positions.tobytes())
        same = (
            self._seen is not None
            and key is not None
            and self._seen[0] is mol
            and self._seen[1] == key[1]
        )
        if not force and (same or (key is None and self._seen is None)):
            if self.label_check.isChecked() and self.picker.labels_gone():
                self._draw_labels()
            return
        self._seen, self.mol = key, mol
        old = ([(a.symbol, a.number) for a in self.atoms], self.bonds)
        self.atoms, self.bonds = [], {}
        if positions is not None:
            for atom, point in zip(mol.GetAtoms(), positions):
                index = atom.GetIdx()
                symbol = atom.GetSymbol()
                if atom.HasProp("custom_symbol"):
                    symbol = atom.GetProp("custom_symbol").strip() or symbol
                symbol = "X" if symbol == "*" else "".join(symbol.split())
                self.atoms.append(
                    Atom(
                        symbol,
                        atom.GetAtomicNum(),
                        tuple(map(float, point)),
                        index + 1,
                        atom.GetMass(),
                        atom.GetFormalCharge(),
                    )
                )
                self.bonds[index] = {x.GetIdx() for x in atom.GetNeighbors()}
        if old != ([(a.symbol, a.number) for a in self.atoms], self.bonds):
            self.order = list(range(len(self.atoms)))
            self.excluded, self.references = set(), {}
            self._pick_position = 0
        self.refresh()

    def _z(self):
        return [atom.number for atom in self.atoms]

    def included(self):
        return [i for i in self.order if i not in self.excluded]

    def selected(self):
        rows = {index.row() for index in self.table.selectionModel().selectedRows()}
        return [self.order[row] for row in sorted(rows) if row < len(self.order)]

    def _reorder(self, order):
        """Use *order*; the selected atoms stay selected."""
        chosen = self.selected()
        self.order = list(order)
        dropped = self._drop_references()
        self.refresh()
        self._select(chosen)
        if dropped:
            self._note(
                "References set by hand were reset where the atom is no longer above."
            )

    def _drop_references(self):
        """Forget manual references that the present order does not allow."""
        place = {atom: n for n, atom in enumerate(self.included())}
        bad = []
        for atom, refs in self.references.items():
            try:
                check_references(place[atom], tuple(place[x] for x in refs))
            except (KeyError, ValueError):
                bad.append(atom)
        for atom in bad:
            del self.references[atom]
        return bad

    def _select(self, atoms):
        self.table.clearSelection()
        model, rows = (
            self.table.selectionModel(),
            {a: n for n, a in enumerate(self.order)},
        )
        flags = model.SelectionFlag.Select | model.SelectionFlag.Rows
        for atom in atoms:
            if atom in rows:
                model.select(self.table.model().index(rows[atom], 0), flags)
        if atoms and atoms[0] in rows:
            self.table.scrollToItem(self.table.item(rows[atoms[0]], 0))

    def _rows_dropped(self, row):
        self._reorder(ordering.move(self.order, self.selected(), row))

    def _move_to(self, row):
        self._reorder(ordering.move(self.order, self.selected(), row))

    def _step(self, direction):
        self._reorder(ordering.step(self.order, self.selected(), direction))

    def _ask_position(self):
        chosen = self.selected()
        if not chosen:
            self._note("Select one or more atoms in the table first.")
            return
        last = len(self.order) - len(chosen) + 1
        number, accepted = QInputDialog.getInt(
            self,
            "Move Atoms",
            f"New number of the first one (1 to {last}):",
            1,
            1,
            last,
        )
        if accepted:
            self._place(chosen, number - 1)

    def _place(self, atoms, position):
        """Give *atoms* the places from *position* on."""
        rest = [i for i in self.order if i not in set(atoms)]
        self._reorder(rest[:position] + list(atoms) + rest[position:])

    def _sort_bonds(self):
        chosen = self.selected()
        start = chosen[0] if chosen else None
        self._reorder(ordering.along_bonds(self.order, self._z(), self.bonds, start))

    def _sort_backbone(self):
        self._sort_bonds()
        self._reorder(ordering.hydrogens_last(self.order, self._z()))

    def _sort_hydrogens(self):
        self._reorder(
            ordering.hydrogens_after_parent(self.order, self._z(), self.bonds)
        )

    def _only_selected(self):
        chosen = self.selected()
        if not chosen:
            self._note("Select one or more atoms in the table first.")
            return
        self.excluded = set(self.order) - set(chosen)
        self._reorder(self.order)

    def _all_atoms(self):
        self.excluded = set()
        self._reorder(self.order)

    def _automatic(self):
        self.references = {}
        self.refresh()

    def _picking(self, active):
        self._pick_position = 0
        self.picker.set_active(active)
        if active:
            self.label_check.setChecked(True)
            self._note("Click atom No. 1 in the 3D view.")
        else:
            self._show_notes()

    def _picked(self, atom):
        if atom >= len(self.order):
            return
        if atom in self.order[: self._pick_position]:
            self._note(f"This atom already is No. {self.order.index(atom) + 1}.")
            return
        self.excluded.discard(atom)
        self._place([atom], self._pick_position)
        self._pick_position += 1
        self._select([atom])
        if self._pick_position >= len(self.order):
            self.pick_check.setChecked(False)
        else:
            self._note(f"Click atom No. {self._pick_position + 1} in the 3D view.")

    # --- table ---------------------------------------------------------------------

    def _current_references(self):
        """Reference atoms of the included atoms, as positions in the output."""
        atoms = self.included()
        place = {atom: n for n, atom in enumerate(atoms)}
        bonds = {
            n: {place[x] for x in self.bonds[atom] if x in place}
            for n, atom in enumerate(atoms)
        }
        refs = None
        if layouts.is_zmatrix(self.layout_now):
            refs = automatic_references([self.atoms[i].point for i in atoms], bonds)
            for atom, chosen in self.references.items():
                refs[place[atom]] = tuple(place[x] for x in chosen)
        return atoms, bonds, refs

    def _cell_changed(self, item):
        if self._filling:
            return
        atom = self.order[item.row()]
        if item.column() == 0:
            if item.checkState() == Qt.CheckState.Checked:
                self.excluded.discard(atom)
            else:
                self.excluded.add(atom)
            # Later: the table must not be refilled while it reports the change.
            QTimer.singleShot(0, self, lambda: self._reorder(self.order))
        elif item.column() >= _REF:
            row = item.row()
            QTimer.singleShot(0, self, lambda: self._reference_edited(row))

    def _reference_edited(self, row):
        atoms = self.included()
        atom = self.order[row]
        position = atoms.index(atom)
        try:
            refs = tuple(
                int(self.table.item(row, _REF + k).text()) - 1
                for k in range(min(position, 3))
            )
            check_references(position, refs)
        except ValueError as exc:
            self.refresh()
            text = str(exc)
            self._note(text if text.startswith(("Atom", "The")) else "Enter a number.")
            return
        self.references[atom] = tuple(atoms[x] for x in refs)
        self.refresh()

    def _fill_table(self, atoms, refs):
        place = {atom: n for n, atom in enumerate(atoms)}
        fixed = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        fixed |= Qt.ItemFlag.ItemIsDragEnabled
        self._filling = True
        try:
            self.table.setRowCount(len(self.order))
            for row, index in enumerate(self.order):
                atom, number = self.atoms[index], place.get(index)
                chain = refs[number] if refs and number is not None else ()
                cells = [
                    "" if number is None else str(number + 1),
                    atom.symbol,
                    str(atom.original),
                    *(f"{x:.4f}" for x in atom.point),
                    *(str(x + 1) for x in chain),
                ]
                for column in range(len(_HEADERS)):
                    text = cells[column] if column < len(cells) else ""
                    item = QTableWidgetItem(text)
                    flags = fixed
                    if column == 0:
                        flags |= Qt.ItemFlag.ItemIsUserCheckable
                    elif column >= _REF and text:
                        flags |= Qt.ItemFlag.ItemIsEditable
                        if index in self.references:
                            font = item.font()
                            font.setBold(True)
                            item.setFont(font)
                    item.setFlags(flags)
                    if column == 0:
                        item.setCheckState(
                            Qt.CheckState.Unchecked
                            if number is None
                            else Qt.CheckState.Checked
                        )
                    if column > 2:
                        item.setTextAlignment(
                            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        )
                    self.table.setItem(row, column, item)
            for column in range(_REF, len(_HEADERS)):
                self.table.setColumnHidden(column, refs is None)
        finally:
            self._filling = False
        self.reset_refs.setVisible(refs is not None)
        self.reset_refs.setEnabled(bool(self.references))

    # --- output --------------------------------------------------------------------

    def refresh(self):
        """Table, preview, labels and messages for the present state."""
        self.output, self._problem = None, ""
        atoms, bonds, refs = self._current_references()
        self._fill_table(atoms, refs)
        if not self.atoms:
            self._problem = "There is no 3D structure. Make one or load a file."
        elif self.tags.unknown():
            self._problem = (
                f"Unknown tag: {', '.join(self.tags.unknown())}. Double-click it to "
                "correct it, or remove it. Help lists all tags."
            )
        else:
            try:
                self.output = render(
                    [self.atoms[i] for i in atoms], self.layout_now, bonds, refs
                )
            except ValueError as exc:
                self._problem = str(exc)
        self.preview.setPlainText(self.output.text if self.output else "")
        self.copy_button.setEnabled(self.output is not None)
        self.save_button.setEnabled(self.output is not None)
        self._show_notes()
        if self.label_check.isChecked():
            self._draw_labels()

    def _show_notes(self):
        self.message.setText(
            "\n".join(self.output.notes) if self.output else self._problem
        )

    def _note(self, text):
        self.message.setText(text)

    def _draw_labels(self):
        atoms = self.included() if self.label_check.isChecked() else []
        self.picker.show_labels(
            [self.atoms[i].point for i in atoms],
            [str(n + 1) for n in range(len(atoms))],
        )

    def copy(self):
        self.follow_molecule()
        if self.output:
            QApplication.clipboard().setText(self.output.text)
            self._note("Copied.")

    def _directory(self):
        path = self.context.get_current_file()
        return os.path.dirname(path) if path else ""

    def save_file(self):
        self.follow_molecule()
        if self.output is None:
            return
        current = self.context.get_current_file()
        stem = (
            os.path.splitext(os.path.basename(current))[0] if current else "structure"
        )
        ending = self.layout_now["ending"]
        ending = "." + ending.lstrip(".") if ending.strip(".") else ""
        # Any name and ending is taken as typed, so no filter that would add one.
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Coordinates",
            os.path.join(self._directory(), stem + ending),
            "All files (*)",
        )
        if path:
            self.write(path)

    def write(self, path):
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(self.output.text)
        except OSError as exc:
            QMessageBox.warning(self, PLUGIN_NAME, f"The file was not saved:\n{exc}")
            return False
        self._note(f"Saved {os.path.basename(path)}.")
        return True

    # --- loading -------------------------------------------------------------------

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Load File with the Preset {self.preset}",
            self._directory(),
            "All files (*)",
        )
        if path:
            self.load_file(path)

    def load_file(self, path):
        """Show the molecule of *path*, read with the present layout, in the host."""
        if self.tags.unknown():
            self.refresh()
            return False
        name = os.path.basename(path)
        try:
            if os.path.getsize(path) > MAX_BYTES:
                raise ValueError("The file is too large.")
            with open(path, encoding="utf-8", errors="replace") as handle:
                atoms, notes = parse(handle.read(), self.layout_now, elements())
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self,
                PLUGIN_NAME,
                f"{name} could not be read with the preset {self.preset}:\n\n{exc}\n\n"
                "Choose the preset that has the columns of the file.",
            )
            return False
        lines = [f"{s} {x:.10f} {y:.10f} {z:.10f}" for s, x, y, z in atoms]
        text = "\n".join([str(len(atoms)), "", *lines]) + "\n"
        self.opening = True
        try:
            # The host asks about unsaved changes and the charge, and finds the bonds.
            mol = self.context.get_main_window().io_manager.show_xyz_data(text, name)
        finally:
            self.opening = False
        if mol is None:
            self._note(f"{name} was not opened.")
            return False
        self.context.reset_3d_camera()
        self.atoms = []  # a new molecule: the order of the last one is over
        self.follow_molecule(force=True)
        self._note("\n".join([f"Loaded {name}: {len(atoms)} atoms.", *notes]))
        return True

    # --- window --------------------------------------------------------------------

    def keyPressEvent(self, event):
        steps = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}
        if (
            event.modifiers() == Qt.KeyboardModifier.AltModifier
            and event.key() in steps
        ):
            self._step(steps[event.key()])
            return
        super().keyPressEvent(event)

    def event(self, event):
        # Coordinates or labels edited in place, by another plugin for example.
        if event.type() == QEvent.Type.WindowActivate and self._ready():
            self.follow_molecule()
        return super().event(event)

    def _ready(self):
        return hasattr(self, "_timer")

    def done(self, result):
        """Esc, Close and the title bar all end here or in closeEvent."""
        self._finish()
        super().done(result)

    def closeEvent(self, event):
        self._finish()
        super().closeEvent(event)

    def _finish(self):
        if not self._timer.isActive():
            return
        self._timer.stop()
        self.pick_check.setChecked(False)
        self.label_check.setChecked(False)
        settings.save(self.preset, self.layout_now, self.presets)
