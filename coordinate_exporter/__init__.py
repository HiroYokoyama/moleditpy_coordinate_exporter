"""Plugin entry points and metadata for the Coordinate Exporter plugin."""

import logging

PLUGIN_NAME = "Coordinate Exporter"
PLUGIN_VERSION = "0.1.0"
PLUGIN_AUTHOR = "HiroYokoyama"
PLUGIN_DESCRIPTION = (
    "Writes the 3D structure as Cartesian coordinates or as a Z-matrix (Gaussian, GAMESS, "
    "ORCA, MOPAC) to any text file. The atoms can be reordered first, and the columns are "
    "arranged as tags and saved as presets. Reads such files back with the same presets."
)
PLUGIN_CATEGORY = "Export"
PLUGIN_TAGS = ["File", "Utility"]
PLUGIN_DEPENDENCIES = []
PLUGIN_OPTIONAL_DEPENDENCIES = []
PLUGIN_SUPPORTED_MOLEDITPY_VERSION = ">=5.0.0, <6.0.0"
PLUGIN_SUPPORTED_PYTHON_VERSION = ">=3.9"
PLUGIN_LICENSE = "LGPL-3.0-or-later"

WINDOW_ID = "coordinate_exporter"
_LOG = logging.getLogger(__name__)


def _open_window(context):
    """Show the window, reusing an open one."""
    from .gui import ExporterDialog

    window = context.get_window(WINDOW_ID)
    if window is None or not window.isVisible():
        window = ExporterDialog(context, context.get_main_window())
        context.register_window(WINDOW_ID, window)
    window.show()
    window.raise_()
    window.activateWindow()
    return window


def initialize(context):
    """Register the export and import entries and the reset handler."""

    def handle_reset():
        window = context.get_window(WINDOW_ID)
        try:
            if window is not None and not window.opening:
                window.close()
        except RuntimeError as exc:  # the Qt object is already gone
            _LOG.warning("Coordinate Exporter: closing on reset failed: %s", exc)

    context.register_document_reset_handler(handle_reset)
    context.add_export_action(
        "Coordinates or Z-Matrix...", lambda: _open_window(context)
    )
    context.add_menu_action(
        "File/Import/Coordinates or Z-Matrix...",
        lambda: _open_window(context).choose_file(),
    )
