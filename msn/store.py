#!/usr/bin/env python3
"""
Market Structure Notes - Metadata Store (v0.1)

Simple, local JSON-based metadata layer.
Notes themselves remain as .md files. This store only holds structured data:
status, P&L, tags, etc.

Design goals:
- Backward compatible with existing notes
- No external dependencies
- Simple and auditable
"""

import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).parent.parent
NOTES_DIR = ROOT / "notes"
STORE_FILE = NOTES_DIR / ".msn.json"


def ensure_notes_dir():
    NOTES_DIR.mkdir(exist_ok=True)


def _note_file_in_dir(path: Path) -> bool:
    """True when a notes/ entry is a markdown file whose target stays in notes/.

    ``resolve()`` follows symlinks, so a link to a file outside ``notes/`` is skipped
    instead of being read during migration.
    """
    if not path.name or path.name.startswith(".") or path.suffix != ".md":
        return False
    try:
        resolved = path.resolve()
    except OSError:
        return False
    return resolved.is_file() and resolved.parent == NOTES_DIR.resolve()


def _note_file_exists(note_id: str) -> bool:
    """True when ``notes/<note_id>.md`` is a real note file (see _note_file_in_dir)."""
    if not note_id or "/" in note_id or "\\" in note_id:
        return False
    return _note_file_in_dir(NOTES_DIR / f"{note_id}.md")


def _with_text_fields(meta: Dict[str, Any]) -> Dict[str, Any]:
    """A record whose symbol, timeframe and template read as text.

    Older versions of `msn import` stored a symbol such as 700 as a number. The
    stored record is left as it is; only the copy handed to readers changes.
    """
    numbers = {
        key: str(meta[key]) for key in ("symbol", "timeframe", "template")
        if isinstance(meta.get(key), (int, float))
    }
    return {**meta, **numbers} if numbers else meta


