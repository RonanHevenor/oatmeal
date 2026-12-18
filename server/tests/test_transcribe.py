import numpy as np

from oatmeal_server.transcribe import (
    Backend, clean_segments, collapse_loops, format_transcript, merge_tracks, stamp, transcribe_tracks,
    voiced_mask,
)

from conftest import tone


def test_stamp():
    assert stamp(0) == "[0:00]"
    assert stamp(65.9) == "[1:05]"
    assert stamp(3599) == "[59:59]"
    assert stamp(3600) == "[1:00:00]"
    assert stamp(3725) == "[1:02:05]"


def test_format_single_and_two_track():
    assert format_transcript([(1, 2, "hello"), (70, 71, "bye")]) == "[0:01] hello\n[1:10] bye\n"
    rows = [(1, 2, "Me", "hi"), (3700, 3701, "Them", "late")]
    assert format_transcript(rows) == "[0:01] Me: hi\n[1:01:40] Them: late\n"
    assert format_transcript([]) == ""


def test_merge_labels_and_order():
    me = [(0.0, 2.0, "Hi, can you hear me?"), (10.0, 12.0, "Great, let's start.")]
    them = [(3.0, 5.0, "Yes, loud and clear."), (13.0, 15.0, "Sounds good.")]
    rows = merge_tracks(me, them)
    assert [(r[2], r[3]) for r in rows] == [
        ("Me", "Hi, can you hear me?"), ("Them", "Yes, loud and clear."),
        ("Me", "Great, let's start."), ("Them", "Sounds good."),
    ]


def test_echo_dropped_when_overlapping_and_similar():
    them = [(5.0, 9.0, "We should ship the beta on Friday.")]
    me = [
        (5.3, 9.2, "we should ship the beta on friday"),   # echo bleed: dropped
        (20.0, 22.0, "We should ship the beta on Friday."),  # same words, later: kept (a real repeat)
        (5.5, 8.0, "Wait, which Friday?"),                   # overlaps but different: kept
    ]
    rows = merge_tracks(me, them)
    me_texts = [r[3] for r in rows if r[2] == "Me"]
    assert "we should ship the beta on friday" not in me_texts
    assert "We should ship the beta on Friday." in me_texts
    assert "Wait, which Friday?" in me_texts


def test_echo_partial_overlap_substring():
    them = [(0.0, 10.0, "Okay so the budget for next quarter is going to be tight, we need cuts.")]
    me = [(3.0, 6.0, "the budget for next quarter is going to be tight")]
    assert [r[2] for r in merge_tracks(me, them)] == ["Them"]


def test_collapse_loops():
    assert collapse_loops("no no no no no way") == "no way"
    assert collapse_loops("I think so. I think so. I think so. I think so.") == "I think so."
    assert collapse_loops("I really really like it") == "I really really like it"


def test_clean_segments_drops_hallucinations_and_repeats():
    segs = [
        (0, 2, "Hello there."),
        (2, 4, " "),
        (4, 6, "Thanks for watching!"),
        (6, 8, "This is a long sentence that loops."),
        (8, 10, "This is a long sentence that loops."),
        (10, 12, "This is a long sentence that loops."),
        (12, 13, "Yeah."), (13, 14, "Yeah."), (14, 15, "Yeah."), (15, 16, "Yeah."),
        (16, 18, "Done."),
    ]
    texts = [t for _, _, t in clean_segments(segs)]
    assert texts == ["Hello there.", "This is a long sentence that loops.", "Yeah.", "Yeah.", "Done."]


def test_clean_segments_drops_silent_spans():
    audio = np.concatenate([tone(5), np.zeros(16000 * 10, np.float32), tone(5)])
    segs = [(0, 5, "real speech"), (6, 14, "hallucinated in silence"), (15, 20, "more speech")]
    assert [t for _, _, t in clean_segments(segs, audio)] == ["real speech", "more speech"]


def test_voiced_mask_silence():
    assert not voiced_mask(np.zeros(16000, np.float32)).any()
    assert voiced_mask(tone(1)).all()


class Fake(Backend):
    name = "fake"

    def __init__(self, segs):
        super().__init__("fake")
        self.segs = segs
        self.calls = 0

    def _segments(self, audio, language=None):
        self.calls += 1
        self.language = language
        return self.segs.pop(0)


def test_silent_track_skips_model():
    b = Fake([[(0, 1, "x")]])
    assert b.transcribe(np.zeros(16000 * 5, np.float32)) == []
    assert b.calls == 0


def test_transcribe_tracks_two_track():
    b = Fake([[(0.0, 2.0, "hi")], [(0.5, 2.0, "hello from the call")]])
    out = transcribe_tracks(b, tone(3), tone(3))
    assert out == "[0:00] Me: hi\n[0:00] Them: hello from the call\n"
