"""Live transcription, editable notes, templates, recipes, search, folders, chats, language, health time."""

import json
import threading
import time

import httpx
import numpy as np
from fastapi.testclient import TestClient

from oatmeal_server import library, summarize as sm, templates as tpl, web
from oatmeal_server.app import PriorityLock, create_app
from oatmeal_server.config import Settings
from oatmeal_server.store import Store
from oatmeal_server.transcribe import drop_lone_hallucinations, transcribe_chunk, transcribe_tracks

from conftest import tone, wav_bytes
from test_api import STARTED, Pipeline, wait
from test_features import RID, Rt
from test_summarize import TRANSCRIPT, FakeOllama


class LiveFake:
    """Live transcriber: each chunk's bytes name the segments it returns."""

    def __init__(self, segs=None):
        self.segs = segs or {}
        self.gate = threading.Event()
        self.gate.set()
        self.calls = []

    def __call__(self, path, language):
        self.gate.wait(5)
        key = path.read_bytes().decode()
        self.calls.append((key, language))
        if key == "boom":
            raise RuntimeError("bad audio")
        return self.segs.get(key, [])


class KwPipeline(Pipeline):
    """Pipeline whose functions take the new keyword arguments."""

    def __init__(self, used="sales"):
        super().__init__()
        self.used, self.kw, self.langs = used, [], []

    def transcribe(self, mic, system, language=None):
        self.langs.append(language)
        return super().transcribe(mic, system)

    def notes(self, transcript, duration, user_notes=None, title=None, template=None, templates=None,
              attendees=None):
        self.kw.append({"template": template, "templates": [t["id"] for t in templates or []],
                        "attendees": attendees})
        t, md = super().notes(transcript, duration, user_notes, title)
        return t, md, self.used


def make(home, pipeline=None, rt=None, live=None):
    p = pipeline or KwPipeline()
    rt = rt or Rt()
    app = create_app(Settings(home=home), p.transcribe, p.notes, rt, live_transcribe=live)
    return TestClient(app), p, rt


def upload(c, rid=RID, **extra):
    data = {"id": rid, "started_at": STARTED, "duration": "61.5", "device": "Mac", **extra}
    return c.post("/recordings", data=data, files={"mic": ("mic.m4a", wav_bytes(tone(1)), "audio/mp4")})


def chunk(c, body: bytes, seq=0, offset=0.0, track="mic", rid=RID, **extra):
    return c.post(f"/live/{rid}/chunks", data={"seq": str(seq), "offset": str(offset), "track": track, **extra},
                  files={"audio": ("c.m4a", body, "audio/mp4")})


def live_wait(c, rid=RID, timeout=5, **want):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = c.get(f"/live/{rid}")
        if r.status_code == 200 and r.json()["pending"] == 0 and all(r.json()[k] == v for k, v in want.items()):
            return r.json()
        time.sleep(0.02)
    raise AssertionError(c.get(f"/live/{rid}").text)


# ----- live -----

def test_live_chunks_lines_and_since(home):
    fake = LiveFake({"m0": [(0.5, 2.0, "Hello everyone")], "m1": [(1.0, 3.0, "Second chunk")],
                     "s0": [(4.0, 6.0, "Hi from the call")], "m2": [(0.0, 1.0, "Late arrival")]})
    c, _, _ = make(home, live=fake)
    with c:
        assert c.get(f"/live/{RID}").status_code == 404
        r = chunk(c, b"m0", seq=0, offset=0, language="EN")
        assert r.status_code == 202 and r.json() == {"id": RID, "seq": 0}
        out = live_wait(c, next=1)
        assert out == {"id": RID, "lines": [{"i": 0, "t": 0.5, "speaker": None, "text": "Hello everyone"}],
                       "next": 1, "pending": 0}
        assert fake.calls == [("m0", "en")]
        chunk(c, b"m1", seq=1, offset=10)
        chunk(c, b"s0", seq=0, offset=0, track="system")
        out = live_wait(c, next=3)
        # a system track makes it two-speaker: every line gets a label
        assert [(ln["t"], ln["speaker"], ln["text"]) for ln in out["lines"]] == [
            (0.5, "Me", "Hello everyone"), (4.0, "Them", "Hi from the call"), (11.0, "Me", "Second chunk")]
        later = c.get(f"/live/{RID}?since=1").json()
        assert sorted(ln["i"] for ln in later["lines"]) == [1, 2] and later["next"] == 3
        # late, out-of-order chunk: earlier time, new index
        chunk(c, b"m2", seq=2, offset=5)
        out = live_wait(c, next=4)
        late = next(ln for ln in out["lines"] if ln["text"] == "Late arrival")
        assert late["i"] == 3 and late["t"] == 5.0
        assert [ln["t"] for ln in out["lines"]] == sorted(ln["t"] for ln in out["lines"])
        assert c.get(f"/live/{RID}?since=4").json()["lines"] == []