def _live_notes(store: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Records whose Markdown note still exists.

    The Markdown file is what makes something a note. A record left behind by a
    deleted note (an "orphan") stays in .msn.json, untouched, so nothing is lost
    or rewritten, but it is never listed or counted.
    """
    return [_with_text_fields(meta) for note_id, meta in store["notes"].items() if _note_file_exists(note_id)]


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _default_pnl() -> Dict[str, Any]:
    return {
        "direction": None,   # long / short
        "entry": None,
        "stop": None,        # planned invalidation
        "target": None,      # planned target (optional)
        "exit": None,
        "rr": None,          # planned R:R (auto-derivable from entry/stop/target)
        "rr_source": None,   # derived / manual, or unknown for older values
        "realized_r": None,  # realized R multiple of the outcome
        "realized_r_source": None,
        "result": None,      # win / loss / breakeven
    }


def _default_meta(note_id: str, symbol: str = "", timeframe: str = "", template: str = "") -> Dict[str, Any]:
    return {
        "id": note_id,
        "status": "idea",
        "symbol": symbol.upper() if symbol else "",
        "timeframe": timeframe.upper() if timeframe else "",
        "template": template,
        "template_hash": "",   # v0.2 simple template versioning
        "pnl": _default_pnl(),
        "tags": [],
        "created_at": _now(),
        "updated_at": _now(),
        "closed_at": None,     # set when the trade is actually closed
    }


def _ensure_schema(meta: Dict[str, Any]) -> bool:
    """Idempotently backfill any missing keys (top-level + pnl) with None defaults.

    Never overwrites existing values, so old records keep their data. Returns True
    if anything was added (so callers can decide whether to persist).
    """
    changed = False
    defaults = _default_meta(meta.get("id", ""))
    for key, value in defaults.items():
        if key == "pnl":
            continue
        if key not in meta:
            meta[key] = value
            changed = True

    pnl = meta.setdefault("pnl", {})
    for key, value in _default_pnl().items():
        if key not in pnl:
            pnl[key] = value
            changed = True

    return changed


def _derive_r(pnl: Dict[str, Any]) -> None:
    """Keep calculated R values in sync with prices and preserve stored overrides."""
    direction = pnl.get("direction")
    entry = pnl.get("entry")
    stop = pnl.get("stop")
    exit_ = pnl.get("exit")
    target = pnl.get("target")

    def _num(x):
        if isinstance(x, int) or (isinstance(x, float) and math.isfinite(x)):
            return x
        return None

    entry, stop, exit_, target = _num(entry), _num(stop), _num(exit_), _num(target)
    risk = abs(entry - stop) if entry is not None and stop is not None else 0
    sign = 1 if direction == "long" else (-1 if direction == "short" else None)

    rr = round(abs(target - entry) / risk, 2) if risk and target is not None else None
    realized_r = (
        round(sign * (exit_ - entry) / risk, 2)
        if risk and exit_ is not None and sign is not None else None
    )

    for metric, calculated in (("rr", rr), ("realized_r", realized_r)):
        source = f"{metric}_source"
        if pnl.get(source) == "derived" or (pnl.get(metric) is None and calculated is not None):
            pnl[metric] = calculated
            pnl[source] = "derived"


def load_store() -> Dict[str, Any]:
    ensure_notes_dir()
    if not STORE_FILE.exists():
        return {"version": 1, "notes": {}}

    try:
        data = json.loads(STORE_FILE.read_text())
        if "version" not in data:
            data["version"] = 1
        if "notes" not in data:
            data["notes"] = {}
        return data
    except Exception:
        # Corrupt file — never silently discard. Back it up with a timestamp and
        # warn so the user can recover (or rebuild via `msn import`).
        backup = STORE_FILE.with_name(
            STORE_FILE.name + ".corrupt-" + datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        )
        try:
            STORE_FILE.rename(backup)
            print(
                f"WARNING: {STORE_FILE.name} was unreadable. Backed up to {backup.name}. "
                f"Starting a fresh store (rebuild with `msn import --from <dir>`)."
            )
        except Exception:
            print(f"WARNING: {STORE_FILE.name} was unreadable and could not be backed up.")
        return {"version": 1, "notes": {}}


def save_store(data: Dict[str, Any]) -> None:
    ensure_notes_dir()
    STORE_FILE.write_text(json.dumps(data, indent=2))


def _migrate_existing_notes(store: Dict[str, Any]) -> int:
    """Auto-create minimal metadata for any .md files that don't have records yet,
    and backfill the schema on existing records (idempotent)."""
    migrated = 0

    # Backfill schema on existing records so old notes gain new fields safely.
    schema_changed = False
    for meta in store["notes"].values():
        if _ensure_schema(meta):
            schema_changed = True

    for md_file in NOTES_DIR.glob("*.md"):
        if not _note_file_in_dir(md_file):
            continue
        note_id = md_file.stem
        if note_id in store["notes"]:
            continue

        # Try to extract basic info from the markdown content
        content = md_file.read_text()
        lines = content.splitlines()
        symbol = ""
        timeframe = ""
        template = ""

        # Detect template from title (first heading)
        first_line = lines[0].lower() if lines else ""
        if "wyckoff" in first_line:
            template = "wyckoff"
        elif "smc" in first_line or "ict" in first_line:
            template = "smc"
        elif "price action" in first_line:
            template = "price-action"
        elif "volume" in first_line:
            template = "volume-profile"
        elif "macro" in first_line:
            template = "macro"
        elif "session" in first_line:
            template = "session"
        else:
            template = "minimal"

        # Very simple extraction for symbol/timeframe
        for line in lines:
            if line.lower().startswith("symbol:"):
                symbol = line.split(":", 1)[1].strip()
            if line.lower().startswith("timeframe:"):
                timeframe = line.split(":", 1)[1].strip()

        meta = _default_meta(note_id, symbol, timeframe, template)
        store["notes"][note_id] = meta
        migrated += 1

    if migrated > 0 or schema_changed:
        save_store(store)
    return migrated


def get_note_meta(note_id: str) -> Optional[Dict[str, Any]]:
    store = load_store()
    _migrate_existing_notes(store)
    return store["notes"].get(note_id)


def peek_note_meta(note_id: str) -> Dict[str, Any]:
    """One note's stored record, strictly read-only; {} when missing or unreadable.

    Unlike get_note_meta(), this never migrates, backfills, creates or backs up the
    store, so the file keeps its exact bytes and timestamps.
    """
    try:
        meta = json.loads(STORE_FILE.read_text())["notes"][note_id]
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    return meta if isinstance(meta, dict) else {}


def set_note_meta(note_id: str, **updates) -> Dict[str, Any]:
    store = load_store()
    _migrate_existing_notes(store)

    if note_id not in store["notes"]:
        # Create minimal record
        store["notes"][note_id] = _default_meta(note_id)

    meta = store["notes"][note_id]
    _ensure_schema(meta)
    for key, value in updates.items():
        if key == "pnl" and isinstance(value, dict):
            meta["pnl"].update(value)
            for metric in ("rr", "realized_r"):
                if metric in value:
                    meta["pnl"][f"{metric}_source"] = "derived" if value[metric] is None else "manual"
        else:
            # Allow new keys (template_hash, future fields, etc.) without schema changes every time
            meta[key] = value

    _derive_r(meta["pnl"])
    meta["updated_at"] = _now()
    save_store(store)
    return meta


def delete_note_meta(note_id: str) -> bool:
    """Drop one note's own record (used when its Markdown file is deleted).

    Touches no other record. Returns True when a record was removed.
    """
    store = load_store()
    if store["notes"].pop(note_id, None) is None:
        return False
    save_store(store)
    return True


def start_note_meta(note_id: str, **updates) -> Dict[str, Any]:
    """Record a brand-new note, discarding any stale record under the same id.

    A deleted note can leave its record behind; a new note must not inherit its
    old status, P&L or tags. Only call this for a note file that was just created.
    """
    store = load_store()
    if store["notes"].pop(note_id, None) is not None:
        save_store(store)
    return set_note_meta(note_id, **updates)


def list_notes_meta(
    status: Optional[str] = None,
    symbol: Optional[str] = None,
    template: Optional[str] = None,
    tag: Optional[str] = None,
) -> List[Dict[str, Any]]:
    store = load_store()
    _migrate_existing_notes(store)

    results = []
    for meta in _live_notes(store):
        if status and meta.get("status") != status:
            continue
        if symbol and meta.get("symbol", "").upper() != symbol.upper():
            continue
        if template and meta.get("template") != template:
            continue
        if tag and tag not in meta.get("tags", []):
            continue
        results.append(meta)

    # Sort by updated_at desc
    results.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return results


def _utc_date(value: Any) -> Optional[date]:
    """UTC calendar date of a stored timestamp, or None when missing or unreadable.

    The store writes UTC, so a timestamp without an offset is read as UTC.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"   # Python 3.10 cannot parse "Z"
    try:
        stamp = datetime.fromisoformat(text)
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    return stamp.date()


def _filter_closed(
    notes: List[Dict[str, Any]],
    tag: Optional[str],
    date_from: Optional[date],
    date_to: Optional[date],
):
    """Closed notes matching the filters, plus the ids that could not be dated.

    A tag matches one stored tag exactly (case-sensitive). Date bounds are
    inclusive UTC calendar days of ``closed_at``. With a date bound, a closed
    note without a readable ``closed_at`` is left out and its id reported.
    """
    matched: List[Dict[str, Any]] = []
    undated: List[str] = []
    for n in notes:
        if n.get("status") != "closed":
            continue
        tags = n.get("tags")
        if not isinstance(tags, list):
            # Imported `tags: x` frontmatter is stored as a scalar. Treat it as
            # one whole tag, so "breakout" does not match "breakout-retest".
            tags = [] if tags is None else [str(tags)]
        if tag is not None and tag not in tags:
            continue
        if date_from is not None or date_to is not None:
            closed_on = _utc_date(n.get("closed_at"))
            if closed_on is None:
                undated.append(n.get("id", ""))
                continue
            if date_from is not None and closed_on < date_from:
                continue
            if date_to is not None and closed_on > date_to:
                continue
        matched.append(n)
    return matched, sorted(undated)


def get_stats(
    tag: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Rich analytics for review (v0.2 direction).

    Returns:
    - counts by status/symbol/template
    - closed trade performance (overall + broken down by template and by symbol)
    - average R:R on closed trades (where R:R was recorded)

    Passing any filter limits everything to matching closed notes (see
    ``_filter_closed``) and adds ``undated_closed`` to the result.
    """
    store = load_store()
    _migrate_existing_notes(store)

    notes = _live_notes(store)
    filtered = any(f is not None for f in (tag, date_from, date_to))
    if filtered:
        notes, undated_closed = _filter_closed(notes, tag, date_from, date_to)
    total = len(notes)

    by_status: Dict[str, int] = {}
    by_symbol: Dict[str, int] = {}
    by_template: Dict[str, int] = {}

    closed_notes = 0
    paper_notes = 0

    # Overall closed performance
    wins = 0
    losses = 0
    breakevens = 0
    rr_values: List[float] = []           # planned R:R
    realized_values: List[float] = []     # realized R (the honest metric)
    win_r_values: List[float] = []
    loss_r_values: List[float] = []

    # Per-template performance (only closed)
    template_perf: Dict[str, Dict[str, Any]] = {}
    # Per-symbol performance (only closed)
    symbol_perf: Dict[str, Dict[str, Any]] = {}

    for n in notes:
        s = n.get("status", "idea")
        by_status[s] = by_status.get(s, 0) + 1

        if s == "paper":
            paper_notes += 1

        sym = n.get("symbol", "").upper()
        if sym:
            by_symbol[sym] = by_symbol.get(sym, 0) + 1

        tpl = n.get("template", "") or "unknown"
        if tpl:
            by_template[tpl] = by_template.get(tpl, 0) + 1

        # Only analyze closed trades for performance
        if s == "closed":
            closed_notes += 1
            pnl = n.get("pnl", {}) or {}
            result = pnl.get("result")
            rr = pnl.get("rr")
            realized = pnl.get("realized_r")

            if result == "win":
                wins += 1
            elif result == "loss":
                losses += 1
            elif result == "breakeven":
                breakevens += 1

            if isinstance(rr, (int, float)):
                rr_values.append(float(rr))
            if isinstance(realized, (int, float)):
                realized_values.append(float(realized))
                if result == "win":
                    win_r_values.append(float(realized))
                elif result == "loss":
                    loss_r_values.append(float(realized))

            def _accum(d: Dict[str, Dict[str, Any]], k: str):
                if k not in d:
                    d[k] = {"closed": 0, "wins": 0, "losses": 0, "breakevens": 0, "rrs": [], "realized": []}
                p = d[k]
                p["closed"] += 1
                if result == "win":
                    p["wins"] += 1
                elif result == "loss":
                    p["losses"] += 1
                elif result == "breakeven":
                    p["breakevens"] += 1
                if isinstance(rr, (int, float)):
                    p["rrs"].append(float(rr))
                if isinstance(realized, (int, float)):
                    p["realized"].append(float(realized))

            _accum(template_perf, tpl)
            if sym:
                _accum(symbol_perf, sym)

    def _mean(xs: List[float]) -> Optional[float]:
        return round(sum(xs) / len(xs), 2) if xs else None

    # Calculate overall metrics
    total_closed_with_result = wins + losses + breakevens
    overall_win_rate = round((wins / total_closed_with_result * 100), 1) if total_closed_with_result > 0 else 0.0
    avg_rr = _mean(rr_values)              # average *planned* R:R (kept for reference)
    expectancy = _mean(realized_values)   # average *realized* R per trade — the edge
    avg_win_r = _mean(win_r_values)
    avg_loss_r = _mean(loss_r_values)

    # Post-process template and symbol performance
    def _finalize_perf(d: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        for key, p in d.items():
            # Same denominator as the overall rate: trades with a recorded result.
            with_result = p["wins"] + p["losses"] + p["breakevens"]
            p["win_rate"] = round((p["wins"] / with_result * 100), 1) if with_result > 0 else 0.0
            p["avg_rr"] = _mean(p["rrs"])
            p["expectancy"] = _mean(p["realized"])
            p["realized_count"] = len(p["realized"])
            p.pop("rrs", None)       # clean up raw lists
            p.pop("realized", None)
        return d

    template_perf = _finalize_perf(template_perf)
    symbol_perf = _finalize_perf(symbol_perf)

    # === v0.2 advanced review analytics ===
    # Collect closed trades with result in chronological order for streaks + best setups
    closed_trades = []
    for n in notes:
        if n.get("status") == "closed":
            pnl = n.get("pnl", {}) or {}
            result = pnl.get("result")
            if result in ("win", "loss", "breakeven"):
                closed_trades.append({
                    "id": n.get("id"),
                    # Order by when the trade actually closed; fall back to last edit.
                    # str(): an imported bare number would not sort against text.
                    "closed_at": str(n.get("closed_at") or n.get("updated_at") or ""),
                    "symbol": n.get("symbol", ""),
                    "template": n.get("template", "") or "unknown",
                    "result": result,
                    "rr": pnl.get("rr"),
                })

    # Sort chronologically (oldest first) for streak calculation
    closed_trades.sort(key=lambda x: x.get("closed_at", ""))

    # Compute streaks
    longest_win = 0
    longest_loss = 0
    current_streak = 0
    current_type = None

    for t in closed_trades:
        if t["result"] == "win":
            if current_type == "win":
                current_streak += 1
            else:
                current_streak = 1
                current_type = "win"
            longest_win = max(longest_win, current_streak)
        elif t["result"] == "loss":
            if current_type == "loss":
                current_streak += 1
            else:
                current_streak = 1
                current_type = "loss"
            longest_loss = max(longest_loss, current_streak)
        else:  # breakeven breaks streaks
            current_streak = 0
            current_type = None

    # Current streak is the last run (positive for win, negative for loss)
    current_streak_value = current_streak if current_type == "win" else (-current_streak if current_type == "loss" else 0)

    # Best performing templates, ranked by expectancy (avg realized R per trade).
    # Require at least 2 trades with a realized R so the ranking means something.
    best_templates = []
    for tpl, p in template_perf.items():
        if p.get("realized_count", 0) >= 2 and p.get("expectancy") is not None:
            best_templates.append({
                "template": tpl,
                "closed": p["closed"],
                "trades_scored": p["realized_count"],
                "win_rate": p["win_rate"],
                "avg_rr": p["avg_rr"],
                "expectancy": p["expectancy"],
            })
    best_templates.sort(key=lambda x: -x["expectancy"])

    stats = {
        "total_notes": total,
        "by_status": by_status,
        "by_symbol": by_symbol,
        "by_template": by_template,
        "paper_notes": paper_notes,
        "closed_notes": closed_notes,
        "performance": {
            "wins": wins,
            "losses": losses,
            "breakevens": breakevens,
            "win_rate": overall_win_rate,
            "avg_rr": avg_rr,
            "expectancy": expectancy,
            "avg_win_r": avg_win_r,
            "avg_loss_r": avg_loss_r,
            "realized_count": len(realized_values),
            "by_template": template_perf,
            "by_symbol": symbol_perf,
        },
        "review": {
            "streaks": {
                "longest_win": longest_win,
                "longest_loss": longest_loss,
                "current": current_streak_value,
            },
            "best_templates": best_templates[:5],  # top 5
        },
    }
    if filtered:
        stats["undated_closed"] = undated_closed
    return stats


def update_pnl(
    note_id: str,
    entry: Any = None,
    exit: Any = None,
    rr: Any = None,
    result: Optional[str] = None,
    direction: Optional[str] = None,
    stop: Any = None,
    target: Any = None,
    realized_r: Any = None,
    recalculate_r: bool = False,
) -> Dict[str, Any]:
    updates: Dict[str, Any] = {"rr": None, "realized_r": None} if recalculate_r else {}
    if direction is not None:
        updates["direction"] = direction
    if entry is not None:
        updates["entry"] = entry
    if stop is not None:
        updates["stop"] = stop
    if target is not None:
        updates["target"] = target
    if exit is not None:
        updates["exit"] = exit
    if rr is not None:
        updates["rr"] = rr
    if realized_r is not None:
        updates["realized_r"] = realized_r
    if result is not None:
        updates["result"] = result

    return set_note_meta(note_id, pnl=updates)


def set_status(note_id: str, status: str) -> Dict[str, Any]:
    valid = {"idea", "paper", "closed"}
    if status not in valid:
        raise ValueError(f"Invalid status. Must be one of: {valid}")

    updates: Dict[str, Any] = {"status": status}
    # Stamp the actual close time once, so streak ordering reflects when the trade
    # closed rather than when the note was last edited.
    if status == "closed":
        existing = get_note_meta(note_id)
        if not existing or not existing.get("closed_at"):
            updates["closed_at"] = _now()
    return set_note_meta(note_id, **updates)


def add_tag(note_id: str, tag: str) -> Dict[str, Any]:
    store = load_store()
    _migrate_existing_notes(store)
    meta = store["notes"].get(note_id)
    if not meta:
        meta = _default_meta(note_id)
        store["notes"][note_id] = meta

    if tag not in meta["tags"]:
        meta["tags"].append(tag)
    meta["updated_at"] = _now()
    save_store(store)
    return meta


# Convenience: get all note ids that have .md files
def get_all_note_ids() -> List[str]:
    ensure_notes_dir()
    return sorted(
        [p.stem for p in NOTES_DIR.glob("*.md") if _note_file_in_dir(p)],
        reverse=True,
    )
