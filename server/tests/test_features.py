"""Granola-style features: typed notes, attendees, locked titles, edit, regenerate, trash, ask."""

import io
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from oatmeal_server import summarize as sm
from oatmeal_server import web
from oatmeal_server.app import create_app
from oatmeal_server.config import Settings
from oatmeal_server.store import Store

from conftest import tone, wav_bytes
from test_api import STARTED, Pipeline, wait
from test_summarize import TRANSCRIPT, FakeOllama

RID = "11111111-2222-3333-4444-555555555555"


class AskLLM:
    """Ollama stand-in for the ask endpoints; records every request body."""

    def __init__(self, answer="**Short** answer"):
        self.requests, self.answer, self.down = [], answer, False

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        self.requests.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": self.answer}, "done": True})


class Rt:
    backend_name, whisper_model = "fake", "fake"

    def __init__(self, llm="fake-llm"):
        self.llm = llm
        self.fake = AskLLM()

    def client(self):
        return sm.Ollama("http://ollama", transport=httpx.MockTransport(self.fake))


class GatedNotes(Pipeline):
    def __init__(self):
        super().__init__()
        self.notes_gate = threading.Event()
        self.notes_gate.set()
        self.seen = []

    def notes(self, transcript, duration, user_notes=None, title=None):
        self.seen.append((user_notes, title))
        self.notes_gate.wait(5)
        return super().notes(transcript, duration, user_notes, title)


def make(home, pipeline=None, rt=None):
    p = pipeline or GatedNotes()
    rt = rt or Rt()
    return TestClient(create_app(Settings(home=home), p.transcribe, p.notes, rt)), p, rt


def upload(c, rid=RID, **extra):
    data = {"id": rid, "started_at": STARTED, "duration": "61.5", "device": "Mac", **extra}
    return c.post("/recordings", data=data, files={"mic": ("mic.m4a", wav_bytes(tone(1)), "audio/mp4")})


# ----- upload fields -----

def test_upload_with_title_attendees_and_notes(home):
    c, p, _ = make(home)
    with c:
        r = upload(c, title="  Board prep ", attendees="Ana, Ben ,, ana, Cleo", user_notes="## Budget\n- cut 10%\n")
        assert r.status_code == 201
        rec = wait(c, RID)
        assert rec["title"] == "Board prep"  # LLM's "Weekly sync" never replaces it
        assert rec["attendees"] == ["Ana", "Ben", "Cleo"]
        assert rec["user_notes"] == "## Budget\n- cut 10%\n"
        assert p.seen == [("## Budget\n- cut 10%", "Board prep")]
        folder = c.app.state.store.dir(RID)
        assert folder.name == "2026-12-17 1405 Board prep"
        assert (folder / "user_notes.md").read_text() == "## Budget\n- cut 10%\n"
        meta = json.loads((folder / "meta.json").read_text())
        assert meta["title_locked"] is True and meta["attendees"] == ["Ana", "Ben", "Cleo"]
        assert c.get("/recordings").json()[0]["attendees"] == ["Ana", "Ben", "Cleo"]


def test_upload_without_extras(home):
    c, p, _ = make(home)
    with c:
        upload(c, title="   ")
        rec = wait(c, RID)
        assert rec["title"] == "Weekly sync" and rec["attendees"] == [] and rec["user_notes"] is None
        assert p.seen == [(None, None)]
        assert "title_locked" not in c.app.state.store.meta(RID)


# ----- PATCH -----

def test_patch_title_and_user_notes(home):
    c, _, _ = make(home)
    with c:
        upload(c)
        wait(c, RID)
        r = c.patch(f"/recordings/{RID}", json={"title": "Q1 planning"})
        assert r.status_code == 200
        body = r.json()
        assert body["title"] == "Q1 planning" and body["notes"].startswith("# Q1 planning\n")
        assert set(body) == {"id", "title", "status", "started_at", "duration", "device", "attendees", "error",
                             "transcript", "notes", "user_notes", "ai_notes", "folder", "template",
                             "template_used", "language"}
        store = c.app.state.store
        assert store.dir(RID).name == "2026-12-17 1405 Q1 planning" and store.meta(RID)["title_locked"] is True
        r = c.patch(f"/recordings/{RID}", json={"user_notes": "- remember pricing"})
        assert r.json()["user_notes"] == "- remember pricing" and r.json()["title"] == "Q1 planning"
        assert c.patch(f"/recordings/{RID}", json={"title": "  "}).status_code == 422
        assert c.patch("/recordings/nope", json={"title": "x"}).status_code == 404


