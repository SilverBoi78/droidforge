import io

import pytest
from PIL import Image

from droidforge_devkit.adb import DeviceError
from droidforge_devkit.project import ProjectError

from .conftest import CRASH_LOG, PKG, png


def test_device_status(kit):
    text = kit.device_status()
    assert "samsung SM-X710 (Android 16, API 36)" in text
    assert "1600x2560" in text


def test_full_loop(kit, device):
    assert kit.build().startswith("BUILD SUCCESSFUL")
    assert kit.install().startswith(f"Installed {PKG}")
    out = kit.launch()
    assert f"Opened {PKG}/{PKG}.MainActivity in 412 ms" in out
    assert "running (pid 1234)" in out
    assert ["shell", f"am force-stop {PKG}"] in device.calls
    logs = kit.logs()
    assert "hello from" in logs
    # logs since the launch, for our process only
    logcat = next(c for c in device.calls if c[0] == "shell" and c[1].startswith("logcat -d -v brief"))
    assert "-t 1764700000.000" in logcat[1] and "--pid=1234" in logcat[1] and "'*:I'" in logcat[1]


def test_launch_reports_crash_with_only_our_stack_trace(kit, device):
    kit.build()
    kit.install()
    device.crashes_on_start = True
    out = kit.launch()
    assert "NOT running" in out
    assert "NullPointerException: boom" in out
    assert "not ours" not in out


def test_launch_before_install(kit):
    kit.build()
    with pytest.raises(ProjectError, match="install"):
        kit.launch()


def test_logs_without_running_app_filters_by_package(kit, device):
    kit.build()
    device.app_log = f"I/Foo( 1): unrelated\nE/AndroidRuntime( 5): oops\nI/ActivityManager( 2): Start proc {PKG}\n"
    device.crash_log = CRASH_LOG
    out = kit.logs(since_launch=False)
    assert "not running" in out
    assert "--- Crashes ---" in out and "boom" in out
    assert "unrelated" not in out
    assert f"Start proc {PKG}" in out


def test_logs_rejects_bad_level(kit):
    with pytest.raises(ValueError):
        kit.logs(level="X")


def test_install_failure_gives_a_hint(kit, device):
    kit.build()
    device.install_output = "Failure [INSTALL_FAILED_USER_RESTRICTED: Install canceled by user]\n"
    with pytest.raises(DeviceError) as e:
        kit.install()
    assert "INSTALL_FAILED_USER_RESTRICTED" in str(e.value)
    assert "Install via USB" in str(e.value)


def test_screenshot_is_scaled_down(kit):
    text, data = kit.screenshot()
    img = Image.open(io.BytesIO(data))
    assert img.size == (1024, 640)
    assert "scaled down from 2560x1600" in text
    assert "`tap` and `swipe` take coordinates in this image" in text
    assert (kit.cfg.state_dir / "screen-scale").read_text().strip() == "0.400000"


def test_screenshot_warns_about_black_screen(kit, device):
    device.screen = png(800, 600, color=(0, 0, 0))
    text, _ = kit.screenshot()
    assert "completely black" in text


def test_screenshot_rejects_garbage(kit, device):
    device.screen = b"error: no display"
    with pytest.raises(DeviceError, match="screenshot failed"):
        kit.screenshot()


def test_logs_after_android_closed_the_app_use_the_launch_process(kit, device):
    # Seen on the Tab S9: launch → app running; later Android closes it in the background,
    # and `logs` showed system lines that merely mentioned the package.
    kit.build()
    kit.install()
    kit.launch()
    device.running = False
    device.app_log = "I/MainActivity( 1234): hello from the app\n"
    out = kit.logs()
    assert "not running anymore" in out and "hello from the app" in out
    logcat = [c[1] for c in device.calls if c[0] == "shell" and c[1].startswith("logcat -d -v brief")]
    assert "--pid=1234" in logcat[-1]


def test_sizes_are_readable():
    from droidforge_devkit.project import human_size

    assert human_size(24_000) == "24 KB"
    assert human_size(300) == "1 KB"
    assert human_size(5_400_000) == "5.4 MB"
