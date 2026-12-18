"""HTTP API (see SPEC.md)."""

from __future__ import annotations

import hmac
import logging
import math
import os
import re
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from . import __version__, discovery, hardware, web
from . import templates as tpl
from .config import Settings, load
from .library import Builtin, Chats, Folders, Recipes, Templates, search
from .live import TRACKS, Live, LiveFn
from .store import ID_RE, Store, parse_started_at
from .worker import NotesFn, TranscribeFn, Worker

log = logging.getLogger("oatmeal")
COOKIE = "oatmeal_token"
LANG_RE = re.compile(r"^[a-z]{2,3}$")


class PriorityLock:
    """One user of the Whisper model at a time; urgent (live) holders go ahead of waiting batch work."""

    def __init__(self):
        self._cond = threading.Condition()
        self._held = False
        self._urgent = 0

    @contextmanager
    def hold(self, urgent: bool = False):
        with self._cond:
            if urgent:
                self._urgent += 1
            try:
                while self._held or (not urgent and self._urgent):
                    self._cond.wait()
            finally:
                if urgent:
                    self._urgent -= 1
            self._held = True
        try:
            yield
        finally:
            with self._cond:
                self._held = False
                self._cond.notify_all()


class _Locked:
    """Backend proxy that takes the model lock per track, so live chunks can slip in between tracks."""

    def __init__(self, backend, lock: PriorityLock):
        self.backend, self.lock = backend, lock

    def transcribe(self, audio, language=None):
        with self.lock.hold():
            return self.backend.transcribe(audio, language)


