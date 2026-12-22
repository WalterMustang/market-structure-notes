"""Build a redacted Markdown copy of one note for sharing. Pure stdlib, no I/O.

The copy is a new document: metadata comes only from the allowlists below, and the
note's own text is carried over after removing hidden or clearly sensitive parts.
This is a starting point for a human review, not a guarantee. It cannot recognise
private details written as ordinary prose.
"""

import math
import re
from collections import Counter
from html import unescape
from typing import Any, Dict, List, Tuple

SHARE_FILENAME = "shared-note.md"

# --- Metadata allowlist. Anything not named here is never copied. ---
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,31}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CHOICES = {
    "status": {"idea", "paper", "closed"},
    "direction": {"long", "short"},
    "result": {"win", "loss", "breakeven"},
}
_NUMBERS = (("entry", "Entry"), ("stop", "Stop"), ("target", "Target"), ("exit", "Exit"),
            ("rr", "Planned R:R"), ("realized_r", "Realized R"))

# --- Hidden or active content in the note text ---
_COMMENTS = (
    re.compile(r"<!--.*?(?:-->|\Z)", re.S),                  # HTML (unclosed runs to the end)
    re.compile(r"%%.*?%%", re.S),                            # Obsidian
    re.compile(r"^ {0,3}\[[^\]\n]*\]:[ \t]*(?:#|<>)(?:[ \t].*)?$", re.M),   # [//]: # (text)
)
_HTML = (
    re.compile(r"<(script|style|template|iframe|object|svg)\b.*?(?:</\1\s*>|\Z)", re.S | re.I),
    re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>])[^<>]*>"),   # not <https://...>
)
_LINK_TARGET = re.compile(r"(\]\(\s*<?|^ {0,3}\[[^\]\n]*\]:[ \t]*<?|<(?=[A-Za-z][\w+.-]*:))([^\s)>]+)", re.M)
_SAFE_SCHEMES = {"http", "https", "mailto"}
_WIKI_LINK = re.compile(r"!?\[\[[^\]\n]{0,200}\]\]")
_NOTE_ID = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9_.]+-[A-Za-z0-9_]+(?:\.md\b)?")
# Runs to a delimiter, not a space: "C:\Users\Jane Doe\x.png" must not leave "Doe".
_LOCAL_PATH = re.compile(r"(?:file://|(?<![\w.])(?:~|/Users|/home)/|\b[A-Za-z]:\\)[^\n)>\"'\]|,;]*", re.I)

# --- Labels that mark a line, table or section as account, size or money detail ---
_SENSITIVE_WORDS = {
    "account", "accounts", "acct", "wallet", "wallets", "broker", "brokerage", "leverage",
    "portfolio", "bankroll", "lot", "lots", "quantity", "qty", "notional", "pnl",
    "username", "login", "email", "phone", "password", "passphrase", "iban",
}
_SENSITIVE_PHRASE = re.compile(
    r"\b(?:position|trade|order) siz(?:e|es|ing)\b"
    r"|\b(?:client|customer|user|member|order|trade|ticket|position|transaction|tx) "
    r"(?:id|ids|no|number|ref|reference)\b"
    r"|\bapi (?:key|secret|token)\b|\bnet (?:worth|liq)\b"
    r"|\brisk (?:amount|percent|pct|per trade|usd|capital)\b|\bamount risked\b"
)
_SENSITIVE_ALONE = re.compile(   # ordinary market words unless they are the whole label
    r"(?:(?:my|current|starting|ending|opening|closing|total|available|cash|free|trading|initial) )*"
    r"(?:size|sizing|position|balance|balances|cash|equity|margin|margin used|capital|shares|units|"
    r"contracts|exchange|amount|profit|deposit|deposits|withdrawal|withdrawals|name|secret)"
    r"(?: (?:usd|usdt|usdc|eur|gbp|btc|eth))?"
)
_LINE_PREFIX = re.compile(r"^[\s>]*(?:(?:[-*+]|[0-9]+[.)])\s+)?(?:\[[ xX]\]\s+)?")
_LIST_ITEM = re.compile(r"^[\s>]*(?:[-*+]|[0-9]+[.)])\s")
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*))?$")
_HEADER_LINE = re.compile(r"^([^\s:#>*|+-][^:\n]{0,40}):(?:\s+(.*))?$")


