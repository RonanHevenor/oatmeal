import json

import httpx
import pytest

from oatmeal_server import summarize as sm

TRANSCRIPT = """\
[0:00] Me: Okay let's go through the launch plan for the mobile app.
[0:10] Them: Sure. Beta is ready, we have about 40 testers signed up.
[0:25] Them: Sarah will send the release notes by Thursday.
[0:40] Me: I'll update the pricing page before we go live.
[1:05] Them: Do we know if legal signed off on the terms yet?
[1:20] Me: Not sure, nobody has heard back.
"""

SLICE = """- Beta ready; ~40 testers signed up
  - Release notes due Thursday
- Legal sign-off on terms unknown

ACTION: Send release notes | Sarah | “Sarah will send the release notes by Thursday”
ACTION: Update pricing page | Me | “I'll update the pricing page before we go live”
ACTION: Book a venue | ? | “we will book the venue next week”
"""

NOTES = """Sure! Here are the notes:

# Mobile app launch

### Beta status
- Beta ready; ~40 testers signed up

### Next steps
- [ ] Send release notes — Sarah
- [ ] Update pricing page — Me

### Open questions
- Legal sign-off on terms?
"""


class FakeOllama:
    """httpx transport that answers /api/chat like Ollama and records the requests."""

    def __init__(self, slice_notes=SLICE, notes=NOTES):
        self.requests = []
        self.slice_notes, self.notes = slice_notes, notes

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append(body)
        content = self.slice_notes if "<transcript>" in body["messages"][-1]["content"] else self.notes
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}, "done": True})

    def client(self):
        return sm.Ollama("http://ollama", transport=httpx.MockTransport(self))


def test_pipeline_end_to_end():
    fake = FakeOllama()
    title, notes, details = sm.summarize(TRANSCRIPT, 90, "gemma4:26b-mlx", client=fake.client())
    assert title == "Mobile app launch"
    assert notes.startswith("# Mobile app launch\n")  # preamble stripped
    # hallucinated commitment (quote not in transcript) removed
    assert [a["task"] for a in details["action_items"]] == ["Send release notes", "Update pricing page"]
    assert details["action_items"][0]["owner"] == "Sarah"
    slice_req, write_req = fake.requests
    assert slice_req["stream"] is False and "format" not in slice_req
    assert slice_req["options"]["temperature"] == 0.2
    assert slice_req["options"]["num_ctx"] in sm.CTX_BUCKETS
    assert write_req["think"] is False and slice_req["think"] is False  # gemma4 thinks by default
    written = write_req["messages"][1]["content"]
    assert "- Send release notes — Sarah" in written and "Book a venue" not in written
    assert "ACTION:" not in written and "“Sarah will" not in written  # quotes stay out of the writer
    assert "Release notes due Thursday" in written


def test_no_commitments_tells_writer_to_skip_next_steps():
    fake = FakeOllama(slice_notes="- Just a chat\n")
    _, _, details = sm.summarize(TRANSCRIPT, 90, "m", client=fake.client())
    assert details["action_items"] == []
    assert "leave out Next steps" in fake.requests[1]["messages"][1]["content"]


def test_think_param():
    fake = FakeOllama()
    sm.summarize(TRANSCRIPT, 90, "qwen3.8:27b-mlx", client=fake.client())
    assert fake.requests[1]["think"] is False
    fake = FakeOllama()
    sm.summarize(TRANSCRIPT, 90, "llama3.1:8b", client=fake.client())
    assert all("think" not in r for r in fake.requests)


def test_pull_actions():
    rest, actions = sm.pull_actions(SLICE + "Commitments:\n")
    assert "ACTION" not in rest and "Commitments" not in rest and rest.startswith("- Beta ready")
    assert [(a["task"], a["owner"]) for a in actions] == [
        ("Send release notes", "Sarah"), ("Update pricing page", "Me"), ("Book a venue", None)]
    _, plain = sm.pull_actions('- ACTION: Call Bob | Ana | "Ana, call Bob tomorrow"')
    assert plain == [{"task": "Call Bob", "owner": "Ana", "quote": "Ana, call Bob tomorrow"}]


def test_verify_requires_quote_and_dedupes():
    acts = [{"task": "Send release notes", "owner": "Sarah", "quote": "Sarah will send the release notes by Thursday"},
            {"task": "send release notes", "owner": None, "quote": "Sarah will send the release notes"},
            {"task": "x", "owner": None, "quote": ""}]
    assert [a["owner"] for a in sm.verify_actions(acts, TRANSCRIPT)] == ["Sarah"]


def test_verify_tolerates_asr_drift():
    acts = [{"task": "x", "owner": None, "quote": "Sarah will send the release note by Thursday."}]
    assert len(sm.verify_actions(acts, TRANSCRIPT)) == 1


def test_time_slices_cover_everything_in_order():
    lines = [f"[{m}:00] Them: line {m}" for m in range(60)]
    transcript = "\n".join(lines)
    slices = sm.time_slices(transcript, 3600)
    assert len(slices) == 5  # ~12 minutes each
    assert "\n".join(slices).splitlines() == lines
    assert sm.span_of(slices[0]) == "0:00–11:00"
    assert sm.time_slices(transcript, 300) == [transcript]


def test_long_meeting_gets_one_call_per_slice_plus_combine():
    transcript = "\n".join(f"[{m}:00] Them: " + "word " * 40 for m in range(60))
    fake = FakeOllama()
    _, _, details = sm.summarize(transcript, 3600, "m", client=fake.client())
    assert len(fake.requests) == 6
    assert len(details["parts"]) == 5 and details["parts"][4].startswith("## Part 5 of 5 (48:00–59:00)")
    assert all(r["options"]["num_ctx"] <= sm.CTX_CAP for r in fake.requests)
    assert "## Part 5 of 5" in fake.requests[-1]["messages"][1]["content"]


def test_num_ctx():
    assert sm.num_ctx_for(0) == 8192
    assert sm.num_ctx_for(35000) == 32768  # 10k prompt + 8k reply room
    assert sm.num_ctx_for(10**7) == 49152


def test_budget_and_clean():
    assert sm.word_budget(60) == 118 and sm.word_budget(1800) == 640 and sm.word_budget(10**5) == 850
    assert sm.word_budget(1) == 100
    assert sm.clean_notes("```markdown\n# T\n- a\n```", "x") == "# T\n- a\n"
    assert sm.clean_notes("### Topic\n- a", "Fallback") == "# Fallback\n\n### Topic\n- a\n"
    assert sm.clean_notes("just text", "F") == "# F\n\njust text\n"


def test_duration_falls_back_to_last_timestamp():
    assert sm.last_timestamp("[0:00:05] a\n[1:02:03] b\n") == 3723
    assert sm.last_timestamp("[0:05] Me: a\n[12:34] Them: b") == 754


def test_unreachable_raises():
    def down(request):
        raise httpx.ConnectError("refused", request=request)
    client = sm.Ollama("http://x", transport=httpx.MockTransport(down))
    with pytest.raises(sm.LLMUnavailable):
        sm.summarize(TRANSCRIPT, 90, "m", client=client)


def test_tiny_transcript_skips_the_llm():
    fake = FakeOllama()
    assert sm.summarize("[0:00] Me: testing one two", 3, "m", client=fake.client()) == (
        "", "", {"parts": [], "action_items": [], "template": None})
    assert fake.requests == []