def test_live_idempotent_pending_and_failures(home):
    fake = LiveFake({"a": [(0, 1, "first words here")]})
    fake.gate.clear()
    c, _, _ = make(home, live=fake)
    with c:
        chunk(c, b"a", seq=0)
        assert chunk(c, b"a", seq=0).status_code == 202  # retry
        chunk(c, b"boom", seq=1, offset=10)
        assert c.get(f"/live/{RID}").json()["pending"] == 2
        fake.gate.set()
        out = live_wait(c)
        assert [ln["text"] for ln in out["lines"]] == ["first words here"] and out["next"] == 1
        assert [k for k, _ in fake.calls].count("a") == 1
        assert not list((home / ".live" / RID / "chunks").glob("*.m4a"))  # audio dropped once transcribed


def test_live_validation(home):
    c, _, _ = make(home, live=LiveFake())
    with c:
        assert chunk(c, b"x", track="speaker").status_code == 422
        assert chunk(c, b"x", seq=-1).status_code == 422
        assert chunk(c, b"x", offset=-3).status_code == 422
        assert chunk(c, b"x", language="english").status_code == 422
        assert chunk(c, b"x", rid="bad id!").status_code == 422
        assert c.post(f"/live/{RID}/chunks", data={"seq": "0", "offset": "0", "track": "mic"}).status_code == 422


def test_live_drops_silence_hallucinations_and_echo(home):
    fake = LiveFake({"you": [(0, 1, "You")], "thanks": [(0, 1, "Thank you."), (2, 3, "you")],
                     "real": [(0, 1, "Thank you."), (1, 3, "Let's start with the budget")],
                     "sys": [(0.0, 4.0, "We should ship the beta on Friday.")],
                     "echo": [(0.2, 4.1, "we should ship the beta on friday"), (6.0, 7.0, "Agreed, Friday works")]})
    c, _, _ = make(home, live=fake)
    with c:
        chunk(c, b"you", seq=0, offset=0)
        chunk(c, b"thanks", seq=1, offset=10)
        chunk(c, b"real", seq=2, offset=20)
        live_wait(c)
        chunk(c, b"sys", seq=0, offset=30, track="system")
        live_wait(c)
        chunk(c, b"echo", seq=3, offset=30)
        out = live_wait(c)
        assert [ln["text"] for ln in out["lines"]] == [
            "Thank you.", "Let's start with the budget", "We should ship the beta on Friday.", "Agreed, Friday works"]


def test_live_ask_and_chat(home):
    fake = LiveFake({"m0": [(0, 2, "Okay, kicking off the pricing review.")],
                     "s0": [(5, 8, "We agreed annual stays at 96 dollars.")]})
    c, _, rt = make(home, live=fake)
    with c:
        assert c.post(f"/live/{RID}/ask", json={"question": "x"}).status_code == 404
        chunk(c, b"m0", offset=0)
        chunk(c, b"s0", offset=600, track="system")
        live_wait(c, next=2)
        q = "What did I miss? Summarize the last few minutes in 3 bullets."
        r = c.post(f"/live/{RID}/ask", json={"question": q, "user_notes": "- ask about churn", "title": "Pricing"})
        assert r.status_code == 200 and r.json()["answer"] == "**Short** answer"
        cid = r.json()["chat_id"]
        system = rt.fake.requests[0]["messages"][0]["content"]
        for s in ("Title: Pricing", "Now: [10:05]", "[0:00] Me: Okay, kicking off", "[10:05] Them: We agreed",
                  "- ask about churn", "still going on"):
            assert s in system
        assert rt.fake.requests[0]["messages"][-1]["content"] == q
        r = c.post(f"/live/{RID}/ask", json={"question": "And then?", "chat_id": cid})
        assert r.json()["chat_id"] == cid
        assert [m["role"] for m in rt.fake.requests[1]["messages"]] == ["system", "user", "assistant", "user"]
        chat = c.get(f"/chats/{cid}").json()
        assert chat["note_id"] == RID and chat["title"].startswith("What did I miss?") and len(chat["title"]) <= 60
        assert len(chat["turns"]) == 4
        assert c.post(f"/live/{RID}/ask", json={"question": " "}).status_code == 422