class Runtime:
    """Resolves backend + LLM from settings and builds the worker's transcribe/notes functions."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.backend_name = hardware.detect_backend(settings.backend, settings.whispercpp_model)
        self.whisper_model = settings.whisper_model or hardware.whisper_model_for(
            self.backend_name, whispercpp_model=settings.whispercpp_model)
        self._llm = settings.llm
        self._llm_checked = -1e9
        self._backend = None
        self._lock = threading.Lock()
        self.whisper_lock = PriorityLock()

    @property
    def llm(self) -> str | None:
        if not self._llm and time.monotonic() - self._llm_checked > 60:  # don't probe Ollama on every /health
            self._llm_checked = time.monotonic()
            pulled = hardware.ollama_models(self.settings.ollama_url, timeout=2)
            if pulled:
                model, is_pulled = hardware.pick_llm(pulled, hardware.ram_gb())
                self._llm = model if is_pulled else None
        return self._llm

    def backend(self):
        from .transcribe import make_backend

        with self._lock:
            if self._backend is None:
                self._backend = make_backend(self.backend_name, self.whisper_model)
            return self._backend

    def transcribe(self, mic: Path, system: Path | None, language: str | None = None) -> str:
        from .audio import decode
        from .transcribe import transcribe_tracks

        backend = _Locked(self.backend(), self.whisper_lock)
        return transcribe_tracks(backend, decode(mic), decode(system) if system else None, language)

    def transcribe_chunk(self, path: Path, language: str | None = None):
        from .audio import decode
        from .transcribe import transcribe_chunk

        audio = decode(path)
        backend = self.backend()
        with self.whisper_lock.hold(urgent=True):
            return transcribe_chunk(backend, audio, language)

    def notes(self, transcript: str, duration: float, user_notes: str | None = None,
              title: str | None = None, template=None, templates: list[dict] | None = None,
              attendees: list[str] | None = None) -> tuple[str, str, str | None]:
        from .summarize import LLMUnavailable, summarize

        model = self.llm
        if not model:
            raise LLMUnavailable("no Ollama model available")
        title, md, details = summarize(transcript, duration, model, url=self.settings.ollama_url,
                                       user_notes=user_notes, title=title, template=template,
                                       templates=templates, attendees=attendees)
        return title, md, details.get("template")

    def client(self):
        """Ollama client for the ask endpoints (5-minute ceiling: someone is waiting on the reply)."""
        from .summarize import Ollama

        return Ollama(self.settings.ollama_url, timeout=300)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class AskBody(BaseModel):
    question: str
    history: list[Turn] = []
    chat_id: str | None = None


class LiveAskBody(AskBody):
    user_notes: str | None = None
    title: str | None = None


class PatchBody(BaseModel):
    title: str | None = None
    user_notes: str | None = None
    notes: str | None = None
    template: str | None = None
    folder: str | None = None  # explicit null clears it


class Section(BaseModel):
    heading: str
    guidance: str = ""


class TemplateBody(BaseModel):
    name: str
    sections: list[Section]


class RecipeBody(BaseModel):
    label: str
    prompt: str


class FolderBody(BaseModel):
    name: str


ASK_RECENT = 30


def split_attendees(value: str | None) -> list[str]:
    seen, out = set(), []
    for name in (value or "").split(","):
        name = " ".join(name.split())
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def norm_language(value: str | None) -> str:
    """"auto" or a lowercase ISO-639-1 code; 422 otherwise."""
    v = (value or "").strip().lower()
    if v in ("", "auto"):
        return "auto"
    if not LANG_RE.match(v):
        raise HTTPException(422, "invalid language")
    return v


def create_app(settings: Settings | None = None, transcribe: TranscribeFn | None = None,
               notes: NotesFn | None = None, runtime: Runtime | None = None,
               live_transcribe: LiveFn | None = None) -> FastAPI:
    settings = settings or load()
    runtime = runtime or Runtime(settings)
    store = Store(settings.home)
    templates, recipes = Templates(settings.home), Recipes(settings.home)
    folders, chats = Folders(settings.home), Chats(settings.home)

    def finished(rid: str) -> bool:
        return store.exists(rid) and store.read_text(rid, "transcript.txt") is not None

    live = Live(settings.home, live_transcribe or getattr(runtime, "transcribe_chunk", None), finished)
    tailnet = discovery.Tailnet()
    advertiser = None
    worker = Worker(store, transcribe or runtime.transcribe, notes or runtime.notes, templates=templates.all,
                    on_transcript=live.discard)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal advertiser
        worker.start()
        live.start()
        tailnet.get()  # first lookup in the background
        if settings.bonjour and os.environ.get("OATMEAL_BONJOUR", "1").strip().lower() not in ("0", "false", "no", "off"):
            advertiser = discovery.Advertiser(settings.port, __version__, tailnet)
            advertiser.start()
        log.info("oatmeal %s: home=%s backend=%s whisper=%s llm=%s", __version__, settings.home,
                 runtime.backend_name, runtime.whisper_model, runtime.llm)
        yield
        if advertiser:
            advertiser.stop()
        live.stop()
        worker.stop()

    app = FastAPI(title="oatmeal", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.store, app.state.worker, app.state.runtime = store, worker, runtime
    app.state.live, app.state.chats, app.state.templates = live, chats, templates
    app.state.recipes, app.state.folders, app.state.tailnet = recipes, folders, tailnet

    @app.middleware("http")
    async def auth(request: Request, call_next):
        if settings.token:
            def ok(value: str) -> bool:
                return hmac.compare_digest(value.encode(), settings.token.encode())

            got = request.headers.get("authorization", "")
            bearer = got[7:] if got.startswith("Bearer ") else ""
            query = request.query_params.get("token")
            if query is not None and request.method in ("GET", "HEAD") and ok(query):
                # Browsers can't send a Bearer header: take the token once, keep it in a cookie.
                rest = [(k, v) for k, v in request.query_params.multi_items() if k != "token"]
                url = request.url.replace(query=urlencode(rest))
                resp = RedirectResponse(str(url.path) + (f"?{url.query}" if url.query else ""), status_code=303)
                resp.set_cookie(COOKIE, settings.token, max_age=400 * 86400, httponly=True, samesite="lax", path="/")
                return resp
            if not (ok(bearer) or ok(request.cookies.get(COOKIE, ""))):
                return JSONResponse({"detail": "unauthorized"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
        return await call_next(request)

    ask_lock = threading.Lock()  # one question at a time; the worker keeps running

    def summary(m: dict) -> dict:
        out = {k: m.get(k) for k in ("id", "title", "status", "started_at", "duration", "device")}
        out["attendees"] = list(m.get("attendees") or [])
        out["folder"] = m.get("folder")
        out["template"] = m.get("template") or tpl.AUTO
        out["template_used"] = m.get("template_used")
        out["language"] = m.get("language") or "auto"
        return out

    def detail(rid: str) -> dict:
        m = get_meta(rid)
        return {
            **summary(m),
            "error": m.get("error"),
            "transcript": store.read_text(rid, "transcript.txt"),
            "notes": store.read_text(rid, "notes.md"),
            "ai_notes": store.read_text(rid, "ai_notes.md"),
            "user_notes": store.read_text(rid, "user_notes.md"),
        }

    def llm_or_503() -> str:
        model = runtime.llm
        if not model:
            raise HTTPException(503, "no LLM available")
        return model

    def question_of(body: AskBody) -> str:
        q = body.question.strip()
        if not q:
            raise HTTPException(422, "empty question")
        return q

    def get_meta(rid: str) -> dict:
        if not store.exists(rid):
            raise HTTPException(404, "not found")
        return store.meta(rid)

    def template_or_422(value: str | None) -> str:
        v = (value or "").strip() or tpl.AUTO
        if v != tpl.AUTO and templates.get(v) is None:
            raise HTTPException(422, "unknown template")
        return v

    def folder_or_422(value: str | None) -> str | None:
        v = (value or "").strip() or None
        if v is not None and folders.get(v) is None:
            raise HTTPException(422, "unknown folder")
        return v

    # ----- chats -----

    def open_chat(body: AskBody, note_id: str | None) -> tuple[dict | None, list[dict]]:
        """(chat to continue or None, history for the model)."""
        if body.chat_id:
            chat = chats.get(body.chat_id)
            if chat is None:
                raise HTTPException(404, "chat not found")
            if chat.get("note_id") != note_id:
                raise HTTPException(409, "chat belongs to another note")
            return chat, [{"role": t["role"], "content": t["content"]} for t in chat.get("turns", [])]
        history = [t.model_dump() for t in body.history]
        return chats.find_by_history(note_id, history), history

    def save_chat(chat: dict | None, note_id: str | None, history: list[dict], question: str, answer: str) -> str:
        if chat is None:
            first = next((h["content"] for h in history if h["role"] == "user"), question)
            chat = chats.create(note_id, first, history)
        return chats.append(chat["id"], question, answer)["id"]

    # ----- health -----

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "version": __version__,
            "backend": runtime.backend_name,
            "whisper_model": runtime.whisper_model,
            "llm_model": runtime.llm,
            "time": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "tailnet": tailnet.get(),
            "port": settings.port,
        }

    # ----- recordings -----

    @app.post("/recordings")
    def upload(
        id: str = Form(...),
        started_at: str = Form(...),
        duration: float = Form(...),
        device: str = Form(...),
        mic: UploadFile = File(...),
        system: UploadFile | None = File(None),
        title: str | None = Form(None),
        attendees: str | None = Form(None),
        user_notes: str | None = Form(None),
        template: str | None = Form(None),
        folder: str | None = Form(None),
        language: str | None = Form(None),
    ):
        if not ID_RE.match(id):
            raise HTTPException(422, "invalid id")
        try:
            parse_started_at(started_at)
        except ValueError:
            raise HTTPException(422, "invalid started_at") from None
        if store.exists(id):
            return JSONResponse({"id": id, "status": store.meta(id)["status"]}, status_code=200)
        extra = {"template": template_or_422(template), "folder": folder_or_422(folder),
                 "language": norm_language(language), "template_used": None}
        meta, created = store.create(id, started_at, duration, device, mic.file, system.file if system else None,
                                     title=title, attendees=split_attendees(attendees), user_notes=user_notes,
                                     **extra)
        if not created:
            return JSONResponse({"id": id, "status": meta["status"]}, status_code=200)
        worker.enqueue(id)
        return JSONResponse({"id": id, "status": "queued"}, status_code=201)

    @app.get("/recordings")
    def list_recordings(folder: str | None = None):
        items = store.all()
        if folder:
            items = [m for m in items if m.get("folder") == folder]
        return [summary(m) for m in items]

    @app.get("/recordings/{rid}")
    def get_recording(rid: str):
        return detail(rid)

    @app.patch("/recordings/{rid}")
    def patch_recording(rid: str, body: PatchBody):
        get_meta(rid)
        given = body.model_fields_set
        if body.title is not None and not body.title.strip():
            raise HTTPException(422, "empty title")
        changes = {}
        if body.template is not None:
            changes["template"] = template_or_422(body.template)
        if "folder" in given:
            changes["folder"] = folder_or_422(body.folder)
        if body.title is not None:
            with store.lock:
                store.set_title(rid, body.title)
                store.update(rid, title_locked=True)
                if store.meta(rid).get("status") == "done":
                    from .summarize import set_heading
                    for name in ("notes.md", "ai_notes.md"):
                        text = store.read_text(rid, name)
                        if text and text.startswith("# "):
                            store.write_text(rid, name, set_heading(text, body.title.strip()))
        if body.user_notes is not None:
            store.write_text(rid, "user_notes.md", body.user_notes)
        if body.notes is not None:
            store.write_text(rid, "notes.md", body.notes)
        if changes:
            store.update(rid, **changes)
        return detail(rid)

    @app.delete("/recordings/{rid}", status_code=204)
    def delete_recording(rid: str):
        get_meta(rid)
        try:
            store.trash(rid)
        except KeyError:  # lost a race with another delete
            raise HTTPException(404, "not found") from None
        return Response(status_code=204)

    @app.post("/recordings/{rid}/regenerate", status_code=202)
    def regenerate(rid: str):
        get_meta(rid)
        if store.read_text(rid, "transcript.txt") is None:
            raise HTTPException(409, "no transcript yet")
        llm_or_503()
        if worker.busy(rid):
            raise HTTPException(409, "already processing")
        prev = store.meta(rid)
        store.update(rid, status="summarizing", error=None)
        if not worker.try_enqueue(rid):
            store.update(rid, status=prev.get("status"), error=prev.get("error"))
            raise HTTPException(409, "already processing")
        return JSONResponse({"id": rid, "status": "summarizing"}, status_code=202)

    @app.post("/recordings/{rid}/ask")
    def ask_recording(rid: str, body: AskBody):
        from .summarize import LLMUnavailable, ask_meeting

        m = get_meta(rid)
        transcript = store.read_text(rid, "transcript.txt")
        if transcript is None:
            raise HTTPException(409, "no transcript yet")
        question = question_of(body)
        model = llm_or_503()
        chat, history = open_chat(body, rid)
        with ask_lock:
            try:
                answer = ask_meeting(runtime.client(), model, question, m, transcript,
                                     notes=store.read_text(rid, "notes.md") if m.get("status") == "done" else None,
                                     user_notes=store.read_text(rid, "user_notes.md"), history=history)
            except LLMUnavailable as e:
                raise HTTPException(503, f"LLM unavailable: {e}") from None
        return {"answer": answer, "chat_id": save_chat(chat, rid, history, question, answer)}

    @app.post("/ask")
    def ask_all(body: AskBody):
        from .summarize import LLMUnavailable, ask_library

        question = question_of(body)
        model = llm_or_503()
        chat, history = open_chat(body, None)
        meetings = []
        for m in store.all():
            if m.get("status") != "done" or not store.exists(m["id"]):
                continue
            notes = store.read_text(m["id"], "notes.md")
            if notes and notes.strip():
                meetings.append((m, notes))
            if len(meetings) == ASK_RECENT:
                break
        with ask_lock:
            try:
                answer, used = ask_library(runtime.client(), model, question, meetings, history=history)
            except LLMUnavailable as e:
                raise HTTPException(503, f"LLM unavailable: {e}") from None
        return {"answer": answer, "sources": used, "chat_id": save_chat(chat, None, history, question, answer)}

    @app.get("/recordings/{rid}/notes.md")
    def get_notes(rid: str):
        get_meta(rid)
        text = store.read_text(rid, "notes.md")
        if text is None:
            raise HTTPException(404, "notes not ready")
        return PlainTextResponse(text, media_type="text/markdown; charset=utf-8")

    # ----- live -----

    @app.post("/live/{rid}/chunks", status_code=202)
    def live_chunk(
        rid: str,
        seq: int = Form(...),
        offset: float = Form(...),
        track: str = Form(...),
        audio: UploadFile = File(...),
        language: str | None = Form(None),
    ):
        if not ID_RE.match(rid):
            raise HTTPException(422, "invalid id")
        if track not in TRACKS:
            raise HTTPException(422, "track must be mic or system")
        if seq < 0 or not math.isfinite(offset) or offset < 0:
            raise HTTPException(422, "invalid seq or offset")
        lang = norm_language(language)
        live.add_chunk(rid, track, seq, offset, None if lang == "auto" else lang, audio.file)
        return JSONResponse({"id": rid, "seq": seq}, status_code=202)

    @app.get("/live/{rid}")
    def live_get(rid: str, since: int = 0):
        out = live.get(rid, max(0, since))
        if out is None:
            raise HTTPException(404, "no live session")
        return out

    @app.post("/live/{rid}/ask")
    def live_ask(rid: str, body: LiveAskBody):
        from .summarize import LLMUnavailable, ask_live

        got = live.transcript(rid)
        if got is None:
            raise HTTPException(404, "no live session")
        question = question_of(body)
        model = llm_or_503()
        chat, history = open_chat(body, rid)
        transcript, now_s = got
        with ask_lock:
            try:
                answer = ask_live(runtime.client(), model, question, transcript, now_s, title=body.title,
                                  user_notes=body.user_notes, history=history)
            except LLMUnavailable as e:
                raise HTTPException(503, f"LLM unavailable: {e}") from None
        return {"answer": answer, "chat_id": save_chat(chat, rid, history, question, answer)}

    # ----- chats -----

    def note_title(note_id: str | None) -> str | None:
        return store.meta(note_id).get("title") if note_id and store.exists(note_id) else None

    @app.get("/chats")
    def list_chats(note_id: str | None = None):
        out = []
        for c in chats.all():
            if note_id is not None and c.get("note_id") != note_id:
                continue
            out.append({"id": c["id"], "title": c.get("title"), "note_id": c.get("note_id"),
                        "note_title": note_title(c.get("note_id")), "updated_at": c.get("updated_at"),
                        "preview": chats.preview(c)})
        return out

    @app.get("/chats/{cid}")
    def get_chat(cid: str):
        chat = chats.get(cid)
        if chat is None:
            raise HTTPException(404, "not found")
        return chat

    @app.delete("/chats/{cid}", status_code=204)
    def delete_chat(cid: str):
        if not chats.delete(cid):
            raise HTTPException(404, "not found")
        return Response(status_code=204)

    # ----- templates -----

    def template_fields(body: TemplateBody) -> dict:
        name = " ".join(body.name.split())
        sections = [{"heading": " ".join(s.heading.split()), "guidance": " ".join(s.guidance.split())}
                    for s in body.sections]
        if not name or not sections or len(sections) > 12 or any(not s["heading"] for s in sections):
            raise HTTPException(422, "a template needs a name and 1-12 sections with headings")
        return {"name": name, "sections": sections}

    @app.get("/templates")
    def list_templates():
        return templates.all()

    @app.post("/templates", status_code=201)
    def create_template(body: TemplateBody):
        fields = template_fields(body)
        return templates.add(fields, fields["name"])

    @app.put("/templates/{tid}")
    def put_template(tid: str, body: TemplateBody):
        fields = template_fields(body)
        try:
            out = templates.put(tid, fields)
        except Builtin:
            raise HTTPException(403, "built-in templates can't be changed") from None
        if out is None:
            raise HTTPException(404, "not found")
        return out

    @app.delete("/templates/{tid}", status_code=204)
    def delete_template(tid: str):
        try:
            if not templates.delete(tid):
                raise HTTPException(404, "not found")
        except Builtin:
            raise HTTPException(403, "built-in templates can't be deleted") from None
        return Response(status_code=204)

    # ----- recipes -----

    def recipe_fields(body: RecipeBody) -> dict:
        label, prompt = " ".join(body.label.split()), body.prompt.strip()
        if not label or not prompt:
            raise HTTPException(422, "a recipe needs a label and a prompt")
        return {"label": label, "prompt": prompt}

    @app.get("/recipes")
    def list_recipes():
        return recipes.all()

    @app.post("/recipes", status_code=201)
    def create_recipe(body: RecipeBody):
        fields = recipe_fields(body)
        return recipes.add(fields, fields["label"])

    @app.put("/recipes/{iid}")
    def put_recipe(iid: str, body: RecipeBody):
        fields = recipe_fields(body)
        try:
            out = recipes.put(iid, fields)
        except Builtin:
            raise HTTPException(403, "built-in recipes can't be changed") from None
        if out is None:
            raise HTTPException(404, "not found")
        return out

    @app.delete("/recipes/{iid}", status_code=204)
    def delete_recipe(iid: str):
        try:
            if not recipes.delete(iid):
                raise HTTPException(404, "not found")
        except Builtin:
            raise HTTPException(403, "built-in recipes can't be deleted") from None
        return Response(status_code=204)

    # ----- folders -----

    def folder_out(f: dict, metas: list[dict] | None = None) -> dict:
        metas = store.all() if metas is None else metas
        return {"id": f["id"], "name": f["name"], "count": sum(1 for m in metas if m.get("folder") == f["id"])}

    def folder_name(body: FolderBody) -> str:
        name = " ".join(body.name.split())
        if not name:
            raise HTTPException(422, "empty name")
        return name

    @app.get("/folders")
    def list_folders():
        metas = store.all()
        return [folder_out(f, metas) for f in folders.all()]

    @app.post("/folders", status_code=201)
    def create_folder(body: FolderBody):
        name = folder_name(body)
        return folder_out(folders.add({"name": name}, name))

    @app.patch("/folders/{fid}")
    def patch_folder(fid: str, body: FolderBody):
        out = folders.put(fid, {"name": folder_name(body)})
        if out is None:
            raise HTTPException(404, "not found")
        return folder_out(out)

    @app.delete("/folders/{fid}", status_code=204)
    def delete_folder(fid: str):
        if not folders.delete(fid):
            raise HTTPException(404, "not found")
        for m in store.all():
            if m.get("folder") == fid and store.exists(m["id"]):
                store.update(m["id"], folder=None)
        return Response(status_code=204)

    # ----- search -----

    @app.get("/search")
    def search_notes(q: str = "", limit: int = 30):
        return search(store, q, max(1, min(limit, 200)))

    # ----- web -----

    page_headers = {"Cache-Control": "no-store"}

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def notes_list(folder: str | None = None):
        items = store.all()
        all_folders = list_folders()
        current = folder if folder and any(f["id"] == folder for f in all_folders) else None
        shown = [m for m in items if m.get("folder") == current] if current else items
        return HTMLResponse(web.list_page(shown, folders=all_folders, folder=current, chats=list_chats()[:8]),
                            headers=page_headers)

    @app.get("/n/{rid}", response_class=HTMLResponse, include_in_schema=False)
    def notes_page(rid: str, tab: str = "notes"):
        if not store.exists(rid):
            return HTMLResponse("Not found", status_code=404)
        html = web.note_page(store.meta(rid), store.read_text(rid, "notes.md"),
                             store.read_text(rid, "transcript.txt"), tab=tab,
                             ai_notes=store.read_text(rid, "ai_notes.md"),
                             user_notes=store.read_text(rid, "user_notes.md"),
                             templates=templates.all(), folders=folders.all(), recipes=recipes.all())
        return HTMLResponse(html, headers=page_headers)

    @app.head("/health", include_in_schema=False)
    def health_head():
        return Response()

    return app
