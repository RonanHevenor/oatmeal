import json
import threading
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from oatmeal_server import web
from oatmeal_server.app import create_app
from oatmeal_server.config import Settings

EST = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 17, 18, 0, tzinfo=EST)  # Thursday

NOTES = """# Pricing review

Ana and Ben went over annual pricing.

### Pricing: Annual vs Monthly
- Annual at **$96**
  - *Monthly* stays $10
    - deeper
- Launch in Jan

---

### Next steps
- [ ] Draft the page — Ana
- [x] Send numbers
"""
TRANSCRIPT = "[0:00] Me: hello there\n[0:03] Me: second line\n[0:07] Them: hi <b>\n[1:02:03] Me: bye\n"


def seed(home, rid, status="done", title="Pricing review", started="2026-12-17T15:43:00-05:00", notes=NOTES,
         transcript=TRANSCRIPT, duration=2040.0, device="iPhone"):
    d = home / f"2026-12-17 1543 {rid}"
    d.mkdir(parents=True)
    meta = {"id": rid, "title": title, "status": status, "error": None, "started_at": started,
            "duration": duration, "device": device, "has_system": True, "created_at": 0}
    (d / "meta.json").write_text(json.dumps(meta))
    if notes is not None:
        (d / "notes.md").write_text(notes)
    if transcript is not None:
        (d / "transcript.txt").write_text(transcript)


class Rt:
    backend_name, whisper_model, llm = "fake", "fake", None


def client(home, token=None, notes=None):
    app = create_app(Settings(home=home, token=token), lambda m, s: "", notes or (lambda t, d, u, ti: ("", "")), Rt())
    return TestClient(app)


def test_markdown_escapes_and_structure():
    out = web.render_markdown("# Title\n\nHi <script>alert(1)</script> & co\n\n### Head <i>\n- a\n  - b\n"
                              "- [ ] todo **x**\n- [x] done *y*\n---\n")
    assert "<script>" not in out and "&lt;script&gt;" in out and "&amp; co" in out
    assert "Title" not in out  # title line skipped
    assert "<h3>Head &lt;i&gt;</h3>" in out
    assert 'class="b0" style="--l:0"' in out and 'class="b1" style="--l:1"' in out
    assert 'class="task"' in out and "<strong>x</strong>" in out
    assert 'class="task done"' in out and "<em>y</em>" in out
    assert "---" not in out and "<hr" not in out


def test_markdown_nesting_levels_and_paragraphs():
    out = web.render_markdown(NOTES)
    assert '--l:2' in out
    assert out.count("<ul>") == 2 and out.count("<h3>") == 2
    assert "<p>Ana and Ben went over annual pricing.</p>" in out
    assert web.render_markdown('**<img src=x onerror=1>**') == "<p><strong>&lt;img src=x onerror=1&gt;</strong></p>"


def test_transcript_merges_and_labels():
    turns = web.parse_transcript(TRANSCRIPT)
    assert [(t["ts"], t["speaker"]) for t in turns] == [("0:00", "Me"), ("0:07", "Them"), ("1:02:03", "Me")]
    assert turns[0]["text"] == "hello there second line"
    out = web.render_transcript(TRANSCRIPT)
    assert out.count('class="turn me"') == 2 and out.count('class="turn them"') == 1
    assert ">ME<" in out and ">THEM<" in out and "hi &lt;b&gt;" in out
    solo = web.render_transcript("[0:00] one\n[0:04] two\n")
    assert solo.count('class="turn solo"') == 2 and "who" not in solo


def test_day_labels_and_clock():
    def at(s):
        return datetime.fromisoformat(s)
    assert web.day_label(at("2026-12-17T09:00:00-05:00"), NOW) == "Today"
    assert web.day_label(at("2026-12-16T23:59:00-05:00"), NOW) == "Yesterday"
    assert web.day_label(at("2026-12-14T10:00:00-05:00"), NOW) == "Monday"
    assert web.day_label(at("2026-12-08T10:00:00-05:00"), NOW) == "Tue Dec 8"
    assert web.day_label(at("2025-12-08T10:00:00-05:00"), NOW) == "Mon Dec 8, 2025"
    assert web.clock(at("2026-12-17T15:43:00-05:00")) == "3:43 PM"
    assert web.clock(at("2026-12-17T00:05:00-05:00")) == "12:05 AM"
    assert web.minutes(2040) == "34 min" and web.minutes(10) == "1 min" and web.minutes(3900) == "1 hr 5 min"


def test_tint_stable():
    assert web.tint("abc") == web.tint("abc") and web.tint("abc") in web.TINTS
    assert len({web.tint(str(i)) for i in range(50)}) == 5


def test_pages_render(home):
    seed(home, "aaa")
    seed(home, "bbb", title=None, started="2026-12-10T09:00:00-05:00", notes=None)
    with client(home) as c:
        r = c.get("/")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
        assert ">Notes</h1>" in r.text and "Pricing review" in r.text and "Untitled" in r.text
        assert "34 min · iPhone" in r.text and 'href="/n/aaa"' in r.text and "3:43 PM" in r.text
        assert 'data-poll="60000"' in r.text
        n = c.get("/n/aaa")
        assert n.status_code == 200 and "<title>Pricing review</title>" in n.text
        assert "Pricing: Annual vs Monthly" in n.text and 'id="copy"' in n.text
        assert 'id="transcript" hidden' in n.text and ">ME<" in n.text
        t = c.get("/n/aaa?tab=transcript")
        assert 'id="notes" hidden' in t.text and 'id="transcript" hidden' not in t.text
        assert c.get("/n/nope").status_code == 404
        assert c.get("/recordings").status_code == 200  # API unchanged


def test_processing_autorefresh(home):
    seed(home, "ccc", status="summarizing", title=None, notes=None)
    seed(home, "ddd")
    gate = threading.Event()
    with client(home, notes=lambda t, d, u, ti: (gate.wait(5), ("", ""))[1]) as c:
        r = c.get("/")
        assert 'data-poll="6000"' in r.text and "fetch('/recordings'" in r.text
        assert 'class="dot live"' in r.text and "Writing notes" in r.text
        n = c.get("/n/ccc")
        assert 'class="field"' in n.text and n.text.count("<i style") == 35 and "Writing notes" in n.text
        assert 'data-poll="6000"' in n.text and 'data-ids="ccc"' in n.text and 'id="copy"' not in n.text
        assert 'data-poll="60000"' in c.get("/n/ddd").text
        gate.set()


def test_token_cookie_flow(home):
    seed(home, "aaa")
    with client(home, token="s3cret") as c:
        assert c.get("/").status_code == 401
        assert c.get("/?token=wrong").status_code == 401
        r = c.get("/n/aaa?tab=transcript&token=s3cret", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/n/aaa?tab=transcript"
        cookie = r.headers["set-cookie"]
        assert "oatmeal_token=s3cret" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
        assert c.get("/").status_code == 200  # cookie jar now carries it
        assert c.get("/recordings").status_code == 200
        c.cookies.clear()
        assert c.get("/recordings").status_code == 401
        assert c.get("/recordings", headers={"Authorization": "Bearer s3cret"}).status_code == 200
