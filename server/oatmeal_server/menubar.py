"""macOS menu bar item for `oatmeal-server serve`: uvicorn runs in a thread, AppKit on the main thread.

AppKit (pyobjc-framework-Cocoa, the `menubar` extra) is imported only inside `serve`."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("oatmeal.menubar")

LABEL = "com.oatmeal.server"
APP_ID = "dev.oatmeal.mac"
LOG_PATH = Path.home() / "Library" / "Logs" / "oatmeal.log"
REFRESH_S = 3.0
OLLAMA_CHECK_S = 30.0

# Icon geometry, in points of an 18pt square
SIZE = 18.0
OUTER_R = 0.36 * SIZE
STROKE = 2.6
DOT_R = 2.0
FADED = 0.45


# ----- opt-out -----

def wanted(settings, no_menubar: bool = False, env=None, platform: str | None = None) -> bool:
    """Menu bar on macOS unless turned off by flag, OATMEAL_MENUBAR=0 or `menubar = false`; never under pytest."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if platform != "darwin" or no_menubar or not settings.menubar:
        return False
    if str(env.get("OATMEAL_MENUBAR", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    return not env.get("PYTEST_CURRENT_TEST")


def gui_session() -> bool:
    """True when this process can reach a window server session (a logged-in Aqua session)."""
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cg.CGSessionCopyCurrentDictionary.restype = ctypes.c_void_p
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        d = cg.CGSessionCopyCurrentDictionary()
    except (OSError, AttributeError):
        return False
    if not d:
        return False
    cf.CFRelease(d)
    return True


def available() -> bool:
    try:
        import AppKit  # noqa: F401
    except ImportError:
        return False
    return True


# ----- state -> menu -----

@dataclass
class Snapshot:
    started: bool = False
    llm: str | None = None
    llm_ok: bool = False  # Ollama reachable and the model pulled
    backend: str | None = None
    working: int = 0  # notes queued or in progress
    busy: bool = False  # something is being transcribed or summarized right now
    live: list[str] = field(default_factory=list)  # titles of live sessions receiving chunks
    app_installed: bool = False
    log_exists: bool = False


# (key, title, enabled); key None = information line, title None = separator
Item = tuple[str | None, str | None, bool]


def menu_items(s: Snapshot) -> list[Item]:
    items: list[Item] = [(None, "Serving Oatmeal" if s.started else "Starting…", False)]
    if s.llm:
        items.append((None, f"Notes by {s.llm}", False))
    if s.backend:
        items.append((None, f"Transcribing with {s.backend}", False))
    if s.working:
        items.append((None, f"Working on {s.working} note{'s' if s.working != 1 else ''}", False))
    items += [(None, f"Live: {t}", False) for t in s.live]
    items.append((None, None, False))
    items.append(("openNotes", "Open notes", s.started))
    if s.app_installed:
        items.append(("openApp", "Open Oatmeal", True))
    items.append(("copyAddress", "Copy server address", True))
    if s.log_exists:
        items.append(("showLog", "Show log", True))
    items.append(("restart", "Restart", True))
    items.append((None, None, False))
    items.append(("quit", "Quit Oatmeal Server", True))
    return items


def icon_state(s: Snapshot) -> tuple[bool, bool]:
    """(faded, dot)"""
    return (not s.started or not s.llm_ok), s.busy


def server_address(info: dict | None, port: int) -> str:
    host = (info or {}).get("name") or (info or {}).get("ip") or "localhost"
    return f"http://{host}:{port}"


def under_launchd(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get("XPC_SERVICE_NAME") == LABEL


# ----- snapshot from the running app -----

class State:
    """Collects a Snapshot from the app's in-process state on a background thread (Ollama checks can block)."""

    def __init__(self, app, server):
        self.app, self.server = app, server
        self.snap = Snapshot()
        self._ollama_at = -1e9
        self._ollama_ok = False
        self._app_installed = False
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="oatmeal-menubar-state", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.snap = self.collect()
            except Exception:
                log.exception("menu bar state failed")
            self._stop.wait(REFRESH_S)

    def collect(self) -> Snapshot:
        from . import hardware

        st = self.app.state
        runtime, worker, store, live = st.runtime, st.worker, st.store, st.live
        started = bool(self.server.started)
        llm = runtime.llm
        if time.monotonic() - self._ollama_at > OLLAMA_CHECK_S:
            self._ollama_at = time.monotonic()
            pulled = hardware.ollama_models(runtime.settings.ollama_url, timeout=2)
            self._ollama_ok = bool(llm and pulled and (llm in pulled or f"{llm}:latest" in pulled))
            self._app_installed = app_installed()
        jobs = worker.jobs()
        busy = live.pending() > 0
        for rid in jobs:
            try:
                if store.exists(rid) and store.meta(rid).get("status") in ("transcribing", "summarizing"):
                    busy = True
                    break
            except (OSError, ValueError, KeyError):
                continue
        titles = []
        for rid in live.receiving():
            title = None
            if store.exists(rid):
                try:
                    title = store.meta(rid).get("title")
                except (OSError, ValueError, KeyError):
                    pass
            titles.append(title or "New note")
        return Snapshot(started=started, llm=llm, llm_ok=self._ollama_ok and llm is not None,
                        backend=getattr(runtime, "backend_name", None), working=len(jobs), busy=busy,
                        live=titles, app_installed=self._app_installed, log_exists=LOG_PATH.exists())


def app_installed() -> bool:
    try:
        import AppKit

        return AppKit.NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(APP_ID) is not None
    except Exception:
        return False


# ----- AppKit -----

def ring_image(faded: bool, dot: bool):
    import AppKit

    alpha = FADED if faded else 1.0

    def draw(rect):
        AppKit.NSColor.colorWithWhite_alpha_(0.0, alpha).set()
        c = SIZE / 2
        r = OUTER_R - STROKE / 2
        ring = AppKit.NSBezierPath.bezierPathWithOvalInRect_(((c - r, c - r), (2 * r, 2 * r)))
        ring.setLineWidth_(STROKE)
        ring.stroke()
        if dot:
            AppKit.NSBezierPath.bezierPathWithOvalInRect_(((c - DOT_R, c - DOT_R), (2 * DOT_R, 2 * DOT_R))).fill()
        return True

    img = AppKit.NSImage.imageWithSize_flipped_drawingHandler_((SIZE, SIZE), False, draw)
    img.setTemplate_(True)
    img.setAccessibilityDescription_("Oatmeal Server")
    return img


def serve(app, host: str, port: int, settings) -> None:
    """Run uvicorn in a thread and the menu bar item on the main thread until Quit or SIGTERM."""
    import signal

    import AppKit
    import Foundation
    import objc
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="info"))
    thread = threading.Thread(target=server.run, name="oatmeal-uvicorn")
    thread.start()
    state = State(app, server)
    state.start()
    outcome = {"restart": False, "failed": False}

    def shutdown(restart: bool = False, failed: bool = False) -> None:
        outcome["restart"], outcome["failed"] = restart, failed
        state.stop()
        server.should_exit = True
        nsapp = AppKit.NSApp()
        nsapp.stop_(None)
        nsapp.postEvent_atStart_(  # wakes run() so it sees the stop
            AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                AppKit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0), True)

    class Controller(Foundation.NSObject):
        def init(self):
            self = objc.super(Controller, self).init()
            if self is None:
                return None
            self.shown = None
            self.item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
            self.item.setAutosaveName_("OatmealServer")
            self.menu = AppKit.NSMenu.alloc().init()
            self.menu.setAutoenablesItems_(False)
            self.menu.setDelegate_(self)
            self.item.setMenu_(self.menu)
            self.tick_(None)
            self.rebuild()
            return self

        def rebuild(self):
            self.menu.removeAllItems()
            for key, title, enabled in menu_items(state.snap):
                if title is None:
                    self.menu.addItem_(AppKit.NSMenuItem.separatorItem())
                    continue
                mi = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    title, f"{key}:" if key else None, "q" if key == "quit" else "")
                if key:
                    mi.setTarget_(self)
                mi.setEnabled_(enabled)
                self.menu.addItem_(mi)

        def menuNeedsUpdate_(self, menu):
            self.rebuild()

        def tick_(self, timer):
            if not thread.is_alive() and not server.should_exit:  # uvicorn stopped on its own (e.g. port in use)
                shutdown(failed=True)
                return
            look = icon_state(state.snap)
            if look != self.shown:
                self.shown = look
                self.item.button().setImage_(ring_image(*look))
            self.item.button().setToolTip_("Serving Oatmeal" if state.snap.started else "Starting…")

        def openNotes_(self, sender):
            url = f"http://localhost:{port}/"
            if settings.token:
                url += f"?token={settings.token}"
            AppKit.NSWorkspace.sharedWorkspace().openURL_(Foundation.NSURL.URLWithString_(url))

        def openApp_(self, sender):
            subprocess.Popen(["open", "-b", APP_ID])

        def copyAddress_(self, sender):
            pb = AppKit.NSPasteboard.generalPasteboard()
            pb.clearContents()
            pb.setString_forType_(server_address(app.state.tailnet.get(), port), AppKit.NSPasteboardTypeString)

        def showLog_(self, sender):
            subprocess.Popen(["open", "-a", "Console", str(LOG_PATH)])

        def restart_(self, sender):
            if under_launchd():
                # launchd sends SIGTERM (handled below), then starts a new process
                subprocess.Popen(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"],
                                 start_new_session=True)
            else:
                shutdown(restart=True)

        def quit_(self, sender):
            shutdown()

    controller = timer = None
    try:
        nsapp = AppKit.NSApplication.sharedApplication()
        nsapp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
        controller = Controller.alloc().init()
        log.info("menu bar: status item created")
        # The timer also lets Python run its signal handlers while AppKit owns the main thread.
        timer = Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, controller, "tick:", None, True)
        signal.signal(signal.SIGTERM, lambda *_: shutdown())
        signal.signal(signal.SIGINT, lambda *_: shutdown())
        nsapp.run()
    finally:
        if timer is not None:
            timer.invalidate()
        if controller is not None:
            AppKit.NSStatusBar.systemStatusBar().removeStatusItem_(controller.item)
        state.stop()
        server.should_exit = True
        thread.join(30)
    log.info("menu bar: stopped")
    if outcome["failed"]:
        sys.exit(1)
    if outcome["restart"]:
        os.execv(sys.executable, [sys.executable, "-m", "oatmeal_server", *sys.argv[1:]])
