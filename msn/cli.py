#!/usr/bin/env python3
"""
Market Structure Notes (MSN) - CLI + optional web viewer.
"""

import argparse
import json
import math
import re
from html import escape as _esc
from urllib.parse import quote as _q
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
TEMPLATES_DIR = Path(__file__).parent / "templates"
if not TEMPLATES_DIR.is_dir():
    TEMPLATES_DIR = ROOT / "templates"
NOTES_DIR = ROOT / "notes"

# Import the new metadata store (v0.1)
from msn.store import (
    get_stats,
    list_notes_meta,
    set_status,
    update_pnl,
    add_tag,
    set_note_meta,
    start_note_meta,
    delete_note_meta,
    get_note_meta,
    peek_note_meta,
    load_store,
    save_store,
    _migrate_existing_notes,
    _ensure_schema,
    _derive_r,
)
from msn.share import SHARE_FILENAME, build_share_copy, lines_to_check


def ensure_notes_dir():
    NOTES_DIR.mkdir(exist_ok=True)


def _safe_note_path(filename: str):
    """Resolve a notes/ filename safely, or return None if it escapes notes/.

    The web routes take ``filename`` straight from the URL path, so guard
    against path traversal: only accept a plain ``*.md`` file living directly
    inside ``notes/`` (no directory parts, no dotfiles, no ``..``).
    Symlinks are followed, and a target that leaves ``notes/`` is rejected.
    """
    name = Path(filename).name  # drop any directory components
    if not name or name != filename or name.startswith(".") or Path(name).suffix != ".md":
        return None
    path = (NOTES_DIR / name).resolve()
    if path.parent != NOTES_DIR.resolve():
        return None
    return path


# Symbols/timeframes become part of the note filename, so keep them to a
# filename-safe charset (no path separators, no "..", no HTML metacharacters).
_NOTE_PART_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.]{0,31}$")
# Full note IDs (filename stems) accepted from untrusted input (web, import).
_NOTE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def _valid_note_part(value: str) -> bool:
    return bool(_NOTE_PART_RE.match(value or "")) and ".." not in value


def _valid_note_id(note_id: str) -> bool:
    return bool(_NOTE_ID_RE.match(note_id or "")) and ".." not in note_id


def _note_file_exact(note_id: str):
    """Return ``notes/<id>.md`` when the id is safe and the file stays inside notes/."""
    if not _valid_note_id(note_id):
        return None
    path = _safe_note_path(f"{note_id}.md")
    if path is not None and path.is_file():
        return path
    return None


def _find_note_file(note_id: str):
    """Resolve a CLI note id to one file inside notes/.

    Accepts an exact id or a filename prefix. The id is not joined as a path
    and is not interpolated into a glob, so ``../`` and ``*`` cannot escape notes/.
    """
    raw = note_id[:-3] if (note_id or "").endswith(".md") else (note_id or "")
    exact = _note_file_exact(raw)
    if exact is not None:
        return exact
    if not _valid_note_id(raw):
        return None
    matches = []
    for candidate in sorted(NOTES_DIR.glob("*.md")):
        if not candidate.stem.startswith(raw):
            continue
        safe = _safe_note_path(candidate.name)
        if safe is not None and safe.is_file():
            matches.append(safe)
    return matches[0] if matches else None


def _list_note_files():
    """Markdown files that resolve inside notes/. Symlinks out of the directory are omitted."""
    ensure_notes_dir()
    files = {}
    for candidate in NOTES_DIR.glob("*.md"):
        safe = _safe_note_path(candidate.name)
        if safe is not None and safe.is_file():
            files[safe] = safe
    return sorted(files.values(), key=lambda path: path.name, reverse=True)


def list_templates():
    return sorted([p.stem for p in TEMPLATES_DIR.glob("*.md")])


def load_template(name: str) -> str:
    # Only allow discovered template names — `name` can come from a web form, and
    # a raw path join would let "../x" read arbitrary .md files.
    if name not in list_templates():
        raise FileNotFoundError(f"Template '{name}' not found")
    return (TEMPLATES_DIR / f"{name}.md").read_text()


def get_template_hash(name: str) -> str:
    """Short hash of the template content at the moment the note was created.
    Used for simple template versioning / drift detection in v0.2."""
    import hashlib
    content = load_template(name)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]


def substitute(template: str, values: dict) -> str:
    def replacer(match):
        key = match.group(1)
        return str(values.get(key, f"{{{{{key}}}}}"))
    return re.sub(r"\{\{(\w+)\}\}", replacer, template)


class DuplicateNoteError(ValueError):
    """A note with this date/symbol/timeframe (the note ID) already exists."""

    def __init__(self, note_id: str):
        self.note_id = note_id
        super().__init__(
            f"Note {note_id} already exists (notes/{note_id}.md). Nothing was changed. "
            f"Keep working on it with `msn edit {note_id}` (or open it in the web viewer), "
            "or use a different --symbol, --timeframe or --date for a new note."
        )


def create_note(template_name: str, symbol: str, timeframe: str, date_str: str = None):
    ensure_notes_dir()
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    else:
        datetime.strptime(date_str, "%Y-%m-%d")  # raises ValueError on bad input
    for label, value in (("symbol", symbol), ("timeframe", timeframe)):
        if not _valid_note_part(value):
            raise ValueError(
                f"Invalid {label} {value!r}: use letters, digits, '_' or '.' (max 32 chars)."
            )

    template = load_template(template_name)
    values = {
        "date": date_str,
        "symbol": symbol.upper(),
        "timeframe": timeframe.upper()
    }
    content = substitute(template, values)

    filename = f"{date_str}-{symbol.upper()}-{timeframe.upper()}.md"
    filepath = NOTES_DIR / filename
    note_id = filename.replace(".md", "")
    # Exclusive create: an existing note (or dangling link) with this ID is never
    # overwritten, and its metadata is not touched either. Shared by the CLI and web.
    try:
        with filepath.open("x") as fh:
            fh.write(content)
    except FileExistsError:
        raise DuplicateNoteError(note_id) from None

    # Register in the metadata store (v0.1 + v0.2 template versioning). A record
    # left behind by a deleted note with this ID is replaced, not inherited.
    start_note_meta(
        note_id,
        status="idea",
        symbol=symbol.upper(),
        timeframe=timeframe.upper(),
        template=template_name,
        template_hash=get_template_hash(template_name),
    )

    print(f"Created: {filepath.relative_to(ROOT)}  (status=idea)")
    return filepath


def list_notes(filter_str: str = None, status: str = None, symbol: str = None, verbose: bool = False):
    ensure_notes_dir()

    # Use the new metadata store for rich listing (v0.1)
    notes = list_notes_meta(status=status, symbol=symbol)

    # Optional simple text filter on filename
    if filter_str:
        notes = [n for n in notes if filter_str.lower() in n.get("id", "").lower()]

    if not notes:
        print("No notes found.")
        return

    print(f"Found {len(notes)} notes:\n")
    for n in notes:
        status_icon = {
            "idea": "💡",
            "paper": "📝",
            "closed": "✅",
        }.get(n.get("status"), "•")

        pnl = n.get("pnl", {})
        pnl_str = ""
        if pnl.get("result"):
            pnl_str = f" | {pnl['result'].upper()}"
        elif pnl.get("entry"):
            pnl_str = f" | entry:{pnl.get('entry')}"

        tags = n.get("tags", [])
        tags_str = f"  [{', '.join(tags)}]" if tags else ""

        hash_str = ""
        if verbose and n.get("template_hash"):
            hash_str = f"  h:{n['template_hash']}"

        print(f"  {status_icon} {n['id']:<30}  {n.get('status','idea'):<7}  {n.get('symbol',''):<6} {n.get('timeframe',''):<4}{pnl_str}{tags_str}{hash_str}")


def search_notes(query: str):
    """Search across both metadata (status, tags, P&L, symbol, template) and note content. v0.2 upgrade."""
    ensure_notes_dir()
    q = query.lower()

    # Get all notes with metadata
    meta_results = list_notes_meta()

    matches = []
    for m in meta_results:
        nid = m["id"]
        content = ""
        md_path = _note_file_exact(nid)
        if md_path is not None:
            content = md_path.read_text().lower()

        # Search in metadata fields + content
        haystack = " ".join([
            nid.lower(),
            m.get("symbol", "").lower(),
            m.get("template", "").lower(),
            m.get("status", ""),
            " ".join(m.get("tags", [])),
            str(m.get("pnl", {}).get("result", "")),
            content
        ])

        if q in haystack:
            matches.append(m)

    if not matches:
        print(f"No matches for '{query}'")
        return

    print(f"Found {len(matches)} match(es) for '{query}':\n")
    for m in matches:
        status_icon = {"idea": "💡", "paper": "📝", "closed": "✅"}.get(m.get("status"), "•")
        pnl = m.get("pnl", {})
        extra = ""
        if pnl.get("result"):
            extra = f" | {pnl['result'].upper()}"
        tags = f" [{', '.join(m.get('tags', []))}]" if m.get("tags") else ""
        print(f"  {status_icon} {m['id']}  {m.get('status')}{extra}{tags}")


