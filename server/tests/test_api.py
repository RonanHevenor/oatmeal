import threading
import time

import pytest
from fastapi.testclient import TestClient

from oatmeal_server.app import create_app
from oatmeal_server.config import Settings
from oatmeal_server.summarize import LLMUnavailable

from conftest import tone, wav_bytes

STARTED = "2026-12-17T14:05:00-05:00"


class FakeRuntime:
    backend_name = "fake"
    whisper_model = "fake-whisper"
    llm = "fake-llm"


class Pipeline:
    def __init__(self, notes_error=None):
        self.gate = threading.Event()
        self.gate.set()
        self.calls = []
        self.notes_error = notes_error

    def transcribe(self, mic, system):
        self.calls.append(("transcribe", mic.name, system.name if system else None))
        self.gate.wait(5)
        return "[0:00] Me: hello\n[0:03] Them: hi there\n" if system else "[0:00] hello\n"

    def notes(self, transcript, duration, user_notes=None, title=None):
        self.calls.append(("notes", duration))
        self.notes_args = (transcript, duration, user_notes, title)
        if self.notes_error:
            raise self.notes_error
        return "Weekly sync", "# Weekly sync\n\n### Hello\n- Said hello\n"


def client_for(home, pipeline, token=None):
    app = create_app(Settings(home=home, token=token), pipeline.transcribe, pipeline.notes, FakeRuntime())
    return TestClient(app)


def upload(c, rid="11111111-2222-3333-4444-555555555555", system=False, headers=None):
    files = {"mic": ("mic.m4a", wav_bytes(tone(1)), "audio/mp4")}
    if system:
        files["system"] = ("system.m4a", wav_bytes(tone(1)), "audio/mp4")
    data = {"id": rid, "started_at": STARTED, "duration": "61.5", "device": "Mac"}
    return c.post("/recordings", data=data, files=files, headers=headers or {})


def wait(c, rid, status="done", timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = c.get(f"/recordings/{rid}").json()
        if r["status"] == status:
            return r
        time.sleep(0.02)
    raise AssertionError(f"status stayed {r['status']}")


def test_health(home):
    with client_for(home, Pipeline()) as c:
        body = c.get("/health").json()
        t = body.pop("time")
        assert body.pop("tailnet") is None and body.pop("port") == 8765
        assert body == {
            "status": "ok", "version": "0.1.0", "backend": "fake", "whisper_model": "fake-whisper",
            "llm_model": "fake-llm",
        }
        from datetime import datetime
        assert datetime.fromisoformat(t).tzinfo is not None


def test_status_flow_and_rename(home):
    p = Pipeline()
    p.gate.clear()
    with client_for(home, p) as c:
        r = upload(c, system=True)
        assert r.status_code == 201 and r.json() == {"id": "11111111-2222-3333-4444-555555555555", "status": "queued"}
        rid = r.json()["id"]
        wait(c, rid, "transcribing")
        assert c.get(f"/recordings/{rid}/notes.md").status_code == 404
        p.gate.set()
        rec = wait(c, rid, "done")
        assert rec["title"] == "Weekly sync"
        assert rec["transcript"] == "[0:00] Me: hello\n[0:03] Them: hi there\n"
        assert rec["notes"].startswith("# Weekly sync")
        assert rec["error"] is None and rec["device"] == "Mac" and rec["duration"] == 61.5
        assert rec["started_at"] == STARTED
        n = c.get(f"/recordings/{rid}/notes.md")
        assert n.status_code == 200 and n.headers["content-type"].startswith("text/markdown")
        assert ("transcribe", "mic.m4a", "system.m4a") in p.calls and ("notes", 61.5) in p.calls
        folder = c.app.state.store.dir(rid)
        assert folder.name == "2026-12-17 1405 Weekly sync"
        assert {f.name for f in folder.iterdir()} == {"mic.m4a", "system.m4a", "meta.json", "transcript.txt", "notes.md",
                                                  "ai_notes.md"}


def test_upload_idempotent(home):
    p = Pipeline()
    with client_for(home, p) as c:
        assert upload(c).status_code == 201
        wait(c, "11111111-2222-3333-4444-555555555555")
        r = upload(c)
        assert r.status_code == 200 and r.json()["status"] == "done"
        assert len(c.get("/recordings").json()) == 1
        assert sum(1 for x in p.calls if x[0] == "transcribe") == 1


def test_list_shape_newest_first(home):
    with client_for(home, Pipeline()) as c:
        upload(c, "aaa")
        c.post("/recordings", data={"id": "bbb", "started_at": "2027-01-01T09:00:00Z", "duration": "5",
                                    "device": "Pixel"}, files={"mic": ("m.m4a", wav_bytes(tone(1)))})
        items = c.get("/recordings").json()
        assert [i["id"] for i in items] == ["bbb", "aaa"]
        assert set(items[0]) == {"id", "title", "status", "started_at", "duration", "device", "attendees", "folder",
                                 "template", "template_used", "language"}
        assert items[0]["attendees"] == []


def test_validation(home):
    with client_for(home, Pipeline()) as c:
        assert upload(c, rid="../etc").status_code == 422
        r = c.post("/recordings", data={"id": "x", "started_at": "yesterday", "duration": "1", "device": "Mac"},
                   files={"mic": ("m.m4a", b"x")})
        assert r.status_code == 422
        r = c.post("/recordings", data={"id": "x", "started_at": STARTED, "duration": "1", "device": "Mac"})
        assert r.status_code == 422
        assert c.get("/recordings/nope").status_code == 404
        assert c.get("/recordings/nope/notes.md").status_code == 404


def test_auth_token(home):
    with client_for(home, Pipeline(), token="s3cret") as c:
        assert c.get("/health").status_code == 401
        assert c.get("/recordings", headers={"Authorization": "Bearer nope"}).status_code == 401
        assert upload(c).status_code == 401
        ok = {"Authorization": "Bearer s3cret"}
        assert c.get("/health", headers=ok).status_code == 200
        assert upload(c, headers=ok).status_code == 201


def test_llm_unavailable_notes_equal_transcript(home):
    with client_for(home, Pipeline(notes_error=LLMUnavailable("down"))) as c:
        rid = upload(c).json()["id"]
        rec = wait(c, rid)
        assert rec["notes"] == rec["transcript"] == "[0:00] hello\n"
        assert rec["title"] is None


def test_error_status(home):
    with client_for(home, Pipeline(notes_error=RuntimeError("boom"))) as c:
        rid = upload(c).json()["id"]
        rec = wait(c, rid, "error")
        assert "boom" in rec["error"]


def test_requeue_after_restart(home):
    # State left by a process that died mid-transcription.
    import io
    from oatmeal_server.store import Store
    s = Store(home)
    s.create("crashed", STARTED, 10, "Pixel", io.BytesIO(wav_bytes(tone(1))))
    s.update("crashed", status="transcribing")
    p = Pipeline()
    with client_for(home, p) as c:
        assert wait(c, "crashed")["notes"].startswith("# Weekly sync")
        assert p.calls[0][0] == "transcribe"


def test_restart_mid_summary_skips_transcription(home):
    import io
    from oatmeal_server.store import Store
    s = Store(home)
    s.create("half", STARTED, 10, "Pixel", io.BytesIO(wav_bytes(tone(1))))
    s.write_text("half", "transcript.txt", "[0:00] already done\n")
    s.update("half", status="summarizing")
    p = Pipeline()
    with client_for(home, p) as c:
        assert wait(c, "half")["transcript"] == "[0:00] already done\n"
        assert [x[0] for x in p.calls] == ["notes"]