def test_final_upload_drops_live_session(home):
    fake = LiveFake({"m0": [(0, 1, "hello there friends")]})
    p = KwPipeline()
    p.gate.clear()
    c, _, _ = make(home, pipeline=p, live=fake)
    with c:
        chunk(c, b"m0")
        live_wait(c, next=1)
        upload(c)
        wait(c, RID, "transcribing")
        assert c.get(f"/live/{RID}").status_code == 200  # kept until the batch transcript exists
        p.gate.set()
        wait(c, RID)
        assert c.get(f"/live/{RID}").status_code == 404 and not (home / ".live" / RID).exists()
        assert chunk(c, b"m0", seq=5).status_code == 202  # a straggler is accepted but dropped
        assert c.get(f"/live/{RID}").status_code == 404


def test_live_survives_restart(home):
    fake = LiveFake({"m0": [(0, 1, "before restart")], "m1": [(0, 1, "after restart")]})
    import io
    from oatmeal_server.live import Live
    c, _, _ = make(home, live=fake)
    with c:
        chunk(c, b"m0")
        live_wait(c, next=1)
    # a chunk stored by a process that died before transcribing it
    assert Live(home, None).add_chunk(RID, "mic", 1, 10.0, None, io.BytesIO(b"m1"))
    c2, _, _ = make(home, live=fake)
    with c2:
        out = live_wait(c2, next=2)
        assert [ln["text"] for ln in out["lines"]] == ["before restart", "after restart"]
    assert Store(home).all() == []  # .live is not a recording


def test_live_helpers():
    class B:
        def transcribe(self, audio, language=None):
            self.lang = language
            return [(0, 1, "You")]
    b = B()
    assert transcribe_chunk(b, np.zeros(16000 * 10, np.float32)) == []  # silent: model not called
    assert not hasattr(b, "lang")
    assert transcribe_chunk(b, tone(10), "de") == [] and b.lang == "de"
    keep = [(0, 1, "Thank you."), (1, 2, "Hi Ana")]
    assert drop_lone_hallucinations(keep) == keep


def test_priority_lock():
    lock, order = PriorityLock(), []
    started = threading.Event()

    def holder():
        with lock.hold():
            started.set()
            time.sleep(0.15)

    def batch():
        with lock.hold():
            order.append("batch")

    def urgent():
        with lock.hold(urgent=True):
            order.append("live")

    threads = [threading.Thread(target=holder)]
    threads[0].start()
    started.wait()
    for fn in (batch, urgent):
        t = threading.Thread(target=fn)
        t.start()
        threads.append(t)
        time.sleep(0.03)
    for t in threads:
        t.join(2)
    assert order == ["live", "batch"]


# ----- notes authorship -----

def test_ai_notes_and_edits(home):
    c, _, _ = make(home)
    with c:
        upload(c)
        rec = wait(c, RID)
        assert rec["ai_notes"] == rec["notes"] == "# Weekly sync\n\n### Hello\n- Said hello\n"
        edited = rec["notes"] + "- my own point\n"
        r = c.patch(f"/recordings/{RID}", json={"notes": edited})
        assert r.json()["notes"] == edited and r.json()["ai_notes"] == rec["ai_notes"]
        c.patch(f"/recordings/{RID}", json={"title": "Renamed"})
        rec = c.get(f"/recordings/{RID}").json()
        assert rec["notes"].startswith("# Renamed\n") and rec["ai_notes"].startswith("# Renamed\n")
        assert rec["notes"].endswith("- my own point\n")
        c.post(f"/recordings/{RID}/regenerate")
        rec = wait(c, RID)
        assert rec["notes"] == rec["ai_notes"] and "my own point" not in rec["notes"]