def edit_note_cli(note_id: str):
    """Open a note in $EDITOR (or fallback to simple input)."""
    ensure_notes_dir()
    path = _find_note_file(note_id)
    if path is None:
        print(f"Note not found: {note_id}")
        return

    import os
    import subprocess

    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")

    if editor:
        try:
            subprocess.call([editor, str(path)])
            print(f"Opened in {editor}")
            return
        except FileNotFoundError:
            pass

    # Improved fallback for v0.2
    print(f"\nNote file location:\n  {path}\n")
    print("No $EDITOR set, or editor not found in PATH.")
    print("Edit the file directly in your editor of choice, then come back.")
    print("\nTip: You can also use:")
    print(f"  code {path}        # VS Code")
    print(f"  vim {path}")
    print(f"  nano {path}")
    print("\n(Or set EDITOR=code / vim / nano in your shell to make 'msn edit' use it automatically.)")

    # Touch the metadata updated_at
    set_note_meta(path.stem, updated_at=None)  # will set current time inside set_note_meta
    print(f"Opened/edited: {path.name}")


def export_notes(fmt: str = "json"):
    md_files = _list_note_files()
    if not md_files:
        print("No notes to export.")
        return

    if fmt == "json":
        # Legacy simple export (raw content only)
        data = [{"filename": n.name, "content": n.read_text()} for n in md_files]
        out = ROOT / "export.json"
        out.write_text(json.dumps(data, indent=2))
        print(f"Exported {len(md_files)} notes to export.json (legacy format)")

    elif fmt == "structured":
        # v0.2 structured export: full metadata + markdown (ideal for Obsidian, Notion, analysis)
        store = load_store()
        _migrate_existing_notes(store)

        export_data = []
        for md_file in md_files:
            note_id = md_file.stem
            meta = store["notes"].get(note_id, {})
            export_data.append({
                "id": note_id,
                "meta": meta,
                "markdown": md_file.read_text(),
            })

        out_path = ROOT / "export-structured.json"
        from datetime import datetime
        out_path.write_text(json.dumps({
            "exported_at": datetime.utcnow().isoformat() + "Z",
            "version": "0.2",
            "count": len(export_data),
            "notes": export_data
        }, indent=2))

        print(f"Exported {len(export_data)} notes with full metadata to export-structured.json")
        print("This file contains status, P&L, tags + full markdown — perfect for Obsidian/Notion import or custom analysis.")

    elif fmt == "markdown":
        # v0.2: Obsidian / Notion / Logseq friendly export with real YAML frontmatter
        store = load_store()
        _migrate_existing_notes(store)

        export_dir = ROOT / "export" / "markdown"
        export_dir.mkdir(parents=True, exist_ok=True)

        count = 0
        for md_file in md_files:
            note_id = md_file.stem
            meta = store["notes"].get(note_id, {})
            original_content = md_file.read_text()

            frontmatter = _build_yaml_frontmatter(meta)
            full_file = frontmatter + "\n" + original_content

            out_file = export_dir / f"{note_id}.md"
            out_file.write_text(full_file)
            count += 1

        print(f"Exported {count} notes as Markdown + YAML frontmatter → export/markdown/")
        print("Drop the whole folder straight into Obsidian, Logseq, or Notion. Frontmatter is real YAML.")


def _build_yaml_frontmatter(meta: dict) -> str:
    """Generate clean YAML frontmatter for Obsidian-style notes. Zero external deps."""
    lines = ["---"]

    # Core identity
    lines.append(f"id: {meta.get('id', '')}")
    lines.append(f"status: {meta.get('status', 'idea')}")
    if meta.get("symbol"):
        lines.append(f"symbol: {meta.get('symbol')}")
    if meta.get("timeframe"):
        lines.append(f"timeframe: {meta.get('timeframe')}")
    if meta.get("template"):
        lines.append(f"template: {meta.get('template')}")

    # P&L block
    pnl = meta.get("pnl", {}) or {}
    pnl_keys = ("direction", "entry", "stop", "target", "exit", "rr", "rr_source",
                "realized_r", "realized_r_source", "result")
    if any(pnl.get(k) is not None for k in pnl_keys):
        lines.append("pnl:")
        for k in pnl_keys:
            if pnl.get(k) is not None:
                lines.append(f"  {k}: {pnl[k]}")

    # Tags
    tags = meta.get("tags", [])
    if tags:
        lines.append("tags:")
        for t in tags:
            lines.append(f"  - {t}")

    # Timestamps
    if meta.get("created_at"):
        lines.append(f"created_at: {meta['created_at']}")
    if meta.get("updated_at"):
        lines.append(f"updated_at: {meta['updated_at']}")
    if meta.get("closed_at"):
        lines.append(f"closed_at: {meta['closed_at']}")

    lines.append("---")
    return "\n".join(lines)


def _coerce_scalar(value: str):
    """Turn a frontmatter scalar string into int/float where it round-trips cleanly."""
    v = value.strip()
    if v == "":
        return ""
    try:
        i = int(v)
        return i
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v


# Never coerced: a symbol such as 700 or 0700 is text, not a number.
_TEXT_FIELDS = ("id", "symbol", "timeframe", "template", "template_hash")


