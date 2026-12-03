import pytest

from droidforge_devkit.adb import Adb, DeviceError, parse_devices, parse_mdns_ports

MDNS = (
    "adb-OTHER-Xy\t_adb-tls-connect._tcp\t192.168.1.31:40001\n"
    "adb-ME-AbC\t_adb-tls-connect._tcp\t192.168.1.20:37865\n"
    "adb-ME-AbC\t_adb-tls-pairing._tcp\t192.168.1.20:41234\n"
)


def test_parse_devices():
    text = "List of devices attached\nlocalhost:37865\tdevice\nadb-ME._adb-tls-connect._tcp\toffline\n\n"
    assert parse_devices(text) == {"localhost:37865": "device", "adb-ME._adb-tls-connect._tcp": "offline"}


def test_parse_mdns_ports():
    assert parse_mdns_ports(MDNS, "_adb-tls-connect._tcp") == ["40001", "37865"]
    assert parse_mdns_ports(MDNS, "_adb-tls-pairing._tcp") == ["41234"]
    assert parse_mdns_ports("List of discovered mdns services\n", "_adb-tls-connect._tcp") == []


def test_already_connected_prefers_localhost(config, runner, device):
    device.devices = {"adb-ME._adb-tls-connect._tcp": "device", "localhost:37865": "device"}
    assert Adb(config, runner).ensure_connected() == "localhost:37865"


def test_uses_port_saved_by_termux(config, runner, device):
    device.devices = {}
    device.connectable = {"39999"}
    config.state_dir.mkdir(parents=True)
    (config.state_dir / "adb_connect_port").write_text("39999\n")
    assert Adb(config, runner).ensure_connected() == "localhost:39999"


def test_finds_new_port_over_mdns_and_drops_stale_entry(config, runner, device):
    device.devices = {"localhost:11111": "offline"}
    device.mdns = MDNS
    device.connectable = {"37865"}
    adb = Adb(config, runner)
    assert adb.ensure_connected() == "localhost:37865"
    assert "localhost:11111" not in device.devices
    assert (config.state_dir / "adb_connect_port").read_text().strip() == "37865"


def test_not_connected_explains_what_to_do(config, runner, device):
    device.devices = {}
    with pytest.raises(DeviceError) as e:
        Adb(config, runner).ensure_connected()
    msg = str(e.value)
    assert "Wireless debugging" in msg
    assert "bash /data/data/com.termux/files/home/droidforge/scripts/termux-setup.sh adb" in msg


def test_unauthorized(config, runner, device):
    device.devices = {"localhost:37865": "unauthorized"}
    with pytest.raises(DeviceError, match="Allow"):
        Adb(config, runner).ensure_connected()


def test_missing_adb_binary(config):
    from droidforge_devkit.runner import Result

    def runner(cmd, **kw):
        return Result(127, b"", b"command not found")

    with pytest.raises(DeviceError, match="wasn't found"):
        Adb(config, runner).ensure_connected()


def test_shell_quotes_arguments(config, runner, device):
    adb = Adb(config, runner)
    adb.ensure_connected()
    adb.shell("logcat", "*:I")
    assert device.calls[-1] == ["shell", "logcat '*:I'"]


def test_uses_separate_adb_server_port(config):
    seen = {}

    def runner(cmd, *, timeout, cwd=None, env=None):
        from droidforge_devkit.runner import Result

        seen.update(env or {})
        return Result(0, b"List of devices attached\n")

    Adb(config, runner).devices()
    assert seen["ANDROID_ADB_SERVER_PORT"] == "5038"