def test_no_ai_notes_without_llm(home):
    from oatmeal_server.summarize import LLMUnavailable
    c, _, _ = make(home, pipeline=Pipeline(notes_error=LLMUnavailable("down")))
    with c:
        upload(c)
        rec = wait(c, RID)
        assert rec["ai_notes"] is None and rec["notes"] == rec["transcript"]
        assert rec["template_used"] is None


def test_authorship_colouring():
    ai = "# T\n\n### Pricing\n- Annual at $96\n  - Monthly $10\n"
    notes = "# T\n\n### Pricing\n- Annual at $96\n  - Monthly $10\n- check churn\n- [ ] call Ana\n"
    who = web.authorship(ai, "* call Ana")
    out = web.render_markdown(notes, who)
    assert '<h3 class="ai">Pricing</h3>' in out
    assert 'class="b0 ai"' in out and 'class="b1 ai"' in out
    assert '<li class="b0 u" style="--l:0"><span>check churn' in out
    assert 'class="task u"' in out
    assert web.authorship(None, "x") is None
    assert 'class="b0"' in web.render_markdown(notes)


# ----- templates -----

def test_templates_crud(home):
    c, _, _ = make(home)
    with c:
        items = c.get("/templates").json()
        assert [t["id"] for t in items] == ["general", "one_on_one", "standup", "sales", "customer_discovery",
                                             "user_interview", "hiring_interview", "team_meeting", "lecture",
                                             "brainstorm"]
        assert [t["name"] for t in items] == ["General", "1:1", "Stand-up", "Sales call", "Customer discovery",
                                               "User interview", "Hiring interview", "Team meeting", "Lecture",
                                               "Brainstorm"]
        for t in items:
            assert set(t) == {"id", "name", "builtin", "sections"} and t["builtin"] is True
            assert 3 <= len(t["sections"]) <= 6
            assert all(set(s) == {"heading", "guidance"} and s["heading"] and s["guidance"] for s in t["sections"])
        body = {"name": "Board meeting", "sections": [{"heading": "Financials", "guidance": "Numbers"},
                                                      {"heading": "Votes"}]}
        r = c.post("/templates", json=body)
        assert r.status_code == 201
        t = r.json()
        assert t["id"].startswith("board_meeting_") and len(t["id"]) == len("board_meeting_") + 4
        assert t == {"id": t["id"], "name": "Board meeting", "builtin": False,
                     "sections": [{"heading": "Financials", "guidance": "Numbers"},
                                  {"heading": "Votes", "guidance": ""}]}
        assert json.loads((home / "templates.json").read_text())[0]["name"] == "Board meeting"
        r = c.put(f"/templates/{t['id']}", json={"name": "Board", "sections": [{"heading": "Votes"}]})
        assert r.status_code == 200 and r.json()["name"] == "Board" and len(r.json()["sections"]) == 1
        assert c.get("/templates").json()[-1]["name"] == "Board"
        assert c.put("/templates/sales", json=body).status_code == 403
        assert c.delete("/templates/sales").status_code == 403
        assert c.put("/templates/nope", json=body).status_code == 404
        assert c.post("/templates", json={"name": " ", "sections": [{"heading": "x"}]}).status_code == 422
        assert c.post("/templates", json={"name": "x", "sections": []}).status_code == 422
        assert c.delete(f"/templates/{t['id']}").status_code == 204
        assert c.delete(f"/templates/{t['id']}").status_code == 404
        assert len(c.get("/templates").json()) == 10


def test_template_upload_patch_and_worker(home):
    c, p, _ = make(home)
    with c:
        assert upload(c, template="nope").status_code == 422
        upload(c, template="auto", attendees="Ana, Ben")
        rec = wait(c, RID)
        assert rec["template"] == "auto" and rec["template_used"] == "sales"
        assert p.kw[-1]["template"] == "auto" and p.kw[-1]["attendees"] == ["Ana", "Ben"]
        assert "brainstorm" in p.kw[-1]["templates"]
        assert c.get("/recordings").json()[0]["template_used"] == "sales"
        assert c.patch(f"/recordings/{RID}", json={"template": "bogus"}).status_code == 422
        r = c.patch(f"/recordings/{RID}", json={"template": "standup"})
        assert r.json()["template"] == "standup"
        c.post(f"/recordings/{RID}/regenerate")
        wait(c, RID)
        assert p.kw[-1]["template"] == "standup"


