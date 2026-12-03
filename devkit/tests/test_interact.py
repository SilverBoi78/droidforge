"""M4: tapping, typing and reading the screen, and bringing Termux back on phones."""

import pytest

from droidforge_devkit.adb import DeviceError
from droidforge_devkit.project import ProjectError

from .conftest import PHONE, PKG, TERMUX

COMPONENT = f"{PKG}/{PKG}.MainActivity"
TERMUX_ACTIVITY = f"{TERMUX}/.app.TermuxActivity"


@pytest.fixture
def running(kit, device):
    """The app is built, installed and open."""
    kit.build()
    kit.install()
    kit.launch()
    device.calls.clear()
    return kit


# -- tablet or phone ---------------------------------------------------------------
def test_tablet_keeps_the_app_in_front(running, device):
    assert "753 dp wide (tablet)" in running.device_status()
    assert "the app stays in front" in running.device_status()
    running.tap(text="Calculate")
    assert TERMUX_ACTIVITY not in device.started()
    assert device.front == {PKG}


def test_phone_brings_termux_back_after_each_action(running, device):
    device.screen_size = PHONE
    status = running.device_status()
    assert "411 dp wide (phone)" in status and "Termux comes back" in status
    running.tap(text="Calculate")
    assert device.started() == [COMPONENT, TERMUX_ACTIVITY]  # app to the front, then Termux back
    assert device.front == {TERMUX}
    assert device.inputs == [["tap", "800", "1475"]]


def test_phone_launch_says_where_the_app_is(kit, device):
    device.screen_size = PHONE
    kit.build()
    kit.install()
    out = kit.launch()
    assert "running" in out and "Recents" in out
    assert device.started()[-1] == TERMUX_ACTIVITY


def test_setting_overrides_the_screen_size(running, device):
    running.cfg.return_to_termux = "on"
    running.key("BACK")
    assert device.started()[-1] == TERMUX_ACTIVITY
    device.calls.clear()
    device.screen_size = PHONE
    running.cfg.return_to_termux = "off"
    running.key("BACK")
    assert TERMUX_ACTIVITY not in device.started()


def test_nested_actions_share_one_trip(running, device):
    device.screen_size = PHONE
    with running.in_app():
        running.tap(text="Calculate")
        running.screenshot()
    assert device.started() == [COMPONENT, TERMUX_ACTIVITY]


def test_launch_without_restart_resumes_like_the_launcher(running, device):
    running.launch(restart=False)
    start = next(c[1] for c in device.calls if c[0] == "shell" and c[1].startswith("am start"))
    assert "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER" in start
    assert ["shell", f"am force-stop {PKG}"] not in device.calls


# -- reading the screen ------------------------------------------------------------
def test_ui_tree(running):
    running.screenshot()  # landscape 2560x1600 → scale 0.4
    out = running.ui_tree()
    assert 'Button "Calculate" id=calc at (320, 590)' in out
    assert "secret message" not in out and "Other apps' elements are hidden" in out


def test_ui_tree_when_the_app_is_not_on_screen(running, device):
    device.ui_xml = device.ui_xml.replace(f'package="{PKG}"', 'package="com.launcher"')
    assert "None of com.example.hello's elements are on screen" in running.ui_tree()


def test_scale_without_a_screenshot_comes_from_the_screen_size(running):
    # 2560 px longest side, default screenshot size 1024 → 0.4
    assert 'at (320, 590)' in running.ui_tree()


def test_screenshot_brings_the_app_forward_only_if_it_runs(kit, device):
    text, _ = kit.screenshot()
    assert "(Your app isn't running.)" in text
    assert device.started() == []


# -- input ---------------------------------------------------------------------------
def test_tap_by_coordinates(running, device):
    running.screenshot()
    assert running.tap(320, 590) == "Tapped at (320, 590)."
    assert device.inputs == [["tap", "800", "1475"]]


def test_tap_checks_coordinates(running):
    with pytest.raises(ValueError, match="between 0 and 1024"):
        running.tap(2000, 10)
    with pytest.raises(ValueError):
        running.tap(x=5)


def test_tap_ambiguous_or_missing_text(running):
    with pytest.raises(ValueError, match="elements match"):
        running.tap(text="c")
    with pytest.raises(ValueError, match="Nothing on screen matches"):
        running.tap(text="Pay now")


def test_tap_needs_a_running_app(kit, device):
    kit.build()
    kit.install()
    with pytest.raises(ProjectError, match="launch"):
        kit.tap(text="Calculate")
    assert device.inputs == []


def test_no_taps_into_another_app(running, device):
    device.stuck_front = {"com.other.chat"}
    with pytest.raises(DeviceError, match="won't tap or type"):
        running.tap(text="Calculate")
    assert device.inputs == []


def test_taps_into_permission_dialogs_are_fine(running, device):
    device.stuck_front = {"com.google.android.permissioncontroller"}
    running.tap(100, 100)
    assert device.inputs == [["tap", "250", "250"]]


def test_split_screen_with_termux_is_fine(running, device):
    device.stuck_front = {TERMUX, PKG}
    running.tap(100, 100)
    assert len(device.inputs) == 1


def test_tap_that_crashes_the_app(running, device):
    device.crash_on_input = True
    out = running.tap(text="Calculate")
    assert "NOT running" in out and "NullPointerException: boom" in out


def test_type_text(running, device):
    assert running.type_text("12 50\nok") == "Typed 8 characters into the focused field."
    assert device.inputs == [["text", "12%s50"], ["keyevent", "66"], ["text", "ok"]]


def test_type_text_limits(running):
    with pytest.raises(ValueError, match="ASCII"):
        running.type_text("café")
    with pytest.raises(ValueError):
        running.type_text("")
    with pytest.raises(ValueError, match="At most"):
        running.type_text("x" * 501)


def test_type_text_quotes_for_the_device_shell(running, device):
    running.type_text("a'b;rm -rf x")
    assert device.inputs == [["text", "a'b;rm%s-rf%sx"]]  # one argument, nothing run


def test_key(running, device):
    assert running.key("backspace", 3) == "Pressed DEL 3 times."
    assert running.key("KEYCODE_BACK") == "Pressed BACK."
    assert device.inputs == [["keyevent", "67", "67", "67"], ["keyevent", "4"]]
    with pytest.raises(ValueError, match="not allowed"):
        running.key("POWER")


def test_swipe(running, device):
    running.screenshot()
    out = running.swipe(direction="up")
    # center of the app (800, 1280), 30% of its height up and down
    assert device.inputs == [["swipe", "800", "2048", "800", "512", "300"]]
    assert out == "Swiped from (320, 819) to (320, 205) in 300 ms."
    device.inputs.clear()
    running.swipe(10, 20, 30, 40, duration_ms=99999)
    assert device.inputs == [["swipe", "25", "50", "75", "100", "5000"]]
    with pytest.raises(ValueError):
        running.swipe(direction="sideways")
    with pytest.raises(ValueError):
        running.swipe(1, 2)


# -- stop / uninstall -----------------------------------------------------------------
def test_stop_and_uninstall(running, device):
    assert running.stop() == f"Stopped {PKG}."
    assert running.uninstall() == f"Uninstalled {PKG}. Its data on the device was deleted."
    assert not device.installed
    assert running.uninstall() == f"{PKG} isn't installed."


def test_uninstall_never_removes_the_terminal(running):
    running.cfg.terminal_activity = f"{PKG}/.Terminal"
    with pytest.raises(ProjectError, match="Refusing"):
        running.uninstall()