def test_locked_title_survives_regenerate(home):
    c, p, _ = make(home)
    with c:
        upload(c)
        wait(c, RID)
        c.patch(f"/recordings/{RID}", json={"title": "Mine", "user_notes": "- a point"})
        assert c.post(f"/recordings/{RID}/regenerate").status_code == 202
        rec = wait(c, RID)
        assert rec["title"] == "Mine" and p.seen[-1] == ("- a point", "Mine")


def test_title_renamed_while_summarizing_heads_the_notes(home):
    c, p, _ = make(home)
    with c:
        p.notes_gate.clear()
        upload(c)
        wait(c, RID, "summarizing")
        c.patch(f"/recordings/{RID}", json={"title": "Renamed"})
        p.notes_gate.set()
        rec = wait(c, RID)
        assert rec["title"] == "Renamed" and rec["notes"].startswith("# Renamed\n")


# ----- regenerate -----

def test_regenerate(home):
    c, p, _ = make(home)
    with c:
        p.gate.clear()
        upload(c)
        wait(c, RID, "transcribing")
        assert c.post(f"/recordings/{RID}/regenerate").status_code == 409  # no transcript yet
        p.notes_gate.clear()
        p.gate.set()
        wait(c, RID, "summarizing")
        assert c.post(f"/recordings/{RID}/regenerate").status_code == 409  # already running
        p.notes_gate.set()
        wait(c, RID)
        c.patch(f"/recordings/{RID}", json={"user_notes": "- new"})
        p.notes_gate.clear()
        r = c.post(f"/recordings/{RID}/regenerate")
        assert r.status_code == 202 and r.json() == {"id": RID, "status": "summarizing"}
        assert c.get(f"/recordings/{RID}").json()["status"] == "summarizing"
        p.notes_gate.set()
        wait(c, RID)
        assert [x[0] for x in p.calls].count("transcribe") == 1
        assert p.seen[-1] == ("- new", None)
        assert c.post("/recordings/nope/regenerate").status_code == 404


def test_regenerate_needs_llm(home):
    c, _, _ = make(home, rt=Rt(llm=None))
    with c:
        upload(c)
        wait(c, RID)
        assert c.post(f"/recordings/{RID}/regenerate").status_code == 503


# ----- delete -----

def test_delete_moves_to_trash(home):
    c, _, _ = make(home)
    with c:
        upload(c)
        wait(c, RID)
        folder = c.app.state.store.dir(RID)
        assert c.delete(f"/recordings/{RID}").status_code == 204
        assert not folder.exists() and (home / ".trash" / folder.name / "meta.json").exists()
        assert c.get(f"/recordings/{RID}").status_code == 404
        assert c.get("/recordings").json() == []
        assert c.delete(f"/recordings/{RID}").status_code == 404
        # same id again, deleted again: unique name in the trash
        upload(c)
        wait(c, RID)
        assert c.delete(f"/recordings/{RID}").status_code == 204
        assert (home / ".trash" / f"{folder.name} (2)").exists()
    assert Store(home).all() == []  # the scan ignores .trash


def test_delete_while_queued_keeps_worker_alive(home):
    c, p, _ = make(home)
    with c:
        p.gate.clear()
        upload(c, rid="first")
        wait(c, "first", "transcribing")
        upload(c, rid="second")
        assert c.delete("/recordings/second").status_code == 204
        p.gate.set()
        wait(c, "first")
        upload(c, rid="third")
        wait(c, "third")


# ----- ask -----