def test_upload_defaults(home):
    c, p, _ = make(home)
    with c:
        upload(c)
        rec = wait(c, RID)
        assert (rec["template"], rec["folder"], rec["language"]) == ("auto", None, "auto")
        assert p.langs == [None]


class PickOllama(FakeOllama):
    def __init__(self, pick='{"template": "sales"}'):
        super().__init__()
        self.pick = pick

    def __call__(self, request):
        body = json.loads(request.content)
        if "<meeting_start>" in body["messages"][-1]["content"]:
            self.requests.append(body)
            return httpx.Response(200, json={"message": {"role": "assistant", "content": self.pick}, "done": True})
        return super().__call__(request)


def test_summarize_auto_template():
    fake = PickOllama()
    _, _, details = sm.summarize(TRANSCRIPT, 90, "m", client=fake.client(), template="auto",
                                 templates=tpl.BUILTINS, title="Acme", attendees=["Ana"])
    pick, slice_req, write_req = fake.requests
    assert details["template"] == "sales"
    assert pick["format"]["properties"]["template"]["enum"][0] == "general"
    assert "Title: Acme" in pick["messages"][1]["content"] and "Attendees: Ana" in pick["messages"][1]["content"]
    assert "launch plan for the mobile app" in pick["messages"][1]["content"]
    system = write_req["messages"][0]["content"]
    assert system.index("### Prospect") < system.index("### Needs and pain points") < system.index("### Competition")
    assert "### Next steps" in system and "Group by theme" not in system
    fake = PickOllama(pick="nonsense")
    assert sm.summarize(TRANSCRIPT, 90, "m", client=fake.client(), template="auto")[2]["template"] == "general"


def test_summarize_explicit_and_custom_templates():
    fake = FakeOllama()
    custom = {"id": "board_ab12", "name": "Board", "sections": [
        {"heading": "Votes", "guidance": "Each motion"}, {"heading": "Action items", "guidance": ""}]}
    _, _, details = sm.summarize(TRANSCRIPT, 90, "m", client=fake.client(), template="board_ab12",
                                 templates=[*tpl.BUILTINS, custom], user_notes="- remember")
    assert details["template"] == "board_ab12" and len(fake.requests) == 2  # no pick call
    system = fake.requests[-1]["messages"][0]["content"]
    assert "  ### Votes\n    (what goes here: Each motion" in system and "### Action items" not in system
    assert "under the section where it fits" in fake.requests[-1]["messages"][1]["content"]
    fake = FakeOllama()
    assert sm.summarize(TRANSCRIPT, 90, "m", client=fake.client(), template="deleted")[2]["template"] == "general"
    fake = FakeOllama()
    assert sm.summarize(TRANSCRIPT, 90, "m", client=fake.client())[2]["template"] is None
    assert "Group by theme" in fake.requests[-1]["messages"][0]["content"]


# ----- recipes -----

