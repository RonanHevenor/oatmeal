"""Web notes viewer (SPEC "## Notes"): server-rendered HTML, no build step, no external assets."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone

from .library import BUILTIN_RECIPES
from .store import ACTIVE, parse_started_at

TINTS = ("#DCEBFA", "#FFE0D6", "#E6EAD0", "#EFE3F7", "#F8EDC9")
STATUS_LABEL = {"queued": "Transcribing", "transcribing": "Transcribing", "summarizing": "Writing notes",
                "error": "Failed"}
POLL_ACTIVE_MS, POLL_IDLE_MS = 6000, 60000
RECIPES = tuple((r["label"], r["prompt"]) for r in BUILTIN_RECIPES)  # (chip label, question sent)


def esc(s: object) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def tint(rid: str) -> str:
    """FNV-1a 32-bit over the id's UTF-8 bytes, mod 5. Clients use the same hash."""
    h = 0x811C9DC5
    for b in rid.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return TINTS[h % len(TINTS)]


# ----- dates -----

def _local(started_at: str | None) -> datetime | None:
    if not started_at:
        return None
    try:
        dt = parse_started_at(started_at)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.astimezone()


def _now_like(dt: datetime, now: datetime | None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.astimezone()
    return now.astimezone(dt.tzinfo)


def day_label(dt: datetime, now: datetime | None = None) -> str:
    today = _now_like(dt, now).date()
    d = dt.date()
    days = (today - d).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return dt.strftime("%A")
    label = f"{dt.strftime('%a %b')} {d.day}"
    return label if d.year == today.year else f"{label}, {d.year}"


def clock(dt: datetime) -> str:
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def minutes(duration: float | None) -> str:
    m = max(1, round((duration or 0) / 60))
    return f"{m} min" if m < 60 else (f"{m // 60} hr {m % 60} min" if m % 60 else f"{m // 60} hr")


def note_title(meta: dict, notes: str | None = None) -> str | None:
    if meta.get("title"):
        return meta["title"]
    for line in (notes or "").splitlines():
        if line.startswith("# "):
            return line[2:].strip() or None
        if line.strip():
            break
    return None


# ----- markdown (the server's own subset) -----

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\*\w])\*(?![\s*])(.+?)(?<![\s*])\*(?![\*\w])")
_BULLET = re.compile(r"^( *)[-*+] +(.*)$")
_TASK = re.compile(r"^\[([ xX])\] +(.*)$")
_HEADING = re.compile(r"^#{2,6} +(.*)$")


def inline(text: str) -> str:
    out = esc(text)
    out = _BOLD.sub(r"<strong>\1</strong>", out)
    return _ITALIC.sub(r"<em>\1</em>", out)


_KEY_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)")


def line_key(line: str) -> str:
    """A line's words without Markdown markers, for telling the person's lines from the model's."""
    return " ".join(_KEY_PREFIX.sub("", line).replace("**", "").split()).casefold()


def authorship(ai_notes: str | None, user_notes: str | None):
    """line -> "u" (the person's: typed during the meeting or edited in) or "ai"; None without ai_notes."""
    if ai_notes is None:
        return None
    ai = {line_key(x) for x in ai_notes.splitlines()} - {""}
    mine = {line_key(x) for x in (user_notes or "").splitlines()} - {""}

    def who(line: str) -> str:
        k = line_key(line)
        return "u" if k in mine or k not in ai else "ai"
    return who


