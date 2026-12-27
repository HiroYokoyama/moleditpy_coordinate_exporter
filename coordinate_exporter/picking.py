"""Choosing atoms with a click in the 3D view, and numbers beside them.

Shortened from ``mixins.py`` of the ORCA Input Generator Pro plugin (HiroYokoyama,
LGPL-3.0-or-later).
"""

import logging

from PySide6.QtCore import QEvent, QObject, Qt

_LOG = logging.getLogger(__name__)
LABELS = "coordinate_exporter_labels"


class AtomPicker(QObject):
    """Calls *picked* with the index of the atom that is clicked while it is on."""

    def __init__(self, context, picked, parent):
        super().__init__(parent)
        self._context, self._picked = context, picked
        self._target = None
        self._labels = None

    def _view(self):
        view = getattr(self._context.get_main_window(), "view_3d_manager", None)
        return view if getattr(view, "plotter", None) is not None else None

    def set_active(self, active):
        if self._target is not None:
            self._target.removeEventFilter(self)
            self._target = None
        view = self._view()
        if active and view is not None:
            self._target = view.plotter.interactor
            self._target.installEventFilter(self)

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.MouseButton.LeftButton
        ):
            index = self._atom_at_cursor()
            if index is not None:
                self._picked(index)
                return True  # the click is used up; elsewhere it turns the view
        return super().eventFilter(obj, event)

    def _atom_at_cursor(self):
        view = self._view()
        if view is None:
            return None
        try:
            import numpy as np

            plotter = view.plotter
            x, y = plotter.interactor.GetEventPosition()
            plotter.picker.Pick(x, y, 0, plotter.renderer)
            positions = view.atom_positions_3d
            if positions is None or plotter.picker.GetActor() is not view.atom_actor:
                return None
            hit = np.array(plotter.picker.GetPickPosition())
            return int(np.argmin(np.linalg.norm(positions - hit, axis=1)))
        except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
            _LOG.warning("Coordinate Exporter: picking failed: %s", exc)
            return None

    def show_labels(self, points, texts):
        """Write *texts* at *points*; none removes the labels."""
        view = self._view()
        if view is None:
            return
        plotter = view.plotter
        if self._labels is not None:
            try:
                plotter.remove_actor(self._labels, render=not texts)
            except (AttributeError, RuntimeError, ValueError) as exc:
                _LOG.warning("Coordinate Exporter: removing labels failed: %s", exc)
            self._labels = None
        if texts:
            self._labels = plotter.add_point_labels(
                points,
                texts,
                name=LABELS,
                font_size=16,
                bold=True,
                text_color="black",
                always_visible=True,
                show_points=False,
                shape="rounded_rect",
                shape_color="white",
                shape_opacity=0.8,
                reset_camera=False,
            )

    def labels_gone(self):
        """Whether a redraw of the host has removed the labels."""
        view = self._view()
        return (
            view is not None
            and self._labels is not None
            and self._labels not in view.plotter.actors.values()
        )
