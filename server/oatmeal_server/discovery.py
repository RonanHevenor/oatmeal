"""Finding the server: its Tailscale identity (for /health) and a Bonjour/mDNS advert on the local network."""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

log = logging.getLogger("oatmeal.discovery")

SERVICE = "_oatmeal._tcp"
MAC_TAILSCALE = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
REFRESH_S = 300


def tailscale_cli() -> str | None:
    found = shutil.which("tailscale")
    if found:
        return found
    return MAC_TAILSCALE if sys.platform == "darwin" and os.path.exists(MAC_TAILSCALE) else None


def tailnet_status(timeout: float = 5) -> dict | None:
    """{"name": MagicDNS name, "host": short hostname, "ip": first 100.x IPv4} from `tailscale status --json`."""
    exe = tailscale_cli()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=timeout, check=True)
        me = json.loads(out.stdout).get("Self") or {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    ips = me.get("TailscaleIPs") or []
    ip = next((a for a in ips if a.startswith("100.")), next((a for a in ips if ":" not in a), None))
    name = (me.get("DNSName") or "").rstrip(".") or None
    host = me.get("HostName") or (name.split(".")[0] if name else None)
    if not (name or ip):
        return None
    return {"name": name, "host": host, "ip": ip}


class Tailnet:
    """Cached tailnet identity. Never blocks a request: lookups run in a background thread."""

    def __init__(self, lookup=None):
        self.lookup = lookup or (lambda: tailnet_status())
        self.info: dict | None = None
        self._at = -1e9
        self._busy = threading.Lock()

    def refresh(self) -> dict | None:
        """Look up now (blocking). Called from background threads only."""
        with self._busy:
            try:
                self.info = self.lookup()
            except Exception:
                log.exception("tailscale lookup failed")
            self._at = time.monotonic()
            return self.info

    def get(self) -> dict | None:
        """The cached value; starts a background refresh when it is older than 5 minutes."""
        if time.monotonic() - self._at > REFRESH_S and not self._busy.locked():
            self._at = time.monotonic()
            threading.Thread(target=self.refresh, name="oatmeal-tailnet", daemon=True).start()
        return self.info


def _local_ipv4() -> list[str]:
    try:
        import ifaddr

        out = []
        for adapter in ifaddr.get_adapters():
            for ip in adapter.ips:
                if isinstance(ip.ip, str) and not ip.ip.startswith(("127.", "169.254.")):
                    out.append(ip.ip)
        return out
    except Exception:
        return []


class Advertiser:
    """Bonjour advert: "Oatmeal on <host>" as _oatmeal._tcp on the server's port.
    python-zeroconf if installed, else `dns-sd -R` (macOS) or `avahi-publish-service` (Linux), else nothing."""

    def __init__(self, port: int, version: str, tailnet: Tailnet):
        self.port, self.version, self.tailnet = port, version, tailnet
        self._zc = self._info = self._proc = None
        self._stopped = False
        self._lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._start, name="oatmeal-bonjour", daemon=True).start()

    def _start(self) -> None:
        info = self.tailnet.info if self.tailnet.info is not None else self.tailnet.refresh()
        host = (info or {}).get("host") or socket.gethostname().split(".")[0]
        name = f"Oatmeal on {host}"
        txt = {"version": self.version, "tailnet": (info or {}).get("name") or ""}
        with self._lock:
            if self._stopped:
                return
            try:
                self._zeroconf(name, host, txt)
                return
            except ImportError:
                pass
            except Exception:
                log.exception("zeroconf advert failed")
                return
            self._subprocess(name, txt)

    def _zeroconf(self, name: str, host: str, txt: dict) -> None:
        from zeroconf import ServiceInfo, Zeroconf

        addrs = [socket.inet_aton(a) for a in _local_ipv4()]
        self._info = ServiceInfo(f"{SERVICE}.local.", f"{name}.{SERVICE}.local.", port=self.port,
                                 properties=txt, server=f"{host}.local.", addresses=addrs or None)
        self._zc = Zeroconf()
        self._zc.register_service(self._info, allow_name_change=True)
        log.info("bonjour: %s on port %s", name, self.port)

    def _subprocess(self, name: str, txt: dict) -> None:
        pairs = [f"{k}={v}" for k, v in txt.items()]
        if sys.platform == "darwin" and shutil.which("dns-sd"):
            cmd = ["dns-sd", "-R", name, SERVICE, "local", str(self.port), *pairs]
        elif shutil.which("avahi-publish-service"):
            cmd = ["avahi-publish-service", name, SERVICE, str(self.port), *pairs]
        else:
            return
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log.info("bonjour (%s): %s on port %s", cmd[0], name, self.port)
        except OSError:
            self._proc = None

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._zc is not None:
                try:
                    self._zc.unregister_service(self._info)
                    self._zc.close()
                except Exception:
                    pass
                self._zc = None
            if self._proc is not None:
                self._proc.terminate()
                self._proc = None