def render_markdown(md: str | None, who=None) -> str:
    """# title (skipped), ### headings, paragraphs, '-' bullets nested by 2 spaces, - [ ] tasks, **b**, *i*.
    who: optional line -> css class ("u" / "ai") marking who wrote each block."""
    out: list[str] = []
    para: list[str] = []
    in_list = False
    first_title = True

    def mark(line: str, cls: str = "") -> str:
        extra = who(line) if who else ""
        both = " ".join(x for x in (cls, extra) if x)
        return f' class="{both}"' if both else ""

    def close_para():
        if para:
            out.append(f"<p{mark(para[0])}>{inline(' '.join(para))}</p>")
            para.clear()

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in (md or "").replace("\r\n", "\n").replace("\t", "  ").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            close_para()
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            close_para()
            continue
        if line.startswith("# "):
            close_para()
            close_list()
            if first_title and not out:
                first_title = False
                continue
            out.append(f"<h3{mark(line)}>{inline(line[2:].strip())}</h3>")
            continue
        m = _HEADING.match(stripped)
        if m and not line.startswith(" "):
            close_para()
            close_list()
            out.append(f"<h3{mark(line)}>{inline(m.group(1))}</h3>")
            continue
        m = _BULLET.match(line)
        if m:
            close_para()
            if not in_list:
                out.append("<ul>")
                in_list = True
            level = min(len(m.group(1)) // 2, 6)
            body = m.group(2)
            t = _TASK.match(body)
            if t:
                done = t.group(1) != " "
                cls = "task done" if done else "task"
                out.append(f'<li{mark(line, cls)} style="--l:{level}"><span class="box"></span>'
                           f"<span>{inline(t.group(2))}</span></li>")
            else:
                cls = "b0" if level == 0 else "b1"
                out.append(f'<li{mark(line, cls)} style="--l:{level}"><span>{inline(body)}</span></li>')
            continue
        close_list()
        para.append(stripped)
    close_para()
    close_list()
    return "\n".join(out)


# ----- transcript -----

_LINE = re.compile(r"^\[(\d+:\d{2}(?::\d{2})?)\]\s*(?:(Me|Them):\s*)?(.*)$")


def parse_transcript(text: str | None) -> list[dict]:
    """[{ts, speaker ('Me'|'Them'|None), text}] with consecutive same-speaker lines merged."""
    turns: list[dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _LINE.match(line)
        if not m:
            if turns:
                turns[-1]["text"] += " " + line
            else:
                turns.append({"ts": "", "speaker": None, "text": line})
            continue
        ts, speaker, body = m.groups()
        if turns and speaker and turns[-1]["speaker"] == speaker:
            turns[-1]["text"] += " " + body.strip()
        else:
            turns.append({"ts": ts, "speaker": speaker, "text": body.strip()})
    return turns


def render_transcript(text: str | None) -> str:
    rows = []
    for t in parse_transcript(text):
        who = t["speaker"]
        cls = {"Me": "me", "Them": "them"}.get(who, "solo")
        label = f'<div class="who">{esc(who.upper())}</div>' if who else ""
        rows.append(f'<div class="turn {cls}"><div class="ts">{esc(t["ts"])}</div>'
                    f'<div class="col">{label}<div class="bubble">{esc(t["text"])}</div></div></div>')
    return '<div class="transcript">' + "\n".join(rows) + "</div>"


# ----- pages -----

CSS = """
:root{--surface:#F7F7F2;--raised:#FFFFFF;--soft:#EFEFE8;--hair:rgba(71,67,42,.2);--ink:#292929;--ink2:#4E4D4B;
--ink3:#72726E;--ink4:#818179;--accent:rgba(163,207,250,.45);--accent-ink:#0F1F3D;--orange:#FF5A36;
--serif:ui-serif,"New York","IBM Plex Serif",Georgia,serif;
--sans:-apple-system,BlinkMacSystemFont,system-ui,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
--mono:ui-monospace,"SF Mono",Menlo,Consolas,"Liberation Mono",monospace;--inset:20px}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--surface);color:var(--ink);font:15px/1.4 var(--sans);-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
.page{max-width:calc(680px + 2*var(--inset));margin:0 auto;
padding:calc(env(safe-area-inset-top) + 20px) var(--inset) calc(env(safe-area-inset-bottom) + 48px)}
h1{font:400 34px/40px var(--serif);margin:24px 0 8px;letter-spacing:-.01em}
.day{font-size:13px;font-weight:500;color:var(--ink3);margin:24px 0 8px}
.rows{display:flex;flex-direction:column;gap:8px}
.row{display:flex;align-items:center;gap:12px;padding:12px;background:var(--raised);border-radius:14px;
box-shadow:0 0 0 .5px var(--hair)}
.av{flex:none;width:32px;height:32px;border-radius:8px;display:grid;place-items:center;
font:400 17px/1 var(--serif);color:var(--ink)}
.mid{flex:1;min-width:0}
.t{font-size:15px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.t.none{color:var(--ink3)}
.sub,.time{font-size:13px;color:var(--ink3);margin-top:2px}
.time{flex:none;margin:0;align-self:flex-start;padding-top:1px}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--orange);margin-right:6px;
vertical-align:1px}
.dot.live{animation:pulse 1.4s ease-in-out infinite}
@keyframes pulse{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.35;transform:scale(.8)}}
@media (min-width:721px){
 .page{padding-top:56px}
 .rows{gap:2px}
 .row{background:none;box-shadow:none;border-radius:10px;padding:10px 12px;margin:0 -12px}
 .row:hover{background:var(--soft)}
}
.bar{display:flex;justify-content:space-between;align-items:center;height:32px}
.circ{width:32px;height:32px;border-radius:50%;background:var(--soft);display:grid;place-items:center;
border:0;padding:0;color:var(--ink);cursor:pointer}
.circ svg{width:16px;height:16px}
.circ:hover{background:#E6E6DE}
.note h1{font:400 30px/36px var(--serif);margin:24px 0 0}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.chip{background:var(--soft);color:var(--ink2);font-size:13px;line-height:18px;padding:6px 10px;border-radius:999px}
.seg{display:inline-flex;background:var(--soft);border-radius:999px;padding:3px;margin-top:16px}
.seg a{font-size:13px;font-weight:500;color:var(--ink3);padding:6px 14px;border-radius:999px;line-height:18px}
.seg a[aria-selected=true]{background:var(--raised);color:var(--ink);box-shadow:0 1px 2px rgba(41,41,41,.12),
0 0 0 .5px var(--hair)}
.panel{margin-top:24px}
.panel[hidden]{display:none}
.md{font-size:16px;line-height:24px;-webkit-user-select:text;user-select:text}
.md p{color:var(--ink2);margin:0 0 12px}
.md h3{font:600 17px/24px var(--sans);color:var(--ink);margin:28px 0 8px}
.md>h3:first-child{margin-top:4px}
.md ul{list-style:none;margin:0 0 12px;padding:0;display:flex;flex-direction:column;gap:6px}
.md li{display:flex;gap:10px;padding-left:calc(var(--l) * 20px)}
.md li::before{content:"";flex:none;width:5px;height:5px;border-radius:50%;margin-top:10px}
.md li.b0::before{background:var(--ink)}
.md li.b1{color:var(--ink2)}
.md li.b1::before{box-shadow:inset 0 0 0 1px var(--ink2)}
.md li.task::before{display:none}
.md .box{flex:none;width:16px;height:16px;border-radius:4px;box-shadow:inset 0 0 0 1.5px var(--ink3);margin-top:4px}
.md li.done .box{background:var(--ink2);box-shadow:none;position:relative}
.md li.done .box::after{content:"";position:absolute;left:5px;top:2px;width:4px;height:8px;border:solid #fff;
border-width:0 1.75px 1.75px 0;transform:rotate(45deg)}
.md li.done>span:last-child{color:var(--ink3)}
.md strong{font-weight:600}
.transcript{display:flex;flex-direction:column;gap:8px}
.turn{display:flex}
.turn.me,.turn.them{margin-top:4px}
.turn:first-child{margin-top:0}
.ts{flex:none;width:48px;font:12px/22px var(--mono);color:var(--ink4);padding-top:9px}
.turn.me .ts,.turn.them .ts{padding-top:28px}
.col{flex:1;min-width:0}
.who{font-size:11px;line-height:14px;font-weight:600;letter-spacing:.06em;margin:0 0 5px 2px;color:var(--ink3)}
.me .who{color:var(--accent-ink)}
.bubble{border-radius:10px;padding:9px 12px;font-size:15px;line-height:22px;background:var(--soft);
-webkit-user-select:text;user-select:text;overflow-wrap:anywhere}
.me .bubble{background:var(--accent)}
.proc{display:flex;flex-direction:column;align-items:flex-start;gap:16px;padding-top:8px}
.field{display:grid;grid-template-columns:repeat(7,6.6px);gap:2.4px}
.field i{width:6.6px;height:6.6px;border-radius:50%;background:var(--ink4);opacity:.25;
animation:ripple 1.8s ease-in-out infinite;animation-delay:calc(var(--d) * 120ms)}
.field.still i{animation:none}
@keyframes ripple{0%,100%{opacity:.22;transform:scale(.8)}30%{opacity:1;transform:scale(1.12)}60%{opacity:.4;transform:scale(.9)}}
.word{font-size:13px;font-weight:500;color:var(--ink3)}
.src{position:absolute;left:-9999px;width:1px;height:1px;opacity:0}
.acts{display:flex;gap:8px}
.md li.n::before{display:none}
.note h1[contenteditable]{outline:none;border-radius:8px;margin-left:-6px;margin-right:-6px;padding:0 6px;cursor:text}
.note h1[contenteditable]:hover{background:var(--soft)}
.note h1[contenteditable]:focus{background:var(--raised);box-shadow:0 0 0 .5px var(--hair)}
.ask{margin-top:40px}
.page:not(.note) .ask{margin-top:32px}
.thread{display:flex;flex-direction:column;gap:14px;margin-bottom:16px}
.thread:empty{display:none}
.q{align-self:flex-end;max-width:85%;background:var(--accent);border-radius:14px 14px 4px 14px;padding:8px 12px;
font-size:15px;line-height:22px;-webkit-user-select:text;user-select:text;overflow-wrap:anywhere;white-space:pre-wrap}
.a{background:var(--raised);border-radius:14px;padding:14px 16px 4px;box-shadow:0 0 0 .5px var(--hair)}
.a .md p:last-child,.a .md ul:last-child{margin-bottom:8px}
.a .foot{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:4px 0 10px}
.a .foot a{background:var(--soft);color:var(--ink2);font-size:12px;line-height:16px;padding:4px 9px;border-radius:999px}
.a .foot a:hover{background:#E6E6DE}
.mini{border:0;background:none;color:var(--ink3);font:500 12px/16px var(--sans);padding:4px 0;cursor:pointer;margin-left:auto}
.mini:hover{color:var(--ink)}
.a.err{color:var(--ink3);font-size:14px;padding:12px 16px}
.wait{display:inline-flex;gap:4px;padding:6px 0 14px}
.wait i{width:6px;height:6px;border-radius:50%;background:var(--ink4);animation:pulse 1.2s ease-in-out infinite}
.wait i:nth-child(2){animation-delay:.15s}.wait i:nth-child(3){animation-delay:.3s}
.recipes{display:flex;gap:6px;overflow-x:auto;padding:2px 0 10px;scrollbar-width:none;margin:0 calc(-1*var(--inset));
padding-left:var(--inset);padding-right:var(--inset)}
.recipes::-webkit-scrollbar{display:none}
.recipe{flex:none;border:0;background:var(--soft);color:var(--ink2);font:500 13px/18px var(--sans);padding:6px 11px;
border-radius:999px;cursor:pointer}
.recipe:hover{background:#E6E6DE;color:var(--ink)}
.askbar{position:sticky;bottom:calc(env(safe-area-inset-bottom) + 12px);display:flex;gap:8px;align-items:center;
background:var(--raised);border-radius:999px;padding:5px 5px 5px 16px;
box-shadow:0 0 0 .5px var(--hair),0 6px 24px rgba(41,41,41,.08)}
.askbar input{flex:1;min-width:0;border:0;outline:0;background:none;font:16px/22px var(--sans);color:var(--ink);padding:5px 0}
.askbar input::placeholder{color:var(--ink4)}
.askbar button{flex:none;width:32px;height:32px;border-radius:50%;border:0;background:var(--ink);color:#fff;
display:grid;place-items:center;cursor:pointer;padding:0}
.askbar button svg{width:16px;height:16px}
.askbar button:disabled{opacity:.25;cursor:default}
.md .ai,.md li.ai,.md p.ai,.md li.b1.ai,.md h3.ai{color:var(--ink3)}
.md li.u,.md p.u,.md h3.u,.md li.b1.u{color:var(--ink)}
.md li.ai::before{opacity:.6}
.search{display:block;width:100%;margin:8px 0 0;border:0;outline:0;background:var(--soft);border-radius:10px;
font:15px/20px var(--sans);color:var(--ink);padding:8px 12px;-webkit-appearance:none;appearance:none}
.search::placeholder{color:var(--ink4)}
.folders{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.folders a,.folders button{background:var(--soft);color:var(--ink2);font:500 13px/18px var(--sans);padding:6px 11px;
border-radius:999px;border:0;cursor:pointer}
.folders a[aria-current=true]{background:var(--ink);color:#fff}
.folders a:hover,.folders button:hover{background:#E6E6DE}
.folders a[aria-current=true]:hover{background:var(--ink)}
.folders .n{color:var(--ink4);margin-left:4px}
.folders a[aria-current=true] .n{color:rgba(255,255,255,.6)}
#results[hidden],#list[hidden]{display:none}
.sub .snip{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block}
select.chip{-webkit-appearance:none;appearance:none;border:0;font:inherit;font-size:13px;cursor:pointer;
padding-right:24px;background:var(--soft) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 6'%3E%3Cpath d='M1 1l4 4 4-4' fill='none' stroke='%234E4D4B' stroke-width='1.4' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E") no-repeat right 10px center/9px 6px}
select.chip:hover{background-color:#E6E6DE}
.editor{display:block;width:100%;min-height:60vh;border:0;outline:0;resize:vertical;background:var(--raised);
border-radius:12px;box-shadow:0 0 0 .5px var(--hair);padding:14px 16px;font:15px/24px var(--mono);color:var(--ink)}
.editor[hidden]{display:none}
#edit .i-ok{display:none}#edit.on .i-ok{display:block}#edit.on .i-pen{display:none}
.newchat{display:block;margin:0 0 10px auto}
.newchat[hidden]{display:none}
"""

JS_POLL = """
(()=>{const b=document.body,w=b.dataset.watch,ids=b.dataset.ids?b.dataset.ids.split(' '):null;
setInterval(async()=>{try{const r=await fetch('/recordings',{cache:'no-store',credentials:'same-origin'});
if(!r.ok)return;const s=(await r.json()).filter(x=>!ids||ids.includes(x.id)).map(x=>x.id+':'+x.status+':'+(x.title||'')).join('|');
const a=document.activeElement,hold=b.dataset.busy||(a&&(a.isContentEditable||a.tagName==='TEXTAREA'||a.tagName==='SELECT'||(a.tagName==='INPUT'&&a.value)));
if(s!==w&&!hold)location.reload()}catch(e){}},+b.dataset.poll)})();
"""

JS_NOTE = """
(()=>{const tabs=document.querySelectorAll('.seg a');tabs.forEach(a=>a.addEventListener('click',e=>{e.preventDefault();
const t=a.dataset.tab;tabs.forEach(x=>x.setAttribute('aria-selected',x===a));
document.querySelectorAll('.panel').forEach(p=>p.hidden=p.id!==t);history.replaceState(null,'',a.href)}));
const c=document.getElementById('copy');if(c)c.addEventListener('click',async()=>{const s=document.getElementById('src');
let ok=false;try{await navigator.clipboard.writeText(s.value);ok=true}catch(e){s.select();ok=document.execCommand('copy');
s.blur()}if(ok){c.classList.add('ok');setTimeout(()=>c.classList.remove('ok'),1200)}})})();
"""

JS_ASK = r"""
(()=>{const E=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const I=s=>E(s).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>')
.replace(/(^|[^*\w])\*(?![\s*])(.+?)(?<![\s*])\*(?![*\w])/g,'$1<em>$2</em>');
const md=src=>{const o=[];let p=[],ul=false;const cp=()=>{if(p.length){o.push('<p>'+p.map(I).join('<br>')+'</p>');p=[]}},
cl=()=>{if(ul){o.push('</ul>');ul=false}};
for(let l of src.replace(/\r\n/g,'\n').replace(/\t/g,'  ').split('\n')){l=l.replace(/\s+$/,'');const t=l.trim();
if(!t||/^(-{3,}|\*{3,}|_{3,})$/.test(t)){cp();continue}
let m=/^#{1,6} +(.*)$/.exec(t);if(m&&!l.startsWith(' ')){cp();cl();o.push('<h3>'+I(m[1])+'</h3>');continue}
m=/^( *)(?:[-*+]|(\d+[.)])) +(.*)$/.exec(l);if(m){cp();if(!ul){o.push('<ul>');ul=true}
const lv=Math.min(m[1].length>>1,6),b=m[3],k=/^\[([ xX])\] +(.*)$/.exec(b);
if(k)o.push('<li class="task'+(k[1]!==' '?' done':'')+'" style="--l:'+lv+'"><span class="box"></span><span>'+I(k[2])+'</span></li>');
else o.push('<li class="'+(lv?'b1':'b0')+(m[2]?' n':'')+'" style="--l:'+lv+'"><span>'+(m[2]?E(m[2])+' ':'')+I(b)+'</span></li>');continue}
cl();p.push(t)}cp();cl();return o.join('')};
const box=document.getElementById('ask');if(!box)return;
const url=box.dataset.url,key='oatmeal-chat:'+url,th=box.querySelector('.thread'),f=box.querySelector('form'),
inp=f.querySelector('input'),go=f.querySelector('button'),b=document.body,nc=box.querySelector('.newchat');
const qs=new URLSearchParams(location.search);let chat=qs.get('chat')||sessionStorage.getItem(key)||null;
const title=id=>{const r=document.querySelector('a.row[href="/n/'+id+'"] .t');return r?r.textContent:'Note'};
const add=(cls,html)=>{const d=document.createElement('div');d.className=cls;d.innerHTML=html;th.appendChild(d);
nc.hidden=false;return d};
const answer=(d,text,src)=>{d.className='a';d.innerHTML='<div class="md">'+md(text)+'</div><div class="foot">'+
(src||[]).map(id=>'<a href="/n/'+encodeURIComponent(id)+'">'+E(title(id))+'</a>').join('')+
'<button class="mini" type="button">Copy</button></div>';
d.querySelector('.mini').onclick=async e=>{try{await navigator.clipboard.writeText(text);e.target.textContent='Copied';
setTimeout(()=>e.target.textContent='Copy',1200)}catch(x){}}};
const keep=id=>{chat=id;try{id?sessionStorage.setItem(key,id):sessionStorage.removeItem(key)}catch(e){}};
if(chat)fetch('/chats/'+encodeURIComponent(chat),{credentials:'same-origin'}).then(r=>r.ok?r.json():null).then(c=>{
if(!c){keep(null);return}keep(c.id);for(const t of c.turns){if(t.role==='user')add('q',E(t.content));else answer(add('a',''),t.content)}
if(qs.get('chat'))box.scrollIntoView({block:'end'})}).catch(()=>{});
nc.onclick=()=>{keep(null);th.innerHTML='';nc.hidden=true;if(qs.get('chat')){qs.delete('chat');
history.replaceState(null,'',location.pathname+(qs.toString()?'?'+qs:''))}inp.focus()};
const sync=()=>{go.disabled=!inp.value.trim()||!!b.dataset.busy};inp.addEventListener('input',sync);sync();
const send=async q=>{q=q.trim();if(!q||b.dataset.busy)return;b.dataset.busy='1';inp.value='';sync();
add('q',E(q));const d=add('a','<div class="wait"><i></i><i></i><i></i></div>');d.scrollIntoView({block:'nearest'});
try{const r=await fetch(url,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},
body:JSON.stringify(chat?{question:q,chat_id:chat}:{question:q})});
const j=await r.json().catch(()=>({}));
if(!r.ok){d.className='a err';d.textContent=typeof j.detail==='string'?j.detail:'Error '+r.status;if(r.status===404&&chat)keep(null)}
else{answer(d,j.answer,j.sources);keep(j.chat_id)}}
catch(e){d.className='a err';d.textContent='Offline'}
delete b.dataset.busy;sync();inp.focus()};
f.addEventListener('submit',e=>{e.preventDefault();send(inp.value)});
box.querySelectorAll('.recipe').forEach(c=>c.addEventListener('click',()=>send(c.dataset.q)))})();
"""

JS_EDIT = r"""
(()=>{const h=document.getElementById('title'),b=document.body;if(!h)return;const id=h.dataset.id;let saved=h.textContent;
h.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();h.blur()}if(e.key==='Escape'){h.textContent=saved;h.blur()}});
h.addEventListener('paste',e=>{e.preventDefault();document.execCommand('insertText',false,
(e.clipboardData.getData('text/plain')||'').replace(/\s+/g,' '))});
h.addEventListener('blur',async()=>{const t=h.textContent.replace(/\s+/g,' ').trim();if(!t||t===saved){h.textContent=saved;return}
try{const r=await fetch('/recordings/'+encodeURIComponent(id),{method:'PATCH',credentials:'same-origin',
headers:{'Content-Type':'application/json'},body:JSON.stringify({title:t})});if(!r.ok)throw 0;const j=await r.json();
saved=h.textContent=j.title;document.title=j.title;b.dataset.watch=j.id+':'+j.status+':'+(j.title||'');
const s=document.getElementById('src');if(s&&j.notes)s.value=j.notes}catch(e){h.textContent=saved}});
const del=document.getElementById('del');if(del)del.addEventListener('click',async()=>{
if(!confirm('Delete this note?'))return;try{const r=await fetch('/recordings/'+encodeURIComponent(id),
{method:'DELETE',credentials:'same-origin'});if(r.ok||r.status===404)location.href='/'}catch(e){}});
const patch=body=>fetch('/recordings/'+encodeURIComponent(id),{method:'PATCH',credentials:'same-origin',
headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const tp=document.getElementById('tpl');if(tp)tp.addEventListener('change',async()=>{b.dataset.busy='1';
try{const r=await patch({template:tp.value});if(r.ok)await fetch('/recordings/'+encodeURIComponent(id)+'/regenerate',
{method:'POST',credentials:'same-origin'})}catch(e){}location.reload()});
const fl=document.getElementById('fld');if(fl)fl.addEventListener('change',async()=>{try{await patch({folder:fl.value||null})}
catch(e){}});
const ed=document.getElementById('edit'),ta=document.getElementById('editor'),view=document.querySelector('#notes .md');
if(ed&&ta&&view){const stop=()=>{ed.classList.remove('on');ta.hidden=true;view.hidden=false;delete b.dataset.busy};
ed.addEventListener('click',async()=>{if(!ed.classList.contains('on')){b.dataset.busy='1';ed.classList.add('on');
ta.hidden=false;view.hidden=true;ta.focus();return}
if(ta.value===ta.defaultValue){stop();return}
try{const r=await patch({notes:ta.value});if(r.ok){location.reload();return}}catch(e){}stop()});
ta.addEventListener('keydown',e=>{if(e.key==='Escape'){ta.value=ta.defaultValue;stop()}
if(e.key==='s'&&(e.metaKey||e.ctrlKey)){e.preventDefault();ed.click()}})}})();
"""

ICON_BACK = ('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
             'stroke-linejoin="round"><path d="M10 3 5 8l5 5"/></svg>')
ICON_COPY = ('<svg class="i-copy" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
             'stroke-linejoin="round"><rect x="5.5" y="5.5" width="8" height="8" rx="2"/>'
             '<path d="M10.5 3.5v-.5a1.5 1.5 0 0 0-1.5-1.5H4A1.5 1.5 0 0 0 2.5 3v5A1.5 1.5 0 0 0 4 9.5h.5"/></svg>'
             '<svg class="i-ok" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="m3.5 8.5 3 3 6-7"/></svg>')
ICON_TRASH = ('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
              'stroke-linejoin="round"><path d="M2.5 4h11M6.5 4V2.5h3V4M4 4l.7 9a1.5 1.5 0 0 0 1.5 1.4h3.6a1.5 1.5 0 0 0 '
              '1.5-1.4L12 4M6.75 7v4.5M9.25 7v4.5"/></svg>')
ICON_SEND = ('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
             'stroke-linejoin="round"><path d="M8 13V3M3.5 7.5 8 3l4.5 4.5"/></svg>')
ICON_EDIT = ('<svg class="i-pen" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="M10.5 2.5l3 3L6 13H3v-3z"/></svg>'
             '<svg class="i-ok" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="m3.5 8.5 3 3 6-7"/></svg>')
ICON_CSS = "#copy .i-ok{display:none}#copy.ok .i-ok{display:block}#copy.ok .i-copy{display:none}"


def signature(items: list[dict]) -> str:
    return "|".join(f"{m.get('id')}:{m.get('status')}:{m.get('title') or ''}" for m in items)


def _doc(title: str, body: str, watch: list[dict], ids: list[str] | None = None, script: str = "") -> str:
    poll = POLL_ACTIVE_MS if any(m.get("status") in ACTIVE for m in watch) else POLL_IDLE_MS
    ids_attr = f' data-ids="{esc(" ".join(ids))}"' if ids else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="theme-color" content="#F7F7F2">'
        f"<title>{esc(title)}</title><style>{CSS}{ICON_CSS}</style></head>"
        f'<body data-watch="{esc(signature(watch))}" data-poll="{poll}"{ids_attr}>'
        f"{body}<script>{JS_POLL}{script}</script></body></html>"
    )


def _status_sub(status: str | None) -> str | None:
    if status in ACTIVE:
        return f'<span class="dot live"></span>{STATUS_LABEL[status]}'
    if status == "error":
        return f'<span class="dot"></span>{STATUS_LABEL["error"]}'
    return None


def _row(m: dict, dt: datetime | None) -> str:
    rid = str(m.get("id"))
    title = m.get("title")
    letter = (title or "U").strip()[:1].upper() or "U"
    sub = _status_sub(m.get("status")) or esc(" · ".join(x for x in (minutes(m.get("duration")), m.get("device")) if x))
    t = f'<div class="t">{esc(title)}</div>' if title else '<div class="t none">Untitled</div>'
    when = f'<div class="time">{clock(dt)}</div>' if dt else ""
    return (f'<a class="row" href="/n/{esc(rid)}"><div class="av" style="background:{tint(rid)}">{esc(letter)}</div>'
            f'<div class="mid">{t}<div class="sub">{sub}</div></div>{when}</a>')


def _rows(items: list[dict], now: datetime | None) -> str:
    groups: list[tuple[str, list[str]]] = []
    for m in items:
        dt = _local(m.get("started_at"))
        label = day_label(dt, now) if dt else ""
        if not groups or groups[-1][0] != label:
            groups.append((label, []))
        groups[-1][1].append(_row(m, dt))
    return "".join(
        (f'<div class="day">{esc(label)}</div>' if label else "") + f'<div class="rows">{"".join(rows)}</div>'
        for label, rows in groups)


def _folder_chips(folders: list[dict], current: str | None) -> str:
    chips = [f'<a href="/" aria-current="{"true" if current is None else "false"}">All</a>']
    for f in folders:
        chips.append(f'<a href="/?folder={esc(f["id"])}" aria-current="{"true" if f["id"] == current else "false"}">'
                     f'{esc(f["name"])}<span class="n">{int(f.get("count") or 0)}</span></a>')
    chips.append('<button type="button" id="newfolder">New folder</button>')
    return f'<nav class="folders">{"".join(chips)}</nav>'


def _chat_rows(chats: list[dict]) -> str:
    if not chats:
        return ""
    rows = []
    for c in chats:
        href = f'/n/{esc(c["note_id"])}?chat={esc(c["id"])}' if c.get("note_id") else f'/?chat={esc(c["id"])}'
        sub = c.get("note_title") or c.get("preview") or ""
        letter = (c.get("title") or "C").strip()[:1].upper() or "C"
        rows.append(f'<a class="row" href="{href}"><div class="av" style="background:{tint(c["id"])}">'
                    f'{esc(letter)}</div><div class="mid">'
                    f'<div class="t">{esc(c.get("title") or "Chat")}</div><div class="sub"><span class="snip">'
                    f'{esc(sub)}</span></div></div></a>')
    return f'<section class="chats"><div class="day">Chats</div><div class="rows">{"".join(rows)}</div></section>'


JS_LIST = r"""
(()=>{const E=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const T=['#DCEBFA','#FFE0D6','#E6EAD0','#EFE3F7','#F8EDC9'],tint=id=>{let h=0x811c9dc5;
for(const c of new TextEncoder().encode(id)){h=Math.imul(h^c,0x01000193)>>>0}return T[h%5]};
const q=document.getElementById('search'),list=document.getElementById('list'),res=document.getElementById('results');
let timer=null,seq=0;
const day=s=>{const d=new Date(s);return isNaN(d)?'':d.toLocaleDateString(undefined,{month:'short',day:'numeric'})};
const run=async()=>{const v=q.value.trim(),n=++seq;if(!v){res.hidden=true;list.hidden=false;return}
try{const r=await fetch('/search?q='+encodeURIComponent(v),{credentials:'same-origin'});if(!r.ok||n!==seq)return;
const items=await r.json();if(n!==seq)return;
res.innerHTML='<div class="rows">'+items.map(m=>{const t=m.title||'';return '<a class="row" href="/n/'+
encodeURIComponent(m.id)+'"><div class="av" style="background:'+tint(m.id)+'">'+E((t||'U').trim()[0].toUpperCase())+
'</div><div class="mid">'+(t?'<div class="t">'+E(t)+'</div>':'<div class="t none">Untitled</div>')+
'<div class="sub"><span class="snip">'+E(m.snippet)+'</span></div></div><div class="time">'+E(day(m.started_at))+
'</div></a>'}).join('')+'</div>';res.hidden=false;list.hidden=true}catch(e){}};
q.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(run,180)});
q.addEventListener('keydown',e=>{if(e.key==='Escape'){q.value='';run()}});
const nf=document.getElementById('newfolder');if(nf)nf.addEventListener('click',async()=>{const name=(prompt('Folder name')||'').trim();
if(!name)return;try{const r=await fetch('/folders',{method:'POST',credentials:'same-origin',
headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});if(r.ok){const f=await r.json();
location.href='/?folder='+encodeURIComponent(f.id)}}catch(e){}})})();
"""


def list_page(items: list[dict], now: datetime | None = None, folders: list[dict] | None = None,
              folder: str | None = None, chats: list[dict] | None = None) -> str:
    body = (
        '<main class="page"><h1>Notes</h1>'
        '<input class="search" id="search" type="search" placeholder="Search" aria-label="Search" autocomplete="off">'
        f"{_folder_chips(folders or [], folder)}"
        f'<div id="results" hidden></div><div id="list">{_rows(items, now)}{_chat_rows(chats or [])}</div>'
        f'{ask_box("/ask")}</main>')
    return _doc("Notes", body, items, script=JS_LIST + JS_ASK)


def ask_box(url: str, recipes: bool | list[dict] = False) -> str:
    chips = ""
    if recipes:
        pairs = RECIPES if recipes is True else [(r["label"], r["prompt"]) for r in recipes]
        chips = '<div class="recipes">' + "".join(
            f'<button class="recipe" type="button" data-q="{esc(q)}">{esc(label)}</button>'
            for label, q in pairs) + "</div>"
    return (f'<section class="ask" id="ask" data-url="{esc(url)}"><div class="thread"></div>'
            '<button class="mini newchat" type="button" hidden>New chat</button>'
            f'{chips}<form class="askbar" autocomplete="off"><input type="text" name="q" placeholder="Ask anything" '
            'aria-label="Ask anything" enterkeyhint="send">'
            f'<button type="submit" aria-label="Send">{ICON_SEND}</button></form></section>')


def attendee_chip(names: list[str]) -> str:
    return ", ".join(names) if len(names) <= 3 else f"{', '.join(names[:2])} +{len(names) - 2}"


def _field(still: bool = False) -> str:
    dots = []
    for r in range(5):
        for c in range(7):
            d = round(((c - 3) ** 2 + (r - 2) ** 2) ** 0.5 * 2) / 2
            dots.append(f'<i style="--d:{d}"></i>')
    return f'<div class="field{" still" if still else ""}">{"".join(dots)}</div>'


def _select(sid: str, label: str, options: list[tuple[str, str]], current: str) -> str:
    opts = "".join(f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(t)}</option>'
                   for v, t in options)
    return f'<select class="chip" id="{sid}" aria-label="{esc(label)}">{opts}</select>'


