from nicegui import ui

from fpg_lab.ui.components import json_panel


def test_json_panel_creates_content_only_on_first_open():
    json_panel("Lazy diagnostics", {"room": "Kitchen"})
    panel = next(element for element in ui.context.client.elements.values()
                 if isinstance(element, ui.expansion) and element.text == "Lazy diagnostics")
    assert not panel.default_slot.children

    panel.open()
    code, = panel.default_slot.children
    assert '"room": "Kitchen"' in code.content
    panel.close()
    panel.open()
    assert panel.default_slot.children == [code]
    panel.delete()
