"""Tailnet identity in /health, Bonjour advert, OATMEAL_BONJOUR."""

import json
import subprocess
import time

from fastapi.testclient import TestClient

from oatmeal_server import discovery
from oatmeal_server.app import create_app
from oatmeal_server.config import Settings, load
from oatmeal_server.discovery import tailnet_status as real_status  # before the autouse stub

from test_features import Rt

STATUS = {"Self": {"DNSName": "fractal.tail1234.ts.net.", "HostName": "fractal",
                   "TailscaleIPs": ["fd7a:115c:a1e0::1", "100.101.102.103"]}}


def app(home, **kw):
    return TestClient(create_app(Settings(home=home, **kw), lambda m, s: "", lambda *a: ("", ""), Rt()))


def test_tailnet_status(monkeypatch):
    monkeypatch.setattr(discovery.shutil, "which", lambda name: None)
    monkeypatch.setattr(discovery.os.path, "exists", lambda p: p == discovery.MAC_TAILSCALE)
    monkeypatch.setattr(discovery.sys, "platform", "darwin")
    seen = []

    def run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(STATUS), stderr="")
    monkeypatch.setattr(discovery.subprocess, "run", run)
    assert real_status() == {"name": "fractal.tail1234.ts.net", "host": "fractal", "ip": "100.101.102.103"}
    assert seen == [[discovery.MAC_TAILSCALE, "status", "--json"]]

    def fail(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(discovery.subprocess, "run", fail)
    assert real_status() is None
    monkeypatch.setattr(discovery.os.path, "exists", lambda p: False)
    assert real_status() is None


def test_tailnet_cache_never_blocks():
    calls = []

    def slow():
        calls.append(1)
        time.sleep(0.2)
        return {"name": "a.ts.net", "host": "a", "ip": "100.1.1.1"}
    t = discovery.Tailnet(slow)
    t0 = time.monotonic()
    assert t.get() is None and time.monotonic() - t0 < 0.1  # lookup runs in the background
    deadline = time.time() + 2
    while t.get() is None and time.time() < deadline:
        time.sleep(0.02)
    assert t.get()["host"] == "a" and len(calls) == 1  # cached for 5 minutes


def test_health_reports_tailnet_and_port(home, monkeypatch):
    info = {"name": "fractal.tail1234.ts.net", "host": "fractal", "ip": "100.101.102.103"}
    monkeypatch.setattr(discovery, "tailnet_status", lambda timeout=5: info)
    with app(home, port=9000) as c:
        deadline = time.time() + 2
        while c.get("/health").json()["tailnet"] is None and time.time() < deadline:
            time.sleep(0.02)
        body = c.get("/health").json()
        assert body["tailnet"] == info and body["port"] == 9000
        assert set(body) == {"status", "version", "backend", "whisper_model", "llm_model", "time", "tailnet", "port"}


def test_bonjour_setting(home):
    assert load(home, env={}).bonjour is True
    assert load(home, env={"OATMEAL_BONJOUR": "0"}).bonjour is False
    home.mkdir(parents=True, exist_ok=True)
    (home / "config.toml").write_text("bonjour = false\n")
    assert load(home, env={}).bonjour is False


def test_advertiser_lifecycle():
    started = []

    class FakeAdv(discovery.Advertiser):
        def _zeroconf(self, name, host, txt):
            started.append((name, host, txt, self.port))
    t = discovery.Tailnet(lambda: {"name": "fractal.tail1234.ts.net", "host": "fractal", "ip": "100.1.1.1"})
    a = FakeAdv(8765, "0.1.0", t)
    a._start()
    assert started == [("Oatmeal on fractal", "fractal",
                        {"version": "0.1.0", "tailnet": "fractal.tail1234.ts.net"}, 8765)]
    a.stop()
    a._start()  # stopped: no second advert
    assert len(started) == 1


def test_advertiser_dns_sd_fallback(monkeypatch):
    class NoZc(discovery.Advertiser):
        def _zeroconf(self, *a):
            raise ImportError
    popen = []

    class P:
        def __init__(self, cmd, **kw):
            popen.append(cmd)

        def terminate(self):
            popen.append("terminated")
    monkeypatch.setattr(discovery.sys, "platform", "darwin")
    monkeypatch.setattr(discovery.shutil, "which", lambda n: "/usr/bin/dns-sd" if n == "dns-sd" else None)
    monkeypatch.setattr(discovery.subprocess, "Popen", P)
    a = NoZc(8765, "0.1.0", discovery.Tailnet(lambda: None))
    a._start()
    assert popen[0][:2] == ["dns-sd", "-R"] and popen[0][2].startswith("Oatmeal on ")
    assert popen[0][3:] == ["_oatmeal._tcp", "local", "8765", "version=0.1.0", "tailnet="]
    a.stop()
    assert popen[-1] == "terminated"


def test_tests_never_advertise(home, monkeypatch):
    made = []
    monkeypatch.setattr(discovery.Advertiser, "start", lambda self: made.append(self))
    with app(home):
        pass
    assert made == []
    monkeypatch.setenv("OATMEAL_BONJOUR", "1")
    with app(home):
        pass
    assert len(made) == 1
    with app(home, bonjour=False):
        pass
    assert len(made) == 1