def test_ask_meeting(home):
    c, _, rt = make(home)
    with c:
        upload(c, title="Launch", attendees="Ana, Ben", user_notes="- check legal")
        wait(c, RID)
        r = c.post(f"/recordings/{RID}/ask", json={
            "question": "TL;DR?", "history": [{"role": "user", "content": "hi"},
                                              {"role": "assistant", "content": "hello"}]})
        assert r.status_code == 200 and r.json() == {"answer": "**Short** answer", "chat_id": r.json()["chat_id"]}
        msgs = rt.fake.requests[0]["messages"]
        assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
        system = msgs[0]["content"]
        for s in ("Title: Launch", "Attendees: Ana, Ben", "- check legal", "# Launch", "[0:00] hello",
                  "Thursday December 17, 2026, 2:05 PM"):
            assert s in system
        assert msgs[-1]["content"] == "TL;DR?"
        assert c.post(f"/recordings/{RID}/ask", json={"question": " "}).status_code == 422
        bad = {"question": "x", "history": [{"role": "system", "content": "x"}]}
        assert c.post(f"/recordings/{RID}/ask", json=bad).status_code == 422
        assert c.post("/recordings/nope/ask", json={"question": "x"}).status_code == 404
        rt.fake.down = True
        assert c.post(f"/recordings/{RID}/ask", json={"question": "x"}).status_code == 503


def test_ask_meeting_conflicts_and_no_llm(home):
    c, p, rt = make(home)
    with c:
        p.gate.clear()
        upload(c)
        wait(c, RID, "transcribing")
        assert c.post(f"/recordings/{RID}/ask", json={"question": "x"}).status_code == 409
        p.gate.set()
        wait(c, RID)
        rt.llm = None
        assert c.post(f"/recordings/{RID}/ask", json={"question": "x"}).status_code == 503
        assert c.post("/ask", json={"question": "x"}).status_code == 503


def test_ask_all(home):
    c, p, rt = make(home)
    with c:
        upload(c, rid="old")
        wait(c, "old")
        p.notes_gate.clear()
        upload(c, rid="busy")
        wait(c, "busy", "summarizing")
        r = c.post("/ask", json={"question": "What did we decide?"})
        assert r.status_code == 200 and r.json() == {"answer": "**Short** answer", "sources": ["old"],
                                                     "chat_id": r.json()["chat_id"]}
        system = rt.fake.requests[0]["messages"][0]["content"]
        assert '<meeting id="old">' in system and "# Weekly sync" in system
        assert "[0:00] hello" not in system  # notes only, no transcripts
        p.notes_gate.set()


# ----- pipeline -----

def test_empty_transcript_with_user_notes(home):
    def silent(mic, system):
        return ""
    p = GatedNotes()
    p.transcribe = silent
    c, _, _ = make(home, pipeline=p)
    with c:
        upload(c, title="Standup", user_notes="- shipped it")
        rec = wait(c, RID)
        assert rec["notes"] == "# Standup\n\n- shipped it\n" and p.seen == []


def test_summarize_with_user_notes_and_locked_title():
    fake = FakeOllama()
    title, notes, _ = sm.summarize(TRANSCRIPT, 90, "m", client=fake.client(),
                                   user_notes="## Legal\n- terms?", title="My title")
    assert title == "My title" and notes.startswith("# My title\n\n")
    write = fake.requests[-1]["messages"][1]["content"]
    assert "<my_notes>\n## Legal\n- terms?\n</my_notes>" in write and "must appear" in write
    assert "<my_notes>" not in fake.requests[0]["messages"][1]["content"]  # slice step unchanged
    fake = FakeOllama()
    sm.summarize(TRANSCRIPT, 90, "m", client=fake.client())
    assert "<my_notes>" not in fake.requests[-1]["messages"][1]["content"]


def test_tiny_transcript_with_user_notes_skips_the_llm():
    fake = FakeOllama()
    assert sm.summarize("[0:00] Me: hi", 3, "m", client=fake.client(), user_notes="- a\n- b\n", title="T")[:2] == (
        "T", "# T\n\n- a\n- b\n")
    assert sm.summarize("[0:00] Me: hi", 3, "m", client=fake.client(), user_notes="- a")[:2] == (
        "", "# Notes\n\n- a\n")
    assert fake.requests == []