def _parse_frontmatter(text: str) -> dict:
    """Parse the YAML subset that _build_yaml_frontmatter emits. Zero deps.

    Handles top-level `key: value`, a nested `pnl:` block, and a `tags:` list.
    Anything outside that shape is ignored, so it stays tolerant.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    meta: dict = {}
    section = None  # None | "pnl" | "tags"
    for raw in lines[1:]:
        if raw.strip() == "---":
            break
        indented = raw[:1] in (" ", "\t")
        stripped = raw.strip()
        if not stripped:
            continue

        if not indented:
            section = None
            if stripped == "pnl:":
                meta["pnl"] = {}
                section = "pnl"
            elif stripped == "tags:":
                meta["tags"] = []
                section = "tags"
            elif ":" in stripped:
                key, _, val = stripped.partition(":")
                key = key.strip()
                meta[key] = val.strip() if key in _TEXT_FIELDS else _coerce_scalar(val)
        else:
            if section == "tags" and stripped.startswith("-"):
                meta.setdefault("tags", []).append(stripped[1:].strip())
            elif section == "pnl" and ":" in stripped:
                key, _, val = stripped.partition(":")
                meta.setdefault("pnl", {})[key.strip()] = _coerce_scalar(val)

    return meta


def import_notes(from_dir: str) -> None:
    """Rebuild/merge the metadata store from Markdown files with frontmatter.

    Reads only — never writes into notes/. Merges idempotently: a record is skipped
    when the store already has a newer (or equal) updated_at, so re-running is safe.
    """
    src = Path(from_dir)
    if not src.is_dir():
        print(f"Import source not found or not a directory: {from_dir}")
        return

    store = load_store()
    # Note: we deliberately do NOT migrate here. Migration would recreate fresh
    # default records (updated_at=now) for the still-present .md files, which would
    # then look "newer" than the frontmatter and block the very recovery we want.

    imported = 0
    skipped = 0
    for md_file in sorted(src.glob("*.md")):
        meta = _parse_frontmatter(md_file.read_text())
        note_id = str(meta.get("id") or md_file.stem)
        if not meta:
            continue
        if not _valid_note_id(note_id):
            print(f"Skipping {md_file.name}: unsafe note id {note_id!r}")
            skipped += 1
            continue
        meta["id"] = note_id
        _ensure_schema(meta)
        _derive_r(meta.get("pnl", {}))

        existing = store["notes"].get(note_id)
        if existing and existing.get("updated_at", "") >= meta.get("updated_at", ""):
            skipped += 1
            continue

        store["notes"][note_id] = meta
        imported += 1

    save_store(store)
    print(f"Imported {imported} note(s), skipped {skipped} (store had same-or-newer). Source: {from_dir}")


LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _host_only(value: str) -> str:
    """Return the hostname from a Host header, or "" if the header is not host[:port].

    A value such as ``localhost:8765/hidden?`` used to reduce to ``localhost``.
    Starlette rebuilds ``request.url`` from that header, so the extra path can
    hide the real route from a check that reads ``request.url.path``. Reject
    anything that is not a host with an optional numeric port.
    """
    value = (value or "").strip().lower()
    if not value or any(char in value for char in "/\\?#@ \t\r\n"):
        return ""
    if value.startswith("["):
        host, sep, rest = value[1:].partition("]")
        if not sep or not host:
            return ""
        if rest and not (rest.startswith(":") and rest[1:].isdigit()):
            return ""
        return host
    if value.count(":") == 1:
        host, port = value.split(":", 1)
        if not port.isdigit():
            return ""
        return host
    return value


def _request_allowed(method: str, path: str, headers, allowed_hosts) -> bool:
    """Reject DNS-rebinding and cross-site (CSRF) requests to the local viewer.

    The viewer has no login, so the browser is the trust boundary:
    - Host must be one we serve as (blocks DNS rebinding, which would otherwise
      let any website read /export/json). ``allowed_hosts=None`` disables this.
    - State-changing requests (POSTs and the GET /delete route) must not come
      from another site: Sec-Fetch-Site and Origin are checked when present.
    """
    host = headers.get("host", "")
    if allowed_hosts is not None and _host_only(host) not in allowed_hosts:
        return False

    if method.upper() in _UNSAFE_METHODS or path.startswith("/delete/"):
        if headers.get("sec-fetch-site", "") in ("cross-site", "same-site"):
            return False
        origin = headers.get("origin")
        if origin is not None:
            if origin == "null":
                return False
            netloc = origin.split("://", 1)[-1]
            if netloc.lower() != host.lower():
                return False
    return True


def create_app(allowed_hosts=LOOPBACK_HOSTS):
    """Create the FastAPI web viewer app (reusable for CLI and previews).

    ``allowed_hosts``: Host header values (without port) the app answers to.
    Defaults to loopback names; pass ``None`` to skip the Host check (e.g. when
    deliberately served behind a proxy or on a LAN address).
    """
    try:
        from fastapi import FastAPI, Form
        from fastapi import Request
        from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
        from jinja2 import Template
    except ImportError:
        raise RuntimeError(
            "Web dependencies missing.\n"
            "Install with: pip install 'market-structure-notes[web]'\n"
            "This pulls in FastAPI, Uvicorn, Jinja2, and python-multipart (required for form handling)."
        )

    app = FastAPI(title="Market Structure Notes")
    hosts = None if allowed_hosts is None else frozenset(h.lower() for h in allowed_hosts)

    @app.middleware("http")
    async def security_guard(request: Request, call_next):
        # scope["path"] is the path the router dispatched. request.url.path is
        # rebuilt from the Host header and can be a different path.
        raw_path = request.scope.get("path", "")
        if not _request_allowed(request.method, raw_path, request.headers, hosts):
            return PlainTextResponse("Forbidden", status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    def _note_exists(note_id: str) -> bool:
        if not _valid_note_id(note_id):
            return False
        path = _safe_note_path(f"{note_id}.md")
        return path is not None and path.exists()

    BASE_HTML = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>MSN • Market Structure Notes</title>
        <script src="https://cdn.tailwindcss.com"></script>
        <style>
            body { font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }
            .note-card { transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1); }
            .note-card:hover { transform: translateY(-1px); box-shadow: 0 10px 15px -3px rgb(0 0 0 / 0.05); }
            pre { font-size: 13px; line-height: 1.5; }
            .modal { animation: fadeInScale 0.2s ease-out; }
            @keyframes fadeInScale { from { opacity: 0; transform: scale(0.95); } to { opacity: 1; transform: scale(1); } }
        </style>
    </head>
    <body class="bg-zinc-950 text-zinc-200">
        <div class="max-w-6xl mx-auto px-4 sm:px-6 py-8">
            <div class="flex flex-wrap items-center justify-between gap-4 mb-8">
                <div class="flex items-center gap-3">
                    <div class="w-9 h-9 bg-white rounded-xl flex items-center justify-center">
                        <span class="text-zinc-950 font-bold text-xl">M</span>
                    </div>
                    <div>
                        <div class="font-semibold text-2xl tracking-tight">Market Structure Notes</div>
                        <div class="text-xs text-zinc-500 -mt-1">v1.0.0</div>
                    </div>
                </div>
                <div class="flex flex-wrap items-center gap-1 sm:gap-4 text-sm">
                    <a href="/" class="px-4 py-2 rounded-xl hover:bg-zinc-900 transition-colors">Notes</a>
                    <a href="/templates" class="px-4 py-2 rounded-xl hover:bg-zinc-900 transition-colors">Templates</a>
                    <button onclick="showCreateModal()" 
                            class="px-5 py-2 bg-white text-zinc-950 rounded-2xl text-sm font-medium hover:bg-zinc-200 transition-colors">+ New Note</button>
                    <a href="https://github.com/Starchild-ai-agent/community-projects" target="_blank" 
                       class="px-4 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 transition-colors">GitHub</a>
                </div>
            </div>
            {{content}}
        </div>

        <!-- Create Modal -->
        <div id="createModal" class="hidden fixed inset-0 bg-black/60 flex items-center justify-center z-50">
            <div class="bg-zinc-900 border border-zinc-800 rounded-3xl p-8 w-full max-w-lg modal">
                <div class="flex justify-between items-center mb-6">
                    <div class="font-semibold text-xl">Create New Note</div>
                    <button onclick="hideCreateModal()" class="text-zinc-500 hover:text-white">✕</button>
                </div>
                <form method="post" action="/create">
                    <div class="grid grid-cols-2 gap-4 mb-4">
                        <div>
                            <label class="text-xs text-zinc-500 block mb-1">Template</label>
                            <select name="template" class="w-full bg-zinc-950 border border-zinc-800 rounded-2xl px-4 py-3 text-sm">
                                {% for t in templates %}<option value="{{ t | e }}">{{ t | e }}</option>{% endfor %}
                            </select>
                        </div>
                        <div>
                            <label class="text-xs text-zinc-500 block mb-1">Symbol</label>
                            <input type="text" name="symbol" value="BTC" class="w-full bg-zinc-950 border border-zinc-800 rounded-2xl px-4 py-3 text-sm font-mono">
                        </div>
                    </div>
                    <div class="mb-6">
                        <label class="text-xs text-zinc-500 block mb-1">Timeframe</label>
                        <input type="text" name="timeframe" value="4H" class="w-full bg-zinc-950 border border-zinc-800 rounded-2xl px-4 py-3 text-sm font-mono">
                    </div>
                    <div class="flex gap-3">
                        <button type="button" onclick="hideCreateModal()" 
                                class="flex-1 py-3 rounded-2xl bg-zinc-800 hover:bg-zinc-700 transition-colors text-sm">Cancel</button>
                        <button type="submit" 
                                class="flex-1 py-3 rounded-2xl bg-white text-zinc-950 font-medium text-sm">Create Note</button>
                    </div>
                </form>
            </div>
        </div>

        <script>
            function showCreateModal() {
                document.getElementById('createModal').classList.remove('hidden');
                document.getElementById('createModal').classList.add('flex');
            }
            function hideCreateModal() {
                document.getElementById('createModal').classList.add('hidden');
                document.getElementById('createModal').classList.remove('flex');
            }
            // Close modal on escape
            document.addEventListener('keydown', function(e) {
                if (e.key === 'Escape') hideCreateModal();
            });
        </script>
    </body>
    </html>
    """

    @app.get("/", response_class=HTMLResponse)
    def index(q: str = "", symbol: str = "", status: str = ""):
        ensure_notes_dir()

        # === v0.1: Use the metadata store for rich data ===
        meta_notes = list_notes_meta(status=status if status else None, symbol=symbol if symbol else None)

        # Apply text search on top of metadata results (search in id + tags + we will check content if needed)
        if q:
            filtered = []
            for m in meta_notes:
                note_path = _note_file_exact(m["id"])
                content = note_path.read_text().lower() if note_path is not None else ""
                if (q.lower() in m['id'].lower() or
                    q.lower() in " ".join(m.get('tags', [])) or
                    q.lower() in content):
                    filtered.append(m)
            meta_notes = filtered

        # Build symbol set for pills (from store for speed)
        all_symbols = set(m['symbol'] for m in list_notes_meta() if m.get('symbol'))

        # Current active filter display
        filter_pill = ""
        active_filters = []
        if symbol:
            active_filters.append(f"symbol:{symbol}")
        if status:
            active_filters.append(f"status:{status}")
        if active_filters:
            filter_pill = f'<a href="/" class="inline-flex items-center gap-1 px-3 py-1 bg-white text-zinc-950 text-xs rounded-full font-medium">Filtering: {_esc(" + ".join(active_filters))} <span class="text-zinc-500">×</span></a>'

        # Symbol pills (clickable)
        symbol_pills = ""
        if all_symbols:
            pills = []
            for sym in sorted(all_symbols):
                active = "bg-white text-zinc-950" if sym == symbol else "bg-zinc-800 hover:bg-zinc-700"
                pills.append(f'<a href="/?symbol={_esc(_q(sym))}{"&amp;status="+_esc(_q(status)) if status else ""}" class="px-3 py-1 text-xs rounded-full {active} transition-colors">{_esc(sym)}</a>')
            symbol_pills = "".join(pills)

        # Status filter pills (new in v0.1)
        status_pills = ""
        status_options = ["idea", "paper", "closed"]
        status_labels = {"idea": "💡 Idea", "paper": "📝 Paper", "closed": "✅ Closed"}
        st_pills = []
        for st in status_options:
            active = "bg-white text-zinc-950" if st == status else "bg-zinc-800 hover:bg-zinc-700"
            href = f"/?status={st}"
            if symbol: href += f"&amp;symbol={_esc(_q(symbol))}"
            st_pills.append(f'<a href="{href}" class="px-3 py-1 text-xs rounded-full {active} transition-colors">{status_labels[st]}</a>')
        status_pills = "".join(st_pills)
        
        # Use real stats from store (v0.1)
        store_stats = get_stats()
        perf = store_stats["performance"]

        stats_html = f"""
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            <div class="bg-zinc-900 rounded-3xl p-6">
                <div class="text-sm text-zinc-500">Total Notes</div>
                <div class="text-4xl font-semibold mt-2">{store_stats['total_notes']}</div>
            </div>
            <div class="bg-zinc-900 rounded-3xl p-6">
                <div class="text-sm text-zinc-500 mb-2">Symbols Tracked</div>
                <div class="flex flex-wrap gap-1.5">{symbol_pills or '<span class="text-xs text-zinc-500">No symbols yet</span>'}</div>
            </div>
            <div class="bg-zinc-900 rounded-3xl p-6">
                <div class="text-sm text-zinc-500 mb-1">Status</div>
                <div class="flex flex-wrap gap-1.5">{status_pills}</div>
            </div>
            <div class="bg-zinc-900 rounded-3xl p-6">
                <div class="text-sm text-zinc-500">Win Rate (closed)</div>
                <div class="text-4xl font-semibold mt-1">{perf['win_rate']}% <span class="text-sm text-zinc-500">({perf['wins']}W / {perf['losses']}L)</span></div>
            </div>
        </div>
        {f'<div class="mb-4">{filter_pill}</div>' if filter_pill else ''}
        """

        search_html = f"""
        <div class="mb-6 flex flex-wrap gap-3">
            <form method="get" class="flex-1 flex gap-2">
                <input type="text" name="q" value="{_esc(q)}" placeholder="Search notes..." 
                       class="flex-1 min-w-0 bg-zinc-900 border border-zinc-800 rounded-2xl px-5 py-3 text-sm focus:outline-none focus:border-zinc-700">
                {f'<input type="hidden" name="symbol" value="{_esc(symbol)}">' if symbol else ''}
                <button type="submit" class="px-5 py-3 bg-zinc-800 hover:bg-zinc-700 rounded-2xl text-sm font-medium">Search</button>
            </form>
            <button onclick="showCreateModal()" 
                    class="px-6 py-3 bg-white text-zinc-950 rounded-2xl text-sm font-medium whitespace-nowrap">+ Quick Create</button>
        </div>
        """

        # Export bar (v1.0)
        export_html = """
        <div class="flex flex-wrap items-center gap-3 mb-6 text-sm">
            <div class="text-zinc-500">Backup / export (full notes, not redacted):</div>
            <a href="/export/json" class="px-4 py-1.5 bg-zinc-800 hover:bg-zinc-700 rounded-2xl text-xs font-medium">JSON</a>
            <a href="/export/all" class="px-4 py-1.5 bg-zinc-800 hover:bg-zinc-700 rounded-2xl text-xs font-medium">All Notes (.zip)</a>
        </div>
        """

        notes_html = ""
        if meta_notes:
            for m in meta_notes:
                nid = _esc(m['id'])
                nid_url = _esc(_q(m['id']))
                status = m.get('status', 'idea')
                status_badge = {
                    'idea': '<span class="px-2 py-0.5 text-[10px] rounded-full bg-amber-900/60 text-amber-300">IDEA</span>',
                    'paper': '<span class="px-2 py-0.5 text-[10px] rounded-full bg-blue-900/60 text-blue-300">PAPER</span>',
                    'closed': '<span class="px-2 py-0.5 text-[10px] rounded-full bg-emerald-900/60 text-emerald-300">CLOSED</span>',
                }.get(status, '')

                pnl = m.get('pnl', {})
                pnl_html = ""
                if pnl.get('result'):
                    color = "text-emerald-400" if pnl['result'] == 'win' else ("text-red-400" if pnl['result'] == 'loss' else "text-zinc-400")
                    pnl_html = f'<span class="{color} text-xs font-medium">{_esc(str(pnl["result"]).upper())}</span> R:R {_esc(str(pnl.get("rr", "?")))}'
                elif pnl.get('entry'):
                    pnl_html = f'<span class="text-xs text-zinc-400">entry {_esc(str(pnl.get("entry")))}</span>'

                tags_html = ""
                if m.get('tags'):
                    tags_html = " ".join([f'<span class="text-[10px] px-1.5 py-0.5 bg-zinc-800 rounded text-zinc-400">#{_esc(str(t))}</span>' for t in m['tags']])

                notes_html += f"""
                <div class="note-card bg-zinc-900 border border-zinc-800 rounded-3xl p-5 mb-3 hover:border-zinc-700">
                    <div class="flex flex-wrap items-start justify-between gap-2 mb-2">
                        <a href="/edit/{nid_url}.md" class="font-mono text-sm text-white hover:underline">{nid}</a>
                        <div class="flex items-center gap-2">
                            {status_badge}
                            <a href="/edit/{nid_url}.md" class="text-[10px] px-2 py-0.5 bg-zinc-950 hover:bg-zinc-800 rounded text-zinc-400">edit</a>
                        </div>
                    </div>

                    <div class="flex flex-wrap items-center gap-3 text-xs mb-3">
                        <span class="text-zinc-400">{_esc(str(m.get('symbol','')))} {_esc(str(m.get('timeframe','')))}</span>
                        {pnl_html}
                        {tags_html}
                    </div>

                    <!-- Quick status actions (v0.1) -->
                    <div class="flex gap-1.5 mb-2">
                        <form method="post" action="/set-status/{nid_url}" class="inline">
                            <input type="hidden" name="status" value="idea">
                            <button type="submit" class="text-[10px] px-2 py-0.5 rounded bg-amber-900/40 hover:bg-amber-900/70 text-amber-300">Idea</button>
                        </form>
                        <form method="post" action="/set-status/{nid_url}" class="inline">
                            <input type="hidden" name="status" value="paper">
                            <button type="submit" class="text-[10px] px-2 py-0.5 rounded bg-blue-900/40 hover:bg-blue-900/70 text-blue-300">Paper</button>
                        </form>
                        <form method="post" action="/set-status/{nid_url}" class="inline">
                            <input type="hidden" name="status" value="closed">
                            <button type="submit" class="text-[10px] px-2 py-0.5 rounded bg-emerald-900/40 hover:bg-emerald-900/70 text-emerald-300">Closed</button>
                        </form>
                    </div>
                </div>
                """
        else:
            notes_html = '<div class="text-center py-12 text-zinc-500">No notes found for this filter. <a href="/" class="underline">Clear filter</a></div>'

        content = stats_html + export_html + search_html + notes_html
        templates = list_templates()
        return HTMLResponse(Template(BASE_HTML).render(content=content, templates=templates))

    @app.get("/templates", response_class=HTMLResponse)
    def templates_page():
        tpls = list_templates()
        html = "<div class='max-w-2xl'><h2 class='text-2xl font-semibold mb-6'>Available Templates</h2>"
        for t in tpls:
            tpl_content = load_template(t)
            preview = tpl_content[:320] + "..." if len(tpl_content) > 320 else tpl_content
            html += f"""
            <div class="mb-4 bg-zinc-900 border border-zinc-800 rounded-3xl p-5">
                <div class="font-medium mb-2">{_esc(t)}</div>
                <pre class="text-xs text-zinc-400 whitespace-pre-wrap font-mono">{_esc(preview)}</pre>
            </div>
            """
        html += "</div>"
        templates = list_templates()
        return HTMLResponse(Template(BASE_HTML).render(content=html, templates=templates))

    @app.get("/edit/{filename}", response_class=HTMLResponse)
    def edit_note(filename: str):
        path = _safe_note_path(filename)
        if path is None or not path.exists():
            return HTMLResponse("Note not found", status_code=404)
        
        content = path.read_text()
        note_id = path.stem
        e_id = _esc(_q(note_id))
        e_file = _esc(_q(filename))

        # Pull metadata (v0.1)
        meta = get_note_meta(note_id) or {"status": "idea", "pnl": {}, "tags": []}
        status = meta.get("status", "idea")
        pnl = meta.get("pnl", {})

        status_badge = {
            "idea": '<span class="px-3 py-1 text-sm rounded-full bg-amber-900/60 text-amber-300">IDEA</span>',
            "paper": '<span class="px-3 py-1 text-sm rounded-full bg-blue-900/60 text-blue-300">PAPER</span>',
            "closed": '<span class="px-3 py-1 text-sm rounded-full bg-emerald-900/60 text-emerald-300">CLOSED</span>',
        }.get(status, _esc(str(status)))

        pnl_display = ""
        if pnl.get("result"):
            color = "emerald" if pnl["result"] == "win" else ("red" if pnl["result"] == "loss" else "zinc")
            pnl_display = f'<span class="text-{color}-400 font-medium">{_esc(str(pnl["result"]).upper())}</span>  |  R:R {_esc(str(pnl.get("rr", "-")))}  |  entry {_esc(str(pnl.get("entry", "-")))} → exit {_esc(str(pnl.get("exit", "-")))}'
        elif pnl.get("entry"):
            pnl_display = f'entry {_esc(str(pnl.get("entry")))} (no exit yet)'

        tags_display = " ".join([f'<span class="text-xs px-2 py-0.5 bg-zinc-800 rounded">#{_esc(str(t))}</span>' for t in meta.get("tags", [])]) or '<span class="text-xs text-zinc-500">no tags</span>'

        # Pre-compute selected options for P&L form
        res = pnl.get("result") or ""
        sel_win = "selected" if res == "win" else ""
        sel_loss = "selected" if res == "loss" else ""
        sel_be  = "selected" if res == "breakeven" else ""
        direction = pnl.get("direction") or ""
        sel_long = "selected" if direction == "long" else ""
        sel_short = "selected" if direction == "short" else ""

        def r_field(metric):
            value = pnl.get(metric)
            display = "" if value is None else _esc(str(value))
            if pnl.get(f"{metric}_source") == "derived":
                return "", display or "Auto"
            return display, "Auto"

        rr_value, rr_placeholder = r_field("rr")
        realized_r_value, realized_r_placeholder = r_field("realized_r")

        html = f"""
        <div class="max-w-7xl">
            <!-- Metadata bar (v0.1) -->
            <div class="bg-zinc-900 border border-zinc-800 rounded-3xl p-4 mb-6 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
                <div class="flex items-center gap-3">
                    <span class="text-zinc-500 text-xs">STATUS</span> {status_badge}
                </div>
                <div class="flex items-center gap-3">
                    <span class="text-zinc-500 text-xs">P&amp;L</span> <span class="text-zinc-300">{pnl_display or '—'}</span>
                </div>
                <div class="flex items-center gap-2">
                    <span class="text-zinc-500 text-xs">TAGS</span> {tags_display}
                </div>
                <div class="flex-1"></div>
                <div class="flex items-center gap-2 text-xs">
                    <form method="post" action="/set-status/{e_id}" class="flex gap-1">
                        <button name="status" value="idea" class="px-2 py-0.5 rounded bg-amber-900/50 hover:bg-amber-900/80">Idea</button>
                        <button name="status" value="paper" class="px-2 py-0.5 rounded bg-blue-900/50 hover:bg-blue-900/80">Paper</button>
                        <button name="status" value="closed" class="px-2 py-0.5 rounded bg-emerald-900/50 hover:bg-emerald-900/80">Closed</button>
                    </form>
                </div>
            </div>

            <!-- Quick P&L form (v0.1) -->
            <div class="bg-zinc-900 border border-zinc-800 rounded-3xl p-4 mb-6">
                <form method="post" action="/set-pnl/{e_id}" class="flex flex-wrap items-end gap-3 text-sm">
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Direction</label>
                        <select name="direction" class="bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm">
                            <option value="">—</option>
                            <option value="long" {sel_long}>long</option>
                            <option value="short" {sel_short}>short</option>
                        </select>
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Entry</label>
                        <input type="text" name="entry" value="{_esc(str(pnl.get('entry') or ''))}" class="w-28 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Stop</label>
                        <input type="text" name="stop" value="{_esc(str(pnl.get('stop') or ''))}" class="w-28 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Target</label>
                        <input type="text" name="target" value="{_esc(str(pnl.get('target') or ''))}" class="w-28 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Exit</label>
                        <input type="text" name="exit" value="{_esc(str(pnl.get('exit') or ''))}" class="w-28 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">R:R override</label>
                        <input type="text" name="rr" value="{rr_value}" placeholder="{rr_placeholder}" class="w-20 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Realized R override</label>
                        <input type="text" name="realized_r" value="{realized_r_value}" placeholder="{realized_r_placeholder}" class="w-20 bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm font-mono">
                    </div>
                    <div>
                        <label class="block text-[10px] text-zinc-500 mb-0.5">Result</label>
                        <select name="result" class="bg-zinc-950 border border-zinc-800 rounded-xl px-3 py-1.5 text-sm">
                            <option value="">—</option>
                            <option value="win" {sel_win}>win</option>
                            <option value="loss" {sel_loss}>loss</option>
                            <option value="breakeven" {sel_be}>breakeven</option>
                        </select>
                    </div>
                    <button type="submit" class="ml-2 px-5 py-1.5 bg-white text-zinc-950 rounded-2xl text-sm font-medium">Save P&amp;L</button>
                </form>
            </div>

            <div class="flex flex-wrap items-center justify-between gap-3 mb-6">
                <div>
                    <div class="font-mono text-sm text-zinc-500">{_esc(filename)}</div>
                    <div class="text-3xl font-semibold tracking-tight">Edit Note</div>
                </div>
                <div class="flex flex-wrap items-center gap-3">
                    <a href="/share/{e_file}" onclick="return confirmShare()" title="Uses the last saved version of this note"
                       class="px-5 py-2 text-sm rounded-2xl bg-zinc-800 hover:bg-zinc-700 transition-colors">Share redacted copy</a>
                    <button onclick="confirmDelete()" 
                            class="px-5 py-2 text-sm rounded-2xl border border-red-900/50 text-red-400 hover:bg-red-950/50 transition-colors">Delete</button>
                    <a href="/" class="px-5 py-2 text-sm rounded-2xl bg-zinc-800 hover:bg-zinc-700 transition-colors">← Back to Notes</a>
                </div>
            </div>

            <form method="post" action="/save/{e_file}" id="editForm">
                <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    <!-- Editor -->
                    <div>
                        <div class="flex items-center justify-between mb-2 px-1">
                            <div class="text-xs uppercase tracking-widest text-zinc-500">Markdown Source</div>
                            <div class="text-[10px] text-zinc-600">Ctrl+S to save</div>
                        </div>
                        <textarea id="editor" name="content" 
                                  class="w-full h-[620px] bg-zinc-900 border border-zinc-800 rounded-3xl p-6 font-mono text-sm leading-relaxed focus:outline-none focus:border-zinc-700 resize-y"
                                  oninput="updatePreview()">{_esc(content)}</textarea>
                    </div>

                    <!-- Live Preview -->
                    <div>
                        <div class="text-xs uppercase tracking-widest text-zinc-500 mb-2 px-1">Live Preview</div>
                        <div id="preview" 
                             class="w-full h-[620px] bg-zinc-900 border border-zinc-800 rounded-3xl p-6 overflow-auto prose prose-invert prose-sm max-w-none text-zinc-200">
                        </div>
                    </div>
                </div>

                <div class="mt-6 flex gap-3">
                    <button type="submit" class="px-8 py-3 bg-white text-zinc-950 rounded-2xl font-medium hover:bg-zinc-200 transition-colors">Save Changes</button>
                    <a href="/" class="px-8 py-3 bg-zinc-800 hover:bg-zinc-700 rounded-2xl transition-colors">Cancel</a>
                </div>
            </form>
        </div>

        <!-- Delete Modal -->
        <div id="deleteModal" class="hidden fixed inset-0 bg-black/70 flex items-center justify-center z-50">
            <div class="bg-zinc-900 border border-zinc-800 rounded-3xl p-8 w-full max-w-sm">
                <div class="font-semibold text-xl mb-2">Delete this note?</div>
                <div class="text-sm text-zinc-400 mb-6">This action cannot be undone. The file will be permanently removed.</div>
                <div class="flex gap-3">
                    <button onclick="hideDeleteModal()" 
                            class="flex-1 py-3 rounded-2xl bg-zinc-800 hover:bg-zinc-700 transition-colors">Cancel</button>
                    <button onclick="performDelete()" 
                            class="flex-1 py-3 rounded-2xl bg-red-600 hover:bg-red-700 text-white font-medium transition-colors">Delete Note</button>
                </div>
            </div>
        </div>

        <script src="https://cdn.jsdelivr.net/npm/marked@12.0.2/marked.min.js"
                integrity="sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi"
                crossorigin="anonymous"></script>
        <script src="https://cdn.jsdelivr.net/npm/dompurify@3.5.1/dist/purify.min.js"
                integrity="sha384-0wW2WsM7JTc/TTsxe+kNSzU+dvZH64ADzDeTAofsegjyZ0zHFqR13c2PNlRYidAV"
                crossorigin="anonymous"></script>
        <script>
            function updatePreview() {{
                const source = document.getElementById('editor').value;
                const preview = document.getElementById('preview');
                // Notes can contain raw HTML (e.g. imported from elsewhere), so
                // sanitize before injecting into the page.
                preview.innerHTML = DOMPurify.sanitize(marked.parse(source));
            }}
            
            // The share copy is made from the saved note, and leaving drops unsaved text.
            function confirmShare() {{
                const editor = document.getElementById('editor');
                return editor.value === editor.defaultValue ||
                    confirm('You have unsaved changes. The shared copy uses the last saved version, and continuing discards your changes. Continue?');
            }}

            function confirmDelete() {{
                document.getElementById('deleteModal').classList.remove('hidden');
                document.getElementById('deleteModal').classList.add('flex');
            }}
            
            function hideDeleteModal() {{
                document.getElementById('deleteModal').classList.add('hidden');
                document.getElementById('deleteModal').classList.remove('flex');
            }}
            
            function performDelete() {{
                window.location.href = '/delete/{e_file}';
            }}
            
            // Initial render
            document.addEventListener('DOMContentLoaded', function() {{
                updatePreview();
                
                // Ctrl+S to save
                document.addEventListener('keydown', function(e) {{
                    if (e.ctrlKey && e.key === 's') {{
                        e.preventDefault();
                        document.getElementById('editForm').submit();
                    }}
                }});
            }});
        </script>
        """
        templates = list_templates()
        return HTMLResponse(Template(BASE_HTML).render(content=html, templates=templates))

    @app.post("/save/{filename}")
    async def save_note(filename: str, content: str = Form(...)):
        path = _safe_note_path(filename)
        if path is None or not path.exists():
            return HTMLResponse("Note not found", status_code=404)
        path.write_text(content)
        return RedirectResponse("/", status_code=303)

    # === Redacted share copy (#18): local preview, then an explicit download ===
    # Neither route writes anything. The preview page is standalone on purpose: no
    # scripts and no CDN, so a note's private text is never on a page that can load
    # external resources. The CSP enforces that.
    SHARE_HEADERS = {
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                                   "base-uri 'none'; frame-ancestors 'none'",
        "Cache-Control": "no-store",
        # Browsers can record a download's referrer with the file; keep the note ID out
        # of it. ("no-referrer" would send Origin: null, which security_guard rejects.)
        "Referrer-Policy": "strict-origin",
    }
    SHARE_REMOVED = {
        "frontmatter": "frontmatter block",
        "metadata": "unrecognised header field(s)",
        "comments": "hidden comment(s)",
        "sensitive": "line(s), table(s) or section(s) labelled as account, size or money details",
        "html": "HTML tag(s) or block(s)",
        "links": "link target(s) of an unsafe type",
        "ids": "note link(s) or ID(s), replaced with a placeholder",
        "paths": "file path(s), replaced with a placeholder",
    }

    @app.get("/share/{filename}", response_class=HTMLResponse)
    def share_preview(filename: str):
        path = _safe_note_path(filename)
        if path is None or not path.is_file():
            return HTMLResponse("Note not found", status_code=404)
        document, removed = build_share_copy(
            path.read_text(errors="replace"), peek_note_meta(path.stem), path.stem)
        items = "".join(f"<li>{removed[kind]} {_esc(label)}</li>"
                        for kind, label in SHARE_REMOVED.items() if kind in removed)
        found = (f"<p>Left out of this note's text:</p><ul>{items}</ul>" if items
                 else "<p>Nothing in this note's text was recognised as private. Check it yourself.</p>")
        check, more = lines_to_check(document)
        if check:
            rows = "".join(f"<li>Line {n}: <code>{_esc(line[:120])}{'…' if len(line) > 120 else ''}</code></li>"
                           for n, line in check)
            found += (f"<p>Still in the copy and worth a second look (money, sizes, links or contacts):</p>"
                      f"<ul>{rows}{f'<li>and {more} more</li>' if more else ''}</ul>"
                      "<p>This list is not complete. Names, for example, are not detected.</p>")
        # The newline after <textarea> is dropped by the HTML parser, not part of the copy.
        return HTMLResponse(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Share redacted copy</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #09090b; color: #e4e4e7; font: 16px/1.5 system-ui, sans-serif; }}
  main {{ max-width: 860px; margin: 0 auto; padding: 32px 20px; }}
  h1 {{ font-size: 26px; line-height: 1.25; margin: 0 0 8px; }}
  p {{ margin: 0 0 12px; }}
  ul {{ margin: 0 0 12px; padding-left: 22px; }}
  code {{ overflow-wrap: anywhere; color: #e4e4e7; }}
  .muted {{ color: #a1a1aa; font-size: 14px; }}
  .warn {{ border: 1px solid #b45309; background: #27180a; border-radius: 12px; padding: 14px 16px; margin: 20px 0; }}
  .warn p:last-child {{ margin: 0; }}
  label {{ display: block; font-weight: 600; margin: 20px 0 6px; }}
  textarea {{ width: 100%; height: 55vh; min-height: 300px; padding: 16px; resize: vertical; border-radius: 12px;
             border: 1px solid #52525b; background: #18181b; color: inherit; font: 16px/1.55 ui-monospace, monospace; }}
  .actions {{ display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0; }}
  .actions > * {{ font: 600 16px/1.25 system-ui, sans-serif; padding: 13px 22px; border-radius: 12px; border: 0;
                text-decoration: none; cursor: pointer; }}
  button {{ background: #fff; color: #09090b; }}
  .cancel {{ background: #3f3f46; color: #fff; }}
  :focus-visible {{ outline: 3px solid #60a5fa; outline-offset: 2px; }}
</style>
</head>
<body>
<main>
<h1>Share redacted copy</h1>
<p>This is a separate copy made from the last saved version of one note. Edit it here, then download it. Your original note and its data are not changed, and nothing is uploaded or posted.</p>
<div class="warn">
<p><strong>Check every line before you share it.</strong> Automatic redaction does not catch everything. Prices, names, dates, links, screenshots, identifiers and free text may still identify you.</p>
</div>
<div class="muted">
{found}
<p>Tags, timestamps, the note ID and any stored field this page doesn't recognise are never included.</p>
</div>
<form method="post" action="/share-download">
<label for="copy">Your copy (Markdown, downloaded exactly as shown)</label>
<textarea id="copy" name="content" spellcheck="false" autocomplete="off" autocapitalize="off">
{_esc(document)}</textarea>
<div class="actions">
<button type="submit">Download {SHARE_FILENAME}</button>
<a class="cancel" href="/edit/{_esc(_q(filename))}">Cancel</a>
</div>
</form>
<p class="muted">Edits here are not saved: leaving this page discards them. This is not a backup. To keep complete, unredacted notes, use Backup / export on the notes page.</p>
</main>
</body>
</html>
""", headers=SHARE_HEADERS)

    @app.post("/share-download")
    async def share_download(content: str = Form("")):
        # Returns the reviewed text and nothing else. No note ID in the URL, because
        # browsers can store a download's source address with the file. Forms submit
        # line breaks as CRLF; restore the LF the page showed.
        body = content.replace("\r\n", "\n").encode("utf-8", errors="replace")
        return Response(body, media_type="text/markdown", headers={
            **SHARE_HEADERS, "Content-Disposition": f'attachment; filename="{SHARE_FILENAME}"'})

    @app.post("/create")
    async def create_from_web(template: str = Form(...), symbol: str = Form(...), timeframe: str = Form(...)):
        try:
            create_note(template, symbol, timeframe)
        except DuplicateNoteError as e:
            nid = _esc(e.note_id)
            body = f"""
            <div class="max-w-xl mx-auto bg-zinc-900 rounded-3xl p-8 mt-8">
                <h1 class="text-xl font-semibold mb-2">That note already exists</h1>
                <p class="text-zinc-400 mb-6">There is already a note for
                    <span class="font-mono text-white">{nid}</span>. Nothing was created and the
                    existing note was left exactly as it was.</p>
                <div class="flex gap-3">
                    <a href="/edit/{_esc(_q(e.note_id))}.md"
                       class="px-5 py-2 bg-white text-zinc-950 rounded-2xl text-sm font-medium hover:bg-zinc-200">Open the existing note</a>
                    <a href="/" class="px-5 py-2 rounded-2xl text-sm bg-zinc-800 hover:bg-zinc-700">Back to notes</a>
                </div>
                <p class="text-sm text-zinc-500 mt-6">To start a different note, use another symbol or timeframe.</p>
            </div>"""
            return HTMLResponse(Template(BASE_HTML).render(content=body, templates=list_templates()), status_code=409)
        except (ValueError, FileNotFoundError) as e:
            return PlainTextResponse(str(e), status_code=400)
        return RedirectResponse("/", status_code=303)

    @app.get("/delete/{filename}")
    async def delete_note(filename: str):
        path = _safe_note_path(filename)
        if path and path.exists():
            path.unlink()
            # Drop the deleted note's own record so it stops counting in the
            # listing, totals and closed-trade stats. Other records are untouched.
            delete_note_meta(path.stem)
        return RedirectResponse("/", status_code=303)

    # === v0.1: Status & P&L updates from web ===
    @app.post("/set-status/{note_id}")
    async def set_status_web(note_id: str, status: str = Form(...)):
        if not _note_exists(note_id):
            return HTMLResponse("Note not found", status_code=404)
        try:
            set_status(note_id, status)
        except Exception as e:
            print(f"Status update error: {e}")
        return RedirectResponse("/", status_code=303)

    @app.post("/set-pnl/{note_id}")
    async def set_pnl_web(
        note_id: str,
        direction: str = Form(""),
        entry: str = Form(""),
        stop: str = Form(""),
        target: str = Form(""),
        exit: str = Form(""),
        rr: str = Form(""),
        realized_r: str = Form(""),
        result: str = Form(""),
    ):
        if not _note_exists(note_id):
            return HTMLResponse("Note not found", status_code=404)

        def _finite(raw: str) -> float:
            value = float(raw)
            if not math.isfinite(value):
                raise ValueError(f"not a finite number: {raw!r}")
            return value

        try:
            # Same choices the CLI enforces via argparse.
            if direction and direction not in ("long", "short"):
                raise ValueError(f"invalid direction: {direction!r}")
            if result and result not in ("win", "loss", "breakeven"):
                raise ValueError(f"invalid result: {result!r}")
            updates = {}
            if direction: updates["direction"] = direction
            if entry: updates["entry"] = _finite(entry)
            if stop:  updates["stop"]  = _finite(stop)
            if target: updates["target"] = _finite(target)
            if exit:  updates["exit"]  = _finite(exit)
            if rr:    updates["rr"]    = _finite(rr)
            if realized_r: updates["realized_r"] = _finite(realized_r)
            if result: updates["result"] = result or None
            update_pnl(note_id, **updates)
        except Exception as e:
            print(f"P&L update error: {e}")
        return RedirectResponse(f"/edit/{_q(note_id)}.md", status_code=303)

    # === Export routes (v1.0) ===
    @app.get("/export/json")
    async def export_json():
        ensure_notes_dir()
        notes = _list_note_files()
        data = []
        for note in notes:
            content = note.read_text()
            symbol_match = re.search(r"Symbol:\s*([A-Z0-9]+)", content)
            symbol = symbol_match.group(1) if symbol_match else "UNKNOWN"
            data.append({
                "filename": note.name,
                "symbol": symbol,
                "content": content
            })
        return {"notes": data, "count": len(data), "exported_at": datetime.now().isoformat()}

    @app.get("/export/all")
    async def export_all_zip():
        import zipfile
        from io import BytesIO
        from fastapi.responses import StreamingResponse

        ensure_notes_dir()
        notes = _list_note_files()

        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            for note in notes:
                zip_file.writestr(note.name, note.read_text())
        
        zip_buffer.seek(0)
        filename = f"msn-notes-{datetime.now().strftime('%Y-%m-%d')}.zip"
        return StreamingResponse(
            zip_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    return app


def serve(port: int = 8765, host: str = "127.0.0.1"):
    """Start the web viewer (thin wrapper around create_app).

    Binds to loopback by default: the viewer has no authentication, so exposing
    it on a network interface gives anyone who can reach it full read/write.
    """
    try:
        import uvicorn
    except ImportError:
        print("Web dependencies missing. Install with: pip install 'market-structure-notes[web]'")
        print("This includes FastAPI + python-multipart (needed for the web forms).")
        return

    if host in ("0.0.0.0", "::", ""):
        allowed = None  # any interface: we can't know which Host names are legit
    else:
        allowed = LOOPBACK_HOSTS | {host.lower()}
    if host not in LOOPBACK_HOSTS:
        print(f"WARNING: serving on {host!r} — the viewer has NO authentication; "
              "anyone who can reach this address can read, edit and delete your notes.")

    app = create_app(allowed_hosts=allowed)
    shown = "localhost" if host in LOOPBACK_HOSTS else host
    print(f"Starting web viewer on http://{shown}:{port}")
    # uvicorn trusts X-Forwarded-* from whoever connected unless this is off.
    # The viewer is not deployed behind a reverse proxy.
    uvicorn.run(app, host=host, port=port, proxy_headers=False)


def _stats_date(value: str) -> date:
    """argparse type for --from / --to: a real calendar date written YYYY-MM-DD."""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"invalid date {value!r}: use a real date as YYYY-MM-DD")


def _stats_tag(value: str) -> str:
    """argparse type for --tag: an empty tag would look like a filter but match nothing."""
    if not value.strip():
        raise argparse.ArgumentTypeError("tag must not be empty")
    return value


def _print_filtered_stats(tag: str = None, date_from: date = None, date_to: date = None) -> None:
    """Closed-trade summary for `msn stats` with --tag, --from or --to."""
    stats = get_stats(tag=tag, date_from=date_from, date_to=date_to)
    perf = stats["performance"]
    matched = stats["closed_notes"]
    scored = perf["realized_count"]
    with_result = perf["wins"] + perf["losses"] + perf["breakevens"]

    print("\n=== Market Structure Notes — Filtered closed trades ===\n")
    if tag is not None:
        print(f"Tag:               {tag} (exact, case-sensitive)")
    if date_from is not None or date_to is not None:
        print(f"Closed (UTC):      {date_from or 'any'} to {date_to or 'any'} (inclusive)")
    print(f"Matching trades:   {matched}")

    if not matched:
        print("\nNo closed trades match, so there is no win rate or expectancy to report.")
    else:
        print(f"With realized R:   {scored}")
        print(f"Missing R:         {matched - scored}")
        print(f"Wins / Losses / BE / no result:  {perf['wins']} / {perf['losses']} / "
              f"{perf['breakevens']} / {matched - with_result}")
        if with_result:
            print(f"Win rate:          {perf['win_rate']}%  "
                  f"(wins: {perf['wins']} of {with_result} with a result)")
        else:
            print("Win rate:          n/a  (no matching trade has a result)")
        if scored:
            print(f"Expectancy:        {perf['expectancy']:+.2f}R per trade  "
                  f"(over {scored} with realized R)")
        else:
            print("Expectancy:        n/a  (no matching trade has a realized R)")

    undated = stats["undated_closed"]
    if undated:
        print(f"\nLeft out, no readable closed_at ({len(undated)}):")
        for note_id in undated:
            print(f"  {note_id}")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Market Structure Notes — structured trading journal (Wyckoff/SMC/ICT)"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__import__('msn').__version__}")

    sub = parser.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new")
    p_new.add_argument("--template", required=True, choices=list_templates())
    p_new.add_argument("--symbol", required=True)
    p_new.add_argument("--timeframe", required=True)
    p_new.add_argument("--date")

    p_list = sub.add_parser("list")
    p_list.add_argument("--filter", help="Simple text filter on filename")
    p_list.add_argument("--status", choices=["idea", "paper", "closed"], help="Filter by status")
    p_list.add_argument("--symbol", help="Filter by symbol (e.g. BTC)")
    p_list.add_argument("--verbose", action="store_true", help="Show template hash (v0.2 template versioning)")

    p_search = sub.add_parser("search")
    p_search.add_argument("query")

    p_export = sub.add_parser("export", help="Export notes")
    p_export.add_argument("--format", default="json", choices=["json", "structured", "markdown"],
                          help="json = legacy (raw content only), structured = rich JSON (analysis), markdown = Obsidian/Notion-friendly files with YAML frontmatter")

    p_templates = sub.add_parser("templates")

    # === New v0.1 commands using the metadata store ===
    p_stats = sub.add_parser(
        "stats", help="Show statistics (win rate, counts, etc.)",
        description="Show statistics. With no options, covers every note. With --tag, "
                    "--from or --to, summarizes only the closed trades that match.")
    p_stats.add_argument("--tag", type=_stats_tag,
                         help="Closed trades with this tag (exact, case-sensitive; one tag)")
    p_stats.add_argument("--from", dest="date_from", type=_stats_date, metavar="YYYY-MM-DD",
                         help="Closed on or after this UTC date (uses closed_at)")
    p_stats.add_argument("--to", dest="date_to", type=_stats_date, metavar="YYYY-MM-DD",
                         help="Closed on or before this UTC date (uses closed_at)")

    p_status = sub.add_parser("status", help="Change the status of a note")
    p_status.add_argument("note_id", help="Note ID (e.g. 2026-05-29-BTC-4H)")
    p_status.add_argument("new_status", choices=["idea", "paper", "closed"])

    p_pnl = sub.add_parser("pnl", help="Set P&L data on a note")
    p_pnl.add_argument("note_id")
    p_pnl.add_argument("--direction", choices=["long", "short"])
    p_pnl.add_argument("--entry", type=float)
    p_pnl.add_argument("--stop", type=float, help="Planned invalidation (used to derive R)")
    p_pnl.add_argument("--target", type=float, help="Planned target (used to derive planned R:R)")
    p_pnl.add_argument("--exit", type=float)
    p_pnl.add_argument("--rr", type=float, help="Override the calculated planned R:R")
    p_pnl.add_argument("--realized-r", type=float, dest="realized_r",
                       help="Override the calculated realized R")
    p_pnl.add_argument("--recalculate-r", action="store_true",
                       help="Replace stored R values with calculations from the current prices")
    p_pnl.add_argument("--result", choices=["win", "loss", "breakeven"])

    p_tag = sub.add_parser("tag", help="Add a tag to a note")
    p_tag.add_argument("note_id")
    p_tag.add_argument("tag")

    p_edit = sub.add_parser("edit", help="Edit a note in your $EDITOR (or fallback)")
    p_edit.add_argument("note_id", help="Note ID (e.g. 2026-05-29-BTC-4H)")

    p_import = sub.add_parser("import", help="Rebuild/merge the metadata store from exported Markdown frontmatter")
    p_import.add_argument("--from", dest="from_dir", required=True,
                          help="Directory of .md files with YAML frontmatter (e.g. export/markdown)")

    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--host", default="127.0.0.1",
                         help="Interface to bind (default 127.0.0.1). The viewer has no auth — "
                              "only use 0.0.0.0 on a network you trust.")

    args = parser.parse_args()

    if args.cmd == "new":
        try:
            create_note(args.template, args.symbol, args.timeframe, args.date)
        except DuplicateNoteError as e:
            parser.exit(1, f"msn new: error: {e}\n")
        except ValueError as e:
            parser.error(str(e))
    elif args.cmd == "list":
        list_notes(args.filter, status=getattr(args, "status", None), symbol=getattr(args, "symbol", None), verbose=getattr(args, "verbose", False))
    elif args.cmd == "search":
        search_notes(args.query)
    elif args.cmd == "export":
        export_notes(args.format)
    elif args.cmd == "templates":
        print("\n".join(list_templates()))
    elif args.cmd == "stats" and (args.tag, args.date_from, args.date_to) != (None, None, None):
        if args.date_from and args.date_to and args.date_from > args.date_to:
            p_stats.error(f"--from {args.date_from} is after --to {args.date_to}")
        _print_filtered_stats(args.tag, args.date_from, args.date_to)
    elif args.cmd == "stats":
        stats = get_stats()
        perf = stats.get("performance", {})

        print("\n=== Market Structure Notes — Stats (v0.3 analytics) ===\n")

        # High level counts
        print(f"Total notes:      {stats['total_notes']}")
        print(f"By status:        {stats['by_status']}")
        print(f"Paper notes:      {stats.get('paper_notes', 0)}")
        print(f"Closed notes:     {stats['closed_notes']}")
        print(f"By symbol:        {stats['by_symbol']}")
        print(f"By template:      {stats['by_template']}\n")

        # Overall performance
        if stats['closed_notes'] > 0:
            def _perf_line(p):
                exp = p.get("expectancy")
                exp_str = f" | exp {exp:+.2f}R" if exp is not None else ""
                rr_str = f" | planned RR {p['avg_rr']}" if p.get("avg_rr") is not None else ""
                return f"{p['win_rate']:>5.1f}% win{exp_str}{rr_str}"

            print("--- Closed Trade Performance ---")
            print(f"Wins / Losses / BE:  {perf['wins']} / {perf['losses']} / {perf['breakevens']}")
            print(f"Win rate:            {perf['win_rate']}%")
            if perf.get("expectancy") is not None:
                print(f"Expectancy:          {perf['expectancy']:+.2f}R per trade  "
                      f"(over {perf.get('realized_count', 0)} trades with realized R)")
                if perf.get("avg_win_r") is not None:
                    print(f"Avg win:             {perf['avg_win_r']:+.2f}R")
                if perf.get("avg_loss_r") is not None:
                    print(f"Avg loss:            {perf['avg_loss_r']:+.2f}R")
            else:
                print("Expectancy:          n/a  (add direction/entry/stop/exit to derive realized R)")
            if perf.get("avg_rr") is not None:
                print(f"Avg planned R:R:     {perf['avg_rr']}")
            print()

            # By template performance
            if perf.get("by_template"):
                print("--- Performance by Template ---")
                for tpl, p in sorted(perf["by_template"].items(), key=lambda x: -x[1]["closed"]):
                    print(f"  {tpl:<18} {p['closed']:>2} closed  |  {_perf_line(p)}")
                print()

            # By symbol performance
            if perf.get("by_symbol"):
                print("--- Performance by Symbol ---")
                for sym, p in sorted(perf["by_symbol"].items(), key=lambda x: -x[1]["closed"]):
                    print(f"  {sym:<6} {p['closed']:>2} closed  |  {_perf_line(p)}")
                print()

            # === v0.2 advanced review analytics ===
            review = stats.get("review", {})
            streaks = review.get("streaks", {})
            best = review.get("best_templates", [])

            print("--- Review Analytics ---")
            print(f"Longest win streak:  {streaks.get('longest_win', 0)}")
            print(f"Longest loss streak: {streaks.get('longest_loss', 0)}")
            curr = streaks.get("current", 0)
            curr_str = f"+{curr}" if curr > 0 else str(curr)
            print(f"Current streak:      {curr_str}  (positive = win streak)")
            print()

            if best:
                print("--- Best Performing Templates (by expectancy, min 2 trades with realized R) ---")
                for b in best:
                    print(f"  {b['template']:<18} {b['trades_scored']:>2} scored  |  "
                          f"{b['win_rate']:>5.1f}% win  |  exp {b['expectancy']:+.2f}R")
                print()
        else:
            print("No closed trades yet. Mark some notes as 'closed' with P&L to see performance analytics.\n")
    elif args.cmd == "status":
        meta = set_status(args.note_id, args.new_status)
        print(f"Updated {args.note_id} → status={meta['status']}")
    elif args.cmd == "pnl":
        meta = update_pnl(
            args.note_id,
            direction=args.direction,
            entry=args.entry,
            stop=args.stop,
            target=args.target,
            exit=args.exit,
            rr=args.rr,
            realized_r=args.realized_r,
            result=args.result,
            recalculate_r=args.recalculate_r,
        )
        print(f"Updated P&L for {args.note_id}: {meta['pnl']}")
    elif args.cmd == "tag":
        meta = add_tag(args.note_id, args.tag)
        print(f"Added tag '{args.tag}' to {args.note_id}. Tags: {meta['tags']}")
    elif args.cmd == "edit":
        edit_note_cli(args.note_id)
    elif args.cmd == "import":
        import_notes(args.from_dir)
    elif args.cmd == "serve":
        serve(args.port, args.host)


if __name__ == "__main__":
    main()