def _is_sensitive(label: str) -> bool:
    if len(label) > 200:   # prose, not a label
        return False
    label = re.sub(r"\([^)]*\)", " ", label)
    label = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", label).lower()       # accountId
    label = re.sub(r"\bp\s*[&/]\s*l\b", "pnl", label)
    words = re.findall(r"[^\W_]+", label)
    if not words or len(words) > 6:
        return False
    text = " ".join(words)
    return (not _SENSITIVE_WORDS.isdisjoint(words)
            or _SENSITIVE_PHRASE.search(text) is not None
            or _SENSITIVE_ALONE.fullmatch(text) is not None)


def _labels(line: str) -> List[Tuple[str, str]]:
    """``label: value`` pairs on a line, including several separated by , ; or |."""
    pairs = []
    for part in re.split(r"[,;|]", _LINE_PREFIX.sub("", line)):
        label, sep, value = re.sub(r"[*`]", "", part).replace("：", ":").replace("=", ":").partition(":")
        if sep:
            pairs.append((label, value.strip()))
    return pairs


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def _drop_sensitive(lines: List[str], removed: Counter) -> List[str]:
    out: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]

        heading = _HEADING.match(line)
        if heading:
            if _is_sensitive((heading.group(2) or "").partition(":")[0]):
                removed["sensitive"] += 1
                i += 1
                while i < len(lines):
                    nested = _HEADING.match(lines[i])
                    if nested and len(nested.group(1)) <= len(heading.group(1)):
                        break
                    i += 1
                continue
            out.append(line)
            i += 1
            continue

        if line.lstrip().startswith("|"):
            # Dropping one row or cell could leave its values behind, so drop the table.
            end = i
            while end < len(lines) and lines[end].lstrip().startswith("|"):
                end += 1
            table = lines[i:end]
            cells = [re.sub(r"[*`]", "", c) for row in table for c in row.split("|")]
            if any(_is_sensitive(c.partition(":")[0]) for c in cells):
                removed["sensitive"] += 1
            else:
                out.extend(table)
            i = end
            continue

        pairs = _labels(line)
        if not any(_is_sensitive(label) for label, _ in pairs):
            out.append(line)
            i += 1
            continue

        removed["sensitive"] += 1
        i += 1
        # The value may sit below its label: indented, or directly under a bare "Label:".
        bare = not pairs[-1][1] and not _LIST_ITEM.match(line)
        while i < len(lines):
            following = lines[i]
            if not following:   # blank lines are already single
                after = lines[i + 1] if i + 1 < len(lines) else ""
                if _indent(after) <= _indent(line):
                    break
                bare = False
            elif _indent(following) <= _indent(line) and (
                    not bare or _HEADING.match(following) or _labels(following)):
                break
            i += 1
    return out


def _clean_text(text: str, removed: Counter) -> str:
    """Remove comments, raw HTML, unsafe link targets, note IDs and local paths."""
    # Repeat until stable: removing one piece can join its neighbours into another.
    # Real notes settle in a pass or two; if one never does, keep none of its text.
    for _ in range(20):
        before = text
        for kind, patterns in (("comments", _COMMENTS), ("html", _HTML)):
            for pattern in patterns:
                text, n = pattern.subn("", text)
                removed[kind] += n
        if text == before:
            break
    else:
        return ""

    def note_or_path(pattern, label, kind):
        nonlocal text
        text, n = pattern.subn(label, text)
        removed[kind] += n

    note_or_path(_WIKI_LINK, "[linked note]", "ids")
    note_or_path(_NOTE_ID, "[note ID removed]", "ids")
    note_or_path(_LOCAL_PATH, "[path removed]", "paths")

    def link(match):
        target = re.sub(r"[\x00-\x20\\]", "", unescape(match.group(2)))
        scheme = re.match(r"([A-Za-z][A-Za-z0-9+.-]*):", target)
        if scheme and scheme.group(1).lower() not in _SAFE_SCHEMES:
            removed["links"] += 1
            return match.group(1) + "#link-removed"
        return match.group(0)

    return _LINK_TARGET.sub(link, text)