def note_page(meta: dict, notes: str | None, transcript: str | None, tab: str = "notes",
              now: datetime | None = None, ai_notes: str | None = None, user_notes: str | None = None,
              templates: list[dict] | None = None, folders: list[dict] | None = None,
              recipes: list[dict] | None = None) -> str:
    rid = str(meta.get("id"))
    status = meta.get("status")
    title = note_title(meta, notes)
    dt = _local(meta.get("started_at"))
    chips = []
    if dt:
        chips.append(f"{day_label(dt, now)}, {clock(dt)}")
    if meta.get("attendees"):
        chips.append(attendee_chip(meta["attendees"]))
    if meta.get("duration"):
        chips.append(minutes(meta.get("duration")))
    if meta.get("device"):
        chips.append(meta["device"])
    tab = "transcript" if tab == "transcript" else "notes"
    selects = ""
    if templates is not None:
        used = next((t["name"] for t in templates if t["id"] == meta.get("template_used")), None)
        options = [("auto", f"Auto · {used}" if used and (meta.get("template") or "auto") == "auto" else "Auto")]
        selects += _select("tpl", "Template", options + [(t["id"], t["name"]) for t in templates],
                           meta.get("template") or "auto")
    if folders is not None:
        selects += _select("fld", "Folder", [("", "No folder")] + [(f["id"], f["name"]) for f in folders],
                           meta.get("folder") or "")

    if status in ACTIVE or status == "error":
        word = STATUS_LABEL.get(status, "")
        err = f' title="{esc(meta.get("error"))}"' if status == "error" and meta.get("error") else ""
        notes_html = f'<div class="proc"{err}>{_field(still=status == "error")}<div class="word">{word}</div></div>'
    else:
        notes_html = f'<div class="md">{render_markdown(notes, authorship(ai_notes, user_notes))}</div>'
        if notes is not None:
            notes_html += f'<textarea class="editor" id="editor" hidden spellcheck="true">{esc(notes)}</textarea>'
    transcript_html = render_transcript(transcript) if transcript else ""

    copy = ""
    if notes is not None and status == "done":
        copy += f'<button class="circ" id="edit" aria-label="Edit">{ICON_EDIT}</button>'
    if notes and status == "done":
        copy += (f'<button class="circ" id="copy" aria-label="Copy">{ICON_COPY}</button>'
                f'<textarea class="src" id="src" readonly tabindex="-1" aria-hidden="true">{esc(notes)}</textarea>')
    seg = "".join(
        f'<a href="?tab={k}" data-tab="{k}" role="tab" aria-selected="{"true" if tab == k else "false"}">{v}</a>'
        for k, v in (("notes", "Notes"), ("transcript", "Transcript")))
    body = (
        '<main class="page note">'
        f'<div class="bar"><a class="circ" href="/" aria-label="Back">{ICON_BACK}</a><div class="acts">{copy}'
        f'<button class="circ" id="del" aria-label="Delete">{ICON_TRASH}</button></div></div>'
        f'<h1 id="title" contenteditable="plaintext-only" spellcheck="false" data-id="{esc(rid)}">'
        f'{esc(title or "Untitled")}</h1>'
        f'<div class="chips">{"".join(f"<span class=chip>{esc(c)}</span>" for c in chips)}{selects}</div>'
        f'<nav class="seg" role="tablist">{seg}</nav>'
        f'<section class="panel" id="notes"{" hidden" if tab != "notes" else ""}>{notes_html}</section>'
        f'<section class="panel" id="transcript"{" hidden" if tab != "transcript" else ""}>{transcript_html}</section>'
        f'{ask_box(f"/recordings/{rid}/ask", recipes=recipes or True) if transcript is not None else ""}'
        "</main>")
    summary = {k: meta.get(k) for k in ("id", "status", "title")}
    return _doc(title or "Untitled", body, [summary], ids=[rid], script=JS_NOTE + JS_EDIT + JS_ASK)