def test_recipes(home):
    c, _, _ = make(home)
    with c:
        items = c.get("/recipes").json()
        assert items == [
            {"id": "write_followup", "label": "Write follow-up email",
             "prompt": "Write a short follow-up email to the attendees recapping decisions and next steps.",
             "builtin": True},
            {"id": "tldr", "label": "TL;DR", "prompt": "Give me a TL;DR of this meeting in 3 bullets.",
             "builtin": True},
            {"id": "action_items", "label": "Action items", "prompt": "List every action item with its owner.",
             "builtin": True},
            {"id": "blind_spots", "label": "Blind spots",
             "prompt": "What risks, open questions or blind spots came up or were missed?", "builtin": True},
            {"id": "longer", "label": "Make notes longer",
             "prompt": "Rewrite the notes in more detail, keeping the same structure.", "builtin": True}]
        r = c.post("/recipes", json={"label": "Risks", "prompt": "List the risks."})
        assert r.status_code == 201
        iid = r.json()["id"]
        assert r.json() == {"id": iid, "label": "Risks", "prompt": "List the risks.", "builtin": False}
        assert c.put(f"/recipes/{iid}", json={"label": "Risks!", "prompt": "List risks."}).json()["label"] == "Risks!"
        assert c.put("/recipes/tldr", json={"label": "x", "prompt": "y"}).status_code == 403
        assert c.delete("/recipes/tldr").status_code == 403
        assert c.post("/recipes", json={"label": "", "prompt": "y"}).status_code == 422
        upload(c)
        wait(c, RID)
        assert 'data-q="List risks.">Risks!<' in c.get(f"/n/{RID}").text
        assert c.delete(f"/recipes/{iid}").status_code == 204
        assert c.delete(f"/recipes/{iid}").status_code == 404
        assert (home / "recipes.json").exists()


# ----- folders -----

def test_folders(home):
    c, _, _ = make(home)
    with c:
        r = c.post("/folders", json={"name": "Clients"})
        assert r.status_code == 201
        f = r.json()
        assert f == {"id": f["id"], "name": "Clients", "count": 0}
        assert upload(c, folder="nope").status_code == 422
        upload(c, folder=f["id"])
        upload(c, rid="other")
        wait(c, RID)
        wait(c, "other")
        assert c.get("/folders").json() == [{"id": f["id"], "name": "Clients", "count": 1}]
        assert [m["id"] for m in c.get(f"/recordings?folder={f['id']}").json()] == [RID]
        assert c.get(f"/recordings/{RID}").json()["folder"] == f["id"]
        assert c.patch("/recordings/other", json={"folder": "nope"}).status_code == 422
        assert c.patch("/recordings/other", json={"folder": f["id"]}).json()["folder"] == f["id"]
        assert c.patch("/recordings/other", json={"title": "Keep folder"}).json()["folder"] == f["id"]
        assert c.patch("/recordings/other", json={"folder": None}).json()["folder"] is None
        r = c.patch(f"/folders/{f['id']}", json={"name": "Customers"})
        assert r.json() == {"id": f["id"], "name": "Customers", "count": 1}
        assert c.patch("/folders/nope", json={"name": "x"}).status_code == 404
        assert c.post("/folders", json={"name": "  "}).status_code == 422
        html = c.get(f"/?folder={f['id']}").text
        assert 'Customers<span class="n">1</span>' in html and 'href="/n/other"' not in html
        assert c.delete(f"/folders/{f['id']}").status_code == 204
        assert c.get(f"/recordings/{RID}").json()["folder"] is None
        assert c.get("/folders").json() == [] and c.delete(f"/folders/{f['id']}").status_code == 404


# ----- search -----

def seed(store, rid, started, title, notes="", user_notes=None, transcript=""):
    import io
    store.create(rid, started, 60, "Mac", io.BytesIO(b"a"))
    store.update(rid, status="done", title=title)
    store.write_text(rid, "notes.md", notes)
    store.write_text(rid, "transcript.txt", transcript)
    if user_notes:
        store.write_text(rid, "user_notes.md", user_notes)


