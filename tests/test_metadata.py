import coordinate_exporter as plugin


class Context:
    def __init__(self):
        self.exports, self.menus, self.reset, self.window = [], [], None, None

    def add_export_action(self, label, callback):
        self.exports.append(label)

    def add_menu_action(self, path, callback, **_):
        self.menus.append(path)

    def register_document_reset_handler(self, callback):
        self.reset = callback

    def get_window(self, _name):
        return self.window


def test_metadata():
    assert plugin.PLUGIN_NAME == "Coordinate Exporter"
    assert plugin.PLUGIN_VERSION.count(".") == 2
    assert plugin.PLUGIN_LICENSE == "LGPL-3.0-or-later"


def test_registration_and_reset():
    context = Context()
    plugin.initialize(context)
    assert context.exports == ["Coordinates or Z-Matrix..."]
    assert context.menus == ["File/Import/Coordinates or Z-Matrix..."]
    context.reset()  # without a window

    class Window:
        opening, closed = False, 0

        def close(self):
            self.closed += 1

    context.window = window = Window()
    window.opening = True  # our own loading empties the document
    context.reset()
    assert window.closed == 0
    window.opening = False
    context.reset()
    assert window.closed == 1
