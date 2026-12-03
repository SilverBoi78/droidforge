import pytest

from droidforge_devkit import ui
from droidforge_devkit.kit import input_text_chunks

from .conftest import PKG, UI_XML


@pytest.fixture
def elements():
    return ui.parse(UI_XML)


def test_parse_and_describe(elements):
    mine = ui.visible_to_agent(elements, PKG)
    lines = ui.describe(mine, scale=0.4)
    text = "\n".join(lines)
    # (x, y) centers in screenshot pixels: Calculate is at (800, 1475) on screen → ×0.4
    assert 'Button "Calculate" id=calc at (320, 590) size 160x60 [clickable]' in text
    assert 'EditText "" id=amount' in text and "focused" in text
    assert 'CheckBox "Round up" id=round' in text and "not checked" in text
    assert "LinearLayout" not in text  # plain containers aren't listed
    assert "secret message" not in text  # other apps stay hidden


def test_app_bounds(elements):
    assert ui.app_bounds(elements, PKG) == (0, 0, 1600, 2560)
    assert ui.app_bounds(elements, "com.nothing") is None


def test_find(elements):
    mine = ui.visible_to_agent(elements, PKG)
    assert [e.text for e in ui.find(mine, "calculate")] == ["Calculate"]
    assert [e.rid for e in ui.find(mine, "amount")] == ["amount"]  # by id
    assert [e.text for e in ui.find(mine, "  round   UP ")] == ["Round up"]
    assert [e.text for e in ui.find(mine, "droidforge")] == ["Hello, droidforge!"]  # contains
    assert len(ui.find(mine, "c")) > 1  # ambiguous
    assert ui.find(mine, "nope") == [] and ui.find(mine, "") == []


def test_find_prefers_the_one_clickable_match():
    xml = UI_XML.replace('text="Hello, droidforge!"', 'text="Calculate"')
    mine = ui.visible_to_agent(ui.parse(xml), PKG)
    assert [e.cls.rsplit(".", 1)[-1] for e in ui.find(mine, "Calculate")] == ["Button"]


def test_bad_xml():
    with pytest.raises(ui.UiError):
        ui.parse("<hierarchy><node")


def test_coordinates_round_trip():
    assert ui.to_screen(320, 0.4) == 800
    assert ui.to_image(800, 0.4) == 320


@pytest.mark.parametrize("line, chunks", [
    ("hello", ["hello"]),
    ("a b", ["a%sb"]),
    ("50% off", ["50%%soff"]),  # Android types this back as "50% off"
    ("100%s", ["100", "%", "s"]),  # a real "%s" is typed in pieces
    ("", []),
])
def test_input_text_chunks(line, chunks):
    assert input_text_chunks(line) == chunks