def test_search(home):
    s = Store(home)
    seed(s, "t1", "2026-12-01T10:00:00Z", "Pricing review")
    seed(s, "n1", "2026-12-02T10:00:00Z", "Weekly",
         notes="# Weekly\n\n### Plans\n- **Pricing** page for Acme ships soon\n")
    seed(s, "n2", "2026-12-05T10:00:00Z", "Later", notes="- Acme pricing call went well\n")
    seed(s, "u1", "2026-12-03T10:00:00Z", "Mine", user_notes="- ask about pricing for acme\n")
    filler = " ".join(f"word{i}" for i in range(60))
    seed(s, "x1", "2026-12-04T10:00:00Z", "Call",
         transcript=f"[0:00] Me: {filler}\n[0:30] Them: so the Pricing for Acme is {filler}\n")
    c, _, _ = make(home)
    with c:
        assert c.get("/search?q=").json() == [] and c.get("/search").json() == []
        r = c.get("/search?q=pricing").json()
        assert [(x["id"], x["match"]) for x in r] == [
            ("t1", "title"), ("n2", "notes"), ("n1", "notes"), ("u1", "user_notes"), ("x1", "transcript")]
        assert set(r[0]) == {"id", "title", "started_at", "status", "folder", "match", "snippet"}
        assert r[0]["snippet"] == "Pricing review"
        assert r[2]["snippet"] == "Weekly Plans Pricing page for Acme ships soon"
        snip = r[4]["snippet"]
        assert "Pricing for Acme" in snip and "[0:30]" not in snip and "Them:" not in snip
        assert snip.startswith("…") and snip.endswith("…") and len(snip) <= 125
        inner = snip.strip("…").split()
        assert all(w in ("so", "the", "Pricing", "for", "Acme", "is") or w.startswith("word") for w in inner)
        assert [x["id"] for x in c.get("/search?q=ACME pricing").json()] == ["n2", "n1", "u1", "x1"]
        assert c.get("/search?q=pricing zebra").json() == []
        assert len(c.get("/search?q=pricing&limit=2").json()) == 2


def test_snippet_word_boundaries():
    text = "alpha " * 40 + "needle in the haystack " + "omega " * 40
    out = library.snippet(text, ["needle"])
    assert "needle" in out and out.startswith("…alpha") and out.endswith("omega…")
    assert library.snippet("short text", ["x"]) == "short text"


# ----- chats -----

def test_chats(home):
    c, _, rt = make(home)
    with c:
        upload(c, title="Launch")
        wait(c, RID)
        cid = c.post(f"/recordings/{RID}/ask", json={"question": "TL;DR?"}).json()["chat_id"]
        r = c.post(f"/recordings/{RID}/ask", json={
            "question": "More?", "chat_id": cid,
            "history": [{"role": "user", "content": "ignored"}, {"role": "assistant", "content": "ignored"}]})
        assert r.json()["chat_id"] == cid
        msgs = rt.fake.requests[-1]["messages"]
        assert [m["content"] for m in msgs[1:]] == ["TL;DR?", "**Short** answer", "More?"]
        lib = c.post("/ask", json={"question": "Across everything?"}).json()["chat_id"]
        assert {x["id"] for x in c.get("/chats").json()} == {lib, cid}
        mine = c.get(f"/chats?note_id={RID}").json()
        assert mine == [{"id": cid, "title": "TL;DR?", "note_id": RID, "note_title": "Launch",
                         "updated_at": mine[0]["updated_at"], "preview": "Short answer"}]
        full = c.get(f"/chats/{cid}").json()
        assert set(full) == {"id", "title", "note_id", "created_at", "updated_at", "turns"}
        assert [(t["role"], t["content"]) for t in full["turns"]] == [
            ("user", "TL;DR?"), ("assistant", "**Short** answer"), ("user", "More?"),
            ("assistant", "**Short** answer")]
        assert all(t["at"] for t in full["turns"])
        assert json.loads((home / "chats" / f"{cid}.json").read_text())["id"] == cid
        assert c.post("/ask", json={"question": "x", "chat_id": cid}).status_code == 409
        assert c.post("/ask", json={"question": "x", "chat_id": "missing"}).status_code == 404
        assert c.get(f"/chats/{lib}").json()["note_id"] is None
        assert c.delete(f"/chats/{cid}").status_code == 204
        assert c.get(f"/chats/{cid}").status_code == 404 and c.delete(f"/chats/{cid}").status_code == 404


def test_old_clients_history_continues_one_chat(home):
    c, _, _ = make(home)
    with c:
        upload(c)
        wait(c, RID)
        first = c.post(f"/recordings/{RID}/ask", json={"question": "One?"}).json()["chat_id"]
        hist = [{"role": "user", "content": "One?"}, {"role": "assistant", "content": "**Short** answer"}]
        second = c.post(f"/recordings/{RID}/ask", json={"question": "Two?", "history": hist}).json()["chat_id"]
        assert second == first and len(c.get("/chats").json()) == 1
        other = c.post(f"/recordings/{RID}/ask", json={
            "question": "Three?", "history": [{"role": "user", "content": "Elsewhere"},
                                              {"role": "assistant", "content": "ok"}]}).json()["chat_id"]
        assert other != first
        chat = c.get(f"/chats/{other}").json()
        assert chat["title"] == "Elsewhere" and len(chat["turns"]) == 4