def _metadata_lines(header: Dict[str, str], meta: Dict[str, Any]) -> List[str]:
    def token(name):
        for value in (header.get(name), meta.get(name)):
            if isinstance(value, str) and _TOKEN.fullmatch(value.strip()):
                return value.strip()
        return None

    pnl = meta.get("pnl")
    pnl = pnl if isinstance(pnl, dict) else {}
    lines = []
    date = header.get("date", "")
    if _DATE.fullmatch(date):
        lines.append(f"Date: {date}")
    for name in ("symbol", "timeframe"):
        if token(name):
            lines.append(f"{name.capitalize()}: {token(name)}")
    for name, source in (("status", meta), ("direction", pnl), ("result", pnl)):
        value = source.get(name)
        if isinstance(value, str) and value in _CHOICES[name]:
            lines.append(f"{name.capitalize()}: {value}")
    for name, label in _NUMBERS:
        value = pnl.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            lines.append(f"{label}: {value}")
    return lines


def build_share_copy(text: str, meta: Dict[str, Any], note_id: str) -> Tuple[str, Dict[str, int]]:
    """Return ``(markdown, removed)`` for one note. Never modifies its inputs.

    ``removed`` counts what was left out of the note's text, by kind, so the reviewer
    can be told. It holds no removed content.
    """
    removed: Counter = Counter()
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)

    front = re.match(r"\s*(---|\+\+\+)[ \t]*\n(?:.*?\n)??(?:\1|\.\.\.)[ \t]*(?:\n|\Z)", text, re.S)
    if front:
        text = text[front.end():]
        removed["frontmatter"] += 1

    if "-" in note_id:   # a hand-named file; a one-word name could be an ordinary word
        text, n = re.subn(rf"(?<!\w){re.escape(note_id)}(?:\.md)?(?!\w)", "[note ID removed]", text, flags=re.I)
        removed["ids"] += n
    lines: List[str] = []
    for line in _clean_text(text, removed).split("\n"):
        if line.strip() or (lines and lines[-1]):   # no leading or repeated blank lines
            lines.append(line if line.strip() else "")

    i = 0
    title = "# Shared note"
    if lines and _HEADING.match(lines[0]) and lines[0].lstrip().startswith("# "):
        first = lines[0].strip()
        if _is_sensitive(first[2:].partition(":")[0]):
            removed["sensitive"] += 1
        elif first != "#":
            title = first
        i = 1
    if i < len(lines) and not lines[i]:
        i += 1

    # The note's own "Key: value" block: read the supported keys, copy none of it.
    header: Dict[str, str] = {}
    while i < len(lines):
        match = _HEADER_LINE.match(lines[i])
        if not match and not (header and lines[i][:1] in (" ", "\t")):
            break
        i += 1
        if match:
            key = match.group(1).strip().lower()
            header.setdefault(key, (match.group(2) or "").strip())
            if key not in ("date", "symbol", "timeframe"):
                removed["metadata"] += 1

    body = "\n".join(_drop_sensitive(lines[i:], removed))
    parts = [title, "\n".join(_metadata_lines(header, meta)), body.strip("\n")]
    document = "\n\n".join(p for p in parts if p.strip())
    document = re.sub(r"\n{3,}", "\n\n", document) + "\n"
    return document, {kind: n for kind, n in removed.items() if n}
