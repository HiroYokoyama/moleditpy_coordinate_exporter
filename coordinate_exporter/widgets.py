"""The columns as movable tags, and the table whose rows can be dragged."""

import re

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from . import layout as layouts

_COLUMN = Qt.ItemDataRole.UserRole
_UNKNOWN = "?:"  # a typed word that is no column; never leaves this module
#: Qt starts an internal drag only with Move, and a drop must be able to answer Copy.
_ACTIONS = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
_CROSS = 18  # width of the x in a tag
_INPUT = 150  # least width of the input behind the last tag
_WORDS = re.compile(r"""\"[^\"]*\"|'[^']*'|\S+""")
HINT = (
    "Drag a tag to move the column. A double click or the minus key changes the sign "
    "of X, Y, Z and Dihedral. \u00d7 or Delete removes a column."
)


def _unknown(column):
    """The word of a red tag, or None."""
    return column[len(_UNKNOWN) :] if column.startswith(_UNKNOWN) else None


class _TagDelegate(QStyledItemDelegate):
    """Draws an item as a rounded tag with an x: blue, or red for an unknown word."""

    def sizeHint(self, option, index):
        width = option.fontMetrics.horizontalAdvance(index.data()) + _CROSS + 20
        return QSize(width, option.fontMetrics.height() + 12)

    def paint(self, painter, option, index):
        unknown = _unknown(index.data(_COLUMN)) is not None
        color = QColor("#cf222e" if unknown else "#0969da")
        light = QColor("#ffebe9" if unknown else "#ddf4ff")
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        box = option.rect.adjusted(2, 2, -3, -3)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 1.4))
        painter.setBrush(color if selected else light)
        painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        painter.setPen(QColor("white") if selected else color)
        painter.drawText(
            box.adjusted(9, 0, -_CROSS, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            index.data(),
        )
        painter.drawText(
            QRect(box.right() - _CROSS, box.top(), _CROSS - 4, box.height()),
            Qt.AlignmentFlag.AlignCenter,
            "\u00d7",
        )
        painter.restore()


class _TagInput(QLineEdit):
    """The typing place behind the last tag. A space ends the word."""

    def __init__(self, tags):
        super().__init__(tags.viewport())
        self._tags = tags
        self.setFrame(False)
        self.setStyleSheet("background: transparent; border: none;")
        self.setPlaceholderText("Type a tag, then Space")
        completer = QCompleter([*layouts.FIELDS, *layouts.ALIASES], self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        # Later: the completer writes the word into the field after this signal.
        completer.activated.connect(lambda _: QTimer.singleShot(0, self, self.commit))
        self.setCompleter(completer)

    def commit(self):
        """Turn what is typed or pasted into tags."""
        words = _WORDS.findall(self.text())
        self.clear()
        for word in words:
            self._tags.add_typed(word)

    def keyPressEvent(self, event):
        key, char, word = event.key(), event.text(), self.text()
        in_quotes = word[:1] in ("'", '"') and (len(word) < 2 or word[-1] != word[0])
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()  # and not a button of the window
        elif key == Qt.Key.Key_Backspace and not word:
            self._tags.remove_last()
        elif char == " " and not in_quotes:
            self.commit()
        else:
            super().keyPressEvent(event)


class TagEdit(QListWidget):
    """The columns of a layout as tags, with a place to type behind the last one."""

    edited = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSpacing(1)
        self.setItemDelegate(_TagDelegate(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setToolTip(HINT)
        self._crossed = None  # the tag whose x is pressed
        self.input = _TagInput(self)
        self._place_input()

    # --- contents --------------------------------------------------------------------

    def _all(self):
        return [self.item(n).data(_COLUMN) for n in range(self.count())]

    def columns(self):
        return [x for x in self._all() if _unknown(x) is None]

    def unknown(self):
        """The typed words that are no columns (shown in red)."""
        return [_unknown(x) for x in self._all() if _unknown(x) is not None]

    def set_columns(self, columns):
        self.clear()
        for column in columns:
            self._insert(self.count(), column)
        self._arrange()

    def _insert(self, row, column):
        word = _unknown(column)
        item = QListWidgetItem(layouts.tag(column) if word is None else word)
        item.setData(_COLUMN, column)
        name = layouts.split(column)[1]
        if word is not None:
            item.setToolTip("There is no such tag. A double click edits it.")
        elif name in layouts.FIELDS:
            item.setToolTip(layouts.FIELDS[name][1])
        # Without this a tag dropped on another one would replace it.
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
        self.insertItem(row, item)

    def _changed(self):
        self._arrange()
        self.edited.emit()

    def add(self, column):
        """Put *column* behind the selected tag, or at the end."""
        if self.count() >= layouts.MAX_COLUMNS:
            return
        chosen = self.selectedItems()
        row = self.row(chosen[0]) + 1 if chosen else self.count()
        self._insert(row, column)
        self.setCurrentRow(row)
        self._changed()

    def add_typed(self, text):
        """Add the tag for a typed word at the end; an unknown word becomes a red one."""
        if self.count() < layouts.MAX_COLUMNS:
            self._insert(self.count(), layouts.typed(text) or _UNKNOWN + text)
            self.clearSelection()
            self._changed()

    def remove(self, row):
        self.takeItem(row)
        self._changed()

    def remove_last(self):
        if self.count():
            self.remove(self.count() - 1)

    def turn(self, row):
        """Change the sign of the column at *row*, if it has one."""
        item = self.item(row)
        column = layouts.turned(item.data(_COLUMN)) if item else None
        if column is not None:
            item.setData(_COLUMN, column)
            item.setText(layouts.tag(column))
            self._changed()

    # --- arrangement -----------------------------------------------------------------

    def _arrange(self):
        self.doItemsLayout()
        self._place_input()

    def _place_input(self):
        """Put the input behind the last tag, or below it, and fit the height."""
        height = self.fontMetrics().height() + 12
        width = self.viewport().width()
        left, top = 4, 1
        if self.count():
            last = self.visualItemRect(self.item(self.count() - 1))
            left, top = last.right() + 4, last.top()
            if width - left < _INPUT:
                left, top = 4, last.bottom() + 3
        self.input.setGeometry(left, top, max(width - left - 2, 40), height)
        needed = top + self.verticalOffset() + height + 2 * self.frameWidth() + 4
        wanted = min(max(needed, 2 * height + 8), 5 * height)
        if wanted != self.height():
            self.setFixedHeight(wanted)

    def updateGeometries(self):
        super().updateGeometries()
        if hasattr(self, "input"):
            self._place_input()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self._place_input()

    # --- menus -----------------------------------------------------------------------

    def menu(self, parent):
        """The columns that can be added."""
        menu = QMenu(parent)

        def refill():
            menu.clear()
            present = {layouts.split(x)[1] for x in self.columns()}
            for column, (name, hint) in layouts.FIELDS.items():
                if column in layouts.GROUPS:
                    menu.addSection(layouts.GROUPS[column])
                action = menu.addAction(f"{name}  \u2014  {hint}")
                action.setEnabled(column == "flag" or column not in present)
                action.triggered.connect(lambda _=False, c=column: self.add(c))
            menu.addSection("Other")
            menu.addAction("Fixed text...").triggered.connect(self._add_text)

        menu.aboutToShow.connect(refill)
        return menu

    def _add_text(self):
        text, accepted = QInputDialog.getText(
            self, "Fixed Text", "Text for every line:"
        )
        if not accepted:
            return
        column = layouts.text_column(text)
        if column is None:
            QMessageBox.information(self, "Fixed Text", "Enter 1 to 200 characters.")
            return
        self.add(column)

    def contextMenuEvent(self, event):
        index = self.indexAt(event.pos())
        if not index.isValid():
            return
        row = index.row()
        menu = QMenu(self)
        sign = menu.addAction("Change Sign")
        sign.setEnabled(layouts.turned(self.item(row).data(_COLUMN)) is not None)
        remove = menu.addAction("Remove")
        chosen = menu.exec(event.globalPos())
        if chosen is sign:
            self.turn(row)
        elif chosen is remove:
            self.remove(row)

    # --- mouse and keys --------------------------------------------------------------

    def _on_cross(self, event, index):
        return event.position().x() > self.visualRect(index).right() - _CROSS - 3

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        index = self.indexAt(event.position().toPoint())
        crossed = index.isValid() and self._on_cross(event, index)
        self._crossed = index.row() if crossed else None
        if not index.isValid():
            self.clearSelection()
            self.input.setFocus()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        index = self.indexAt(event.position().toPoint())
        if (
            event.button() == Qt.MouseButton.LeftButton
            and index.isValid()
            and index.row() == self._crossed  # pressed there as well
            and self._on_cross(event, index)
        ):
            self.remove(index.row())

    def mouseDoubleClickEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if not index.isValid() or self._on_cross(event, index):
            return
        word = _unknown(self.item(index.row()).data(_COLUMN))
        if word is None:
            self.turn(index.row())
            return
        self.remove(index.row())
        self.input.setText(word)
        self.input.setFocus()

    def keyPressEvent(self, event):
        chosen = self.selectedItems()
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if chosen:
                self.remove(self.row(chosen[0]))
        elif event.text() == "-" and chosen:
            self.turn(self.row(chosen[0]))
        elif event.text().strip() and event.text().isprintable():
            self.input.setFocus()
            self.input.keyPressEvent(event)
        else:
            super().keyPressEvent(event)

    def _row_at(self, point):
        """The place between the tags that *point* is nearest to."""
        for n in range(self.count()):
            box = self.visualItemRect(self.item(n))
            if box.top() > point.y() or (
                box.bottom() >= point.y() and box.center().x() > point.x()
            ):
                return n
        return self.count()

    def startDrag(self, _actions):
        super().startDrag(_ACTIONS)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        # Not a move for Qt, which would delete the dragged tag afterwards.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        old, new = self.currentRow(), self._row_at(event.position().toPoint())
        new -= new > old
        if old >= 0 and new != old:
            self.insertItem(new, self.takeItem(old))
            self.setCurrentRow(new)
            self._changed()


class TagHelp(QDialog):
    """All tags with what they write."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tags")
        self.resize(620, 640)
        hint = QLabel(
            HINT
            + "\n\nNames can also be typed behind the last tag, without spaces and in "
            "any case. A space makes a tag of the word; an unknown word becomes a red tag. A double click on a red tag edits it.",
            self,
        )
        hint.setWordWrap(True)
        self.table = QTableWidget(0, 3, self)
        self.table.setHorizontalHeaderLabels(["Tag", "To type", "What it writes"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, (name, text) in layouts.FIELDS.items():
            if column in layouts.GROUPS:
                self._row(layouts.GROUPS[column])
            other = [x for x, target in layouts.ALIASES.items() if target == column]
            sign = f". -{column} changes the sign" if column in layouts.SIGNED else ""
            self._row(name, ", ".join([column, *other]), text + sign)
        self._row("Other")
        self._row(
            "Fixed text",
            '"text"  or a number',
            "The same text in every line; spaces are possible",
        )
        self._row("Lines before and after")
        self._row("Number of atoms", "{count}", "The number of atoms in the file")
        self._row("Formula", "{formula}", "The molecular formula")
        self.table.resizeColumnToContents(0)
        self.table.resizeColumnToContents(1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close.rejected.connect(self.close)
        column = QVBoxLayout(self)
        column.addWidget(hint)
        column.addWidget(self.table)
        column.addWidget(close)

    def _row(self, *texts):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, text in enumerate(texts):
            self.table.setItem(row, column, QTableWidgetItem(text))
        if len(texts) == 1:
            item = self.table.item(row, 0)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            self.table.setSpan(row, 0, 1, 3)


class AtomTable(QTableWidget):
    """A table that reports a drop of its rows instead of moving cells itself."""

    dropped = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDragDropOverwriteMode(False)
        self.setDropIndicatorShown(True)

    def startDrag(self, _actions):
        super().startDrag(_ACTIONS)

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        point = event.position().toPoint()
        index = self.indexAt(point)
        row = index.row() if index.isValid() else self.rowCount()
        if index.isValid() and point.y() > self.visualRect(index).center().y():
            row += 1
        # Not a move for Qt, which would delete the dragged rows afterwards.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.dropped.emit(row)