# ----- language -----

def test_language(home):
    c, p, _ = make(home)
    with c:
        assert upload(c, language="klingon").status_code == 422
        upload(c, language="DE")
        rec = wait(c, RID)
        assert rec["language"] == "de" and p.langs == ["de"]
        upload(c, rid="auto1", language="auto")
        wait(c, "auto1")
        assert p.langs[-1] is None


def test_backends_get_language():
    class B:
        calls = []

        def transcribe(self, audio, language=None):
            self.calls.append(language)
            return [(0, 1, "hi")]
    b = B()
    transcribe_tracks(b, tone(1), tone(1), "fr")
    assert b.calls == ["fr", "fr"]


def test_backend_language_args(monkeypatch):
    import subprocess
    import sys
    import types
    from oatmeal_server import transcribe as tr

    seen = {}

    def mlx_transcribe(audio, **kw):
        seen["mlx"] = kw.get("language")
        return {"segments": []}
    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=mlx_transcribe))
    tr.MlxBackend("m")._segments(tone(1), "es")

    class FW:
        def transcribe(self, audio, **kw):
            seen["fw"] = kw.get("language")
            return [], None
    fw = tr.FasterWhisperBackend("m", "cpu")
    fw._model = FW()
    fw._segments(tone(1), None)

    langs = []

    def fake_run(cmd, **kw):
        langs.append(cmd[cmd.index("-l") + 1])
        with open(cmd[cmd.index("-of") + 1] + ".json", "w") as f:
            f.write('{"transcription": []}')
    monkeypatch.setattr(subprocess, "run", fake_run)
    tr.WhisperCppBackend("m")._segments(tone(1), "ja")
    tr.WhisperCppBackend("m")._segments(tone(1), None)
    assert seen == {"mlx": "es", "fw": None} and langs == ["ja", "auto"]


# ----- web -----

def test_web_pages(home):
    c, _, _ = make(home)
    with c:
        c.post("/folders", json={"name": "Clients"})
        upload(c, user_notes="- Said hello")
        wait(c, RID)
        c.post(f"/recordings/{RID}/ask", json={"question": "Who spoke?"})
        lst = c.get("/").text
        assert 'id="search"' in lst and "fetch('/search?q='" in lst
        assert '<a href="/" aria-current="true">All</a>' in lst and ">Clients<span" in lst
        assert ">Chats<" in lst and f'href="/n/{RID}?chat=' in lst and "Who spoke?" in lst
        assert 'class="recipe"' not in lst
        c.patch(f"/recordings/{RID}", json={"notes": "# Weekly sync\n\n### Hello\n- Said hello\n- Added later\n"})
        page = c.get(f"/n/{RID}").text
        assert 'id="tpl"' in page and '<option value="sales">Sales call</option>' in page
        assert '<option value="auto" selected>Auto · Sales call</option>' in page
        assert 'id="fld"' in page and ">No folder<" in page
        assert 'id="edit"' in page and 'id="editor" hidden' in page
        assert '<h3 class="ai">Hello</h3>' in page
        assert '<li class="b0 u" style="--l:0"><span>Said hello' in page  # typed during the meeting
        assert '<li class="b0 u" style="--l:0"><span>Added later' in page
        assert "/regenerate" in page and "chat_id" in page


def test_store_ignores_new_files(home):
    c, _, _ = make(home)
    with c:
        c.post("/folders", json={"name": "A"})
        c.post("/recipes", json={"label": "A", "prompt": "B"})
        c.post("/templates", json={"name": "A", "sections": [{"heading": "B"}]})
    assert Store(home).all() == []


def test_template_guidance_is_stripped_from_headings():
    from oatmeal_server.summarize import strip_guidance
    sections = [{"heading": "Updates", "guidance": "Progress and news, by project or by person."}]
    md = "# T\n\n### Updates — Progress and news, by project or by person.\n- a\n### Other\n- b\n"
    assert strip_guidance(md, sections) == "# T\n\n### Updates\n- a\n### Other\n- b\n"
