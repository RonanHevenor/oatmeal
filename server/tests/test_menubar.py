from types import SimpleNamespace

from oatmeal_server import menubar
from oatmeal_server.config import load
from oatmeal_server.menubar import Snapshot, icon_state, menu_items, server_address, wanted


def titles(snap):
    return [(t, on) for _, t, on in menu_items(snap)]


def test_starting():
    assert titles(Snapshot()) == [
        ("Starting…", False), (None, False),
        ("Open notes", False), ("Copy server address", True), ("Restart", True), (None, False),
        ("Quit Oatmeal Server", True),
    ]
    assert icon_state(Snapshot()) == (True, False)


def test_serving_everything():
    s = Snapshot(started=True, llm="gemma4:26b", llm_ok=True, backend="mlx", working=2, busy=True,
                 live=["Standup", "New note"], app_installed=True, log_exists=True)
    assert titles(s) == [
        ("Serving Oatmeal", False), ("Notes by gemma4:26b", False), ("Transcribing with mlx", False),
        ("Working on 2 notes", False), ("Live: Standup", False), ("Live: New note", False), (None, False),
        ("Open notes", True), ("Open Oatmeal", True), ("Copy server address", True), ("Show log", True),
        ("Restart", True), (None, False), ("Quit Oatmeal Server", True),
    ]
    assert icon_state(s) == (False, True)
    keys = [k for k, t, _ in menu_items(s) if k]
    assert keys == ["openNotes", "openApp", "copyAddress", "showLog", "restart", "quit"]


def test_one_note_and_no_llm():
    s = Snapshot(started=True, backend="cpu", working=1)
    assert ("Working on 1 note", False) in titles(s)
    assert not any(t and t.startswith("Notes by") for t, _ in titles(s))
    assert icon_state(s) == (True, False)  # faded without an LLM


def test_server_address():
    assert server_address({"name": "fractal.tail.ts.net", "ip": "100.1.2.3"}, 8765) == "http://fractal.tail.ts.net:8765"
    assert server_address({"name": None, "ip": "100.1.2.3"}, 8765) == "http://100.1.2.3:8765"
    assert server_address(None, 9000) == "http://localhost:9000"


def test_wanted(tmp_path):
    on = SimpleNamespace(menubar=True)
    assert wanted(on, env={}, platform="darwin")
    assert not wanted(on, env={}, platform="linux")
    assert not wanted(on, env={}, platform="win32")
    assert not wanted(on, no_menubar=True, env={}, platform="darwin")
    assert not wanted(on, env={"OATMEAL_MENUBAR": "0"}, platform="darwin")
    assert not wanted(SimpleNamespace(menubar=False), env={}, platform="darwin")
    assert not wanted(on, env={"PYTEST_CURRENT_TEST": "x"}, platform="darwin")
    assert not wanted(on)  # this test run


def test_menubar_setting(tmp_path):
    assert load(tmp_path, env={}).menubar is True
    assert load(tmp_path, env={"OATMEAL_MENUBAR": "0"}).menubar is False
    (tmp_path / "config.toml").write_text("menubar = false\n")
    assert load(tmp_path, env={}).menubar is False


def test_under_launchd():
    assert menubar.under_launchd({"XPC_SERVICE_NAME": "com.oatmeal.server"})
    assert not menubar.under_launchd({})
