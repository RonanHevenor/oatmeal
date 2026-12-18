import io
import json

from oatmeal_server.store import Store, folder_prefix, safe_title


def make(store, rid="abcdef12-3456", started="2026-12-17T14:05:00-05:00", system=False):
    return store.create(rid, started, 61.5, "Mac", io.BytesIO(b"mic"), io.BytesIO(b"sys") if system else None)


def test_create_layout(home):
    s = Store(home)
    meta, created = make(s, system=True)
    assert created and meta["status"] == "queued"
    folder = s.dir("abcdef12-3456")
    assert folder.name == "2026-12-17 1405 abcdef12"
    assert (folder / "mic.m4a").read_bytes() == b"mic"
    assert (folder / "system.m4a").read_bytes() == b"sys"
    assert json.loads((folder / "meta.json").read_text())["device"] == "Mac"


def test_create_idempotent(home):
    s = Store(home)
    make(s)
    meta, created = make(s)
    assert not created and meta["id"] == "abcdef12-3456"
    assert len(list(home.iterdir())) == 1


def test_rename_on_title(home):
    s = Store(home)
    make(s)
    s.write_text("abcdef12-3456", "notes.md", "# x\n")
    s.set_title("abcdef12-3456", "Budget / Q3: review?")
    folder = s.dir("abcdef12-3456")
    assert folder.name == "2026-12-17 1405 Budget Q3 review"
    assert (folder / "notes.md").exists()
    assert s.meta("abcdef12-3456")["title"] == "Budget / Q3: review?"


def test_title_collision(home):
    s = Store(home)
    make(s, "aaaaaaaa-1")
    make(s, "bbbbbbbb-2")
    s.set_title("aaaaaaaa-1", "Standup")
    s.set_title("bbbbbbbb-2", "Standup")
    names = sorted(p.name for p in home.iterdir())
    assert names == ["2026-12-17 1405 Standup", "2026-12-17 1405 Standup (2)"]


def test_requeue_on_boot(home):
    s = Store(home)
    for i, st in enumerate(["done", "transcribing", "error", "queued", "summarizing"]):
        rid = f"id{i}"
        make(s, rid)
        s.update(rid, status=st, created_at=100 + i)
    s2 = Store(home)  # fresh process
    assert s2.pending() == ["id1", "id3", "id4"]


def test_partial_cleanup(home):
    home.mkdir(parents=True)
    (home / "2026-01-01 0000 x.partial").mkdir()
    Store(home)
    assert not (home / "2026-01-01 0000 x.partial").exists()


def test_list_newest_first(home):
    s = Store(home)
    make(s, "old", "2026-01-01T09:00:00+00:00")
    make(s, "new", "2026-06-01T09:00:00-04:00")
    assert [m["id"] for m in s.all()] == ["new", "old"]


def test_helpers():
    assert folder_prefix("2026-03-04T05:06:07Z") == "2026-03-04 0506"
    assert safe_title('  a:b*c?  ') == "a b c"
