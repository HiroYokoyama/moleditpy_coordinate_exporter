"""The last layout and the user's presets, kept in settings.json.

Folder plugins must use exactly ``settings.json``: the Plugin Installer keeps only
that name when it replaces the folder on an update.
"""

import json
import logging
import os

from . import layout as layouts

_LOG = logging.getLogger(__name__)
SETTINGS_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "settings.json"
)


def load():
    """(name of the selected preset, its layout as last edited, {name: layout})."""
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as exc:
        _LOG.warning("Coordinate Exporter: ignoring %s: %s", SETTINGS_FILE, exc)
        data = {}
    data = data if isinstance(data, dict) else {}
    saved = data.get("presets")
    presets = {}
    for name, values in (saved if isinstance(saved, dict) else {}).items():
        if layouts.preset_name(name) and isinstance(values, dict):
            presets[layouts.preset_name(name)] = layouts.sanitize(values)
    name = data.get("preset")
    known = {**layouts.BUILT_IN, **presets}
    if not isinstance(name, str) or name not in known:
        return layouts.FIRST, layouts.sanitize(known[layouts.FIRST]), presets
    current = data.get("layout")
    current = current if isinstance(current, dict) else known[name]
    return name, layouts.sanitize(current), presets


def save(name, layout, presets):
    """Write everything; the old file stays if this fails. Returns the error, or None."""
    temporary = SETTINGS_FILE + ".tmp"
    data = {"preset": name, "layout": layout, "presets": presets}
    try:
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(temporary, SETTINGS_FILE)
    except OSError as exc:
        _LOG.warning("Coordinate Exporter: saving %s failed: %s", SETTINGS_FILE, exc)
        return str(exc)
    return None