def test_set_heading():
    assert sm.set_heading("# Old\n\nbody\n", "New") == "# New\n\nbody\n"
    assert sm.set_heading("body\n", "New") == "# New\n\nbody\n"
    assert sm.set_heading("# Old\n", "  ") == "# Old\n"


def test_trim_middle_keeps_both_ends():
    lines = [f"[{i}:00] line {i}" for i in range(1000)]
    out = sm.trim_middle("\n".join(lines), 2000)
    assert len(out) <= 2000 and out.startswith("[0:00] line 0\n") and out.endswith("[999:00] line 999")
    assert "middle of the transcript left out" in out
    assert sm.trim_middle("short", 100) == "short"


def test_long_transcript_fits_context():
    fake = AskLLM()
    client = sm.Ollama("http://x", transport=httpx.MockTransport(fake))
    transcript = "\n".join(f"[{i // 60}:{i % 60:02d}] Them: " + "word " * 30 for i in range(5000))
    sm.ask_meeting(client, "m", "q", {"title": "Long", "started_at": STARTED}, transcript)
    req = fake.requests[0]
    chars = sum(len(m["content"]) for m in req["messages"])
    assert chars / 3.5 + sm.CTX_HEADROOM <= sm.CTX_CAP and req["options"]["num_ctx"] == sm.CTX_CAP
    assert "[0:00] Them:" in req["messages"][0]["content"] and "Them: " + "word " * 30 in req["messages"][0]["content"]


def test_ask_library_budget():
    fake = AskLLM()
    client = sm.Ollama("http://x", transport=httpx.MockTransport(fake))
    meetings = [({"id": f"m{i}", "title": f"M{i}", "started_at": STARTED}, "- note " * 4000) for i in range(30)]
    _, used = sm.ask_library(client, "m", "q", meetings)
    assert used[0] == "m0" and 0 < len(used) < 30
    assert sum(len(m["content"]) for m in fake.requests[0]["messages"]) / 3.5 + sm.CTX_HEADROOM <= sm.CTX_CAP


# ----- web -----

def test_note_page_features(home):
    c, _, _ = make(home)
    with c:
        upload(c, title="Board prep", attendees="Ana, Ben, Cleo, Dev")
        wait(c, RID)
        html = c.get(f"/n/{RID}").text
        assert 'id="title" contenteditable' in html and 'id="del"' in html
        assert "<span class=chip>Ana, Ben +2</span>" in html
        assert f'data-url="/recordings/{RID}/ask"' in html and 'placeholder="Ask anything"' in html
        for label, q in web.RECIPES:
            assert f'data-q="{q}">{web.esc(label)}<' in html
        assert web.RECIPES[0][1] == ("Write a short follow-up email to the attendees recapping decisions and "
                                     "next steps.")
        lst = c.get("/").text
        assert 'data-url="/ask"' in lst and 'class="recipe"' not in lst


def test_note_page_without_transcript_has_no_ask(home):
    c, p, _ = make(home)
    with c:
        p.gate.clear()
        upload(c)
        wait(c, RID, "transcribing")
        assert 'id="ask"' not in c.get(f"/n/{RID}").text
        p.gate.set()


def test_attendee_chip():
    assert web.attendee_chip(["Ana"]) == "Ana"
    assert web.attendee_chip(["A", "B", "C"]) == "A, B, C"
    assert web.attendee_chip(["A", "B", "C", "D", "E"]) == "A, B +3"


def test_store_create_extras(home):
    s = Store(home)
    meta, created = s.create("x", STARTED, 1, "Mac", io.BytesIO(b"a"), title="T/1", attendees=["A"],
                             user_notes="  ")
    assert created and meta["title"] == "T/1" and meta["title_locked"] and meta["attendees"] == ["A"]
    assert s.dir("x").name == "2026-12-17 1405 T 1" and s.read_text("x", "user_notes.md") is None
