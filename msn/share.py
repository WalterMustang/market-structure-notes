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
from typing import Any, Dict, List, Optional, Set, Tuple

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
# "[label]:" at the start of a line, including inside nested quotes and list items.
_DEFINITION = r"^(?:[ \t>]|(?:[-*+]|[0-9]+[.)])[ \t])*\[(?:\\.|[^\]\\\n])*\]:"
_COMMENTS = (
    re.compile(r"<!--.*?(?:-->|\Z)", re.S),                  # HTML (unclosed runs to the end)
    re.compile(r"%%.*?%%", re.S),                            # Obsidian
    re.compile(_DEFINITION + r"[ \t]*(?:#|<>)(?:[ \t].*)?$", re.M),   # [//]: # (text)
)
_HTML = (
    re.compile(r"<(script|style|template|iframe|object|svg)\b.*?(?:</\1\s*>|\Z)", re.S | re.I),
    # Any tag, known or not, but neither <https://...> nor a comparison such as
    # "<VAH and RSI >50": two or more bare words and no "=" carry no attribute value.
    re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>])(?!(?:[ \t]+[^\s<>=/]+){2,}[ \t]*>)[^<>]*>"),
    re.compile(r"<(?:\?|![A-Za-z\[])[^<>]*>"),                # <?...?>, <!X ...>, <![CDATA[...]]>
)
# Openers the patterns above cannot pair up, such as <img alt="a<b" onerror=...>. They are
# escaped, so they show as text instead of being live or hidden.
_LEFTOVER_TAG = re.compile(
    r"<(?=\?|![A-Za-z\[]|/?[A-Za-z](?:[^\s/>]{0,100}\s|[^\s/>:]{0,100}/)[^>]{0,1000}=)")
_LINK_TARGET = re.compile(r"(\]\(\s*<?|" + _DEFINITION + r"[ \t]*(?:\n[ \t>]*)?<?|<(?=[A-Za-z][\w+.-]*:))([^\s)>]+)", re.M)
_SAFE_SCHEMES = {"http", "https", "mailto"}
_WIKI_LINK = re.compile(r"!?\[\[[^\]\n]{0,200}\]\]")
_NOTE_ID = re.compile(r"\b[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9_.]+-[A-Za-z0-9_]+(?:\.md\b)?")
# Runs to a delimiter, not a space: "C:\Users\Jane Doe\x.png" must not leave "Doe". A comma or
# apostrophe inside a folder name ("Doe, Jane\", "O'Brien/") does not end it either.
_LOCAL_PATH = re.compile(
    r"(?:file://|(?<![\w.])(?:~|/Users|/home|/root|/Volumes|/media|/mnt|/run/media|/private|/var/home)/"
    r"|\b[A-Za-z]:(?:\\|/(?!/))|(?<![\w\\])\\\\[\w.-]+\\)(?:[^\n)>\"'\]|,;]|[,'] ?[\w.-]{1,40}(?: [\w.-]{1,40})?[\\/])*", re.I)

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
    r"|\bapi (?:key|secret|token)\b|\bnet (?:worth|liq|liquidation|liquidity|profit|loss)\b"
    r"|\b(?:un)?realized (?:profit|loss|gain)\b|\bbuying power\b|\bcapital at risk\b"
    r"|\b(?:position|trade|order) value\b|\bnumber of (?:contracts|shares|units)\b"
    r"|\brisk (?:amount|percent|pct|per trade|usd|capital)\b|\bamount risked\b"
)
_SENSITIVE_ALONE = re.compile(   # ordinary market words unless they are the whole label
    r"(?:(?:my|current|starting|ending|opening|closing|total|available|cash|free|trading|initial) )*"
    r"(?:size|sizing|position|balance|balances|cash|equity|margin|margin used|capital|shares|units|"
    r"contracts|exchange|amount|profit|deposit|deposits|withdrawal|withdrawals|name|secret)"
    r"(?: (?:usd|usdt|usdc|eur|gbp|btc|eth))?"
)
_DASH_LABEL = re.compile(r"([^:=]{1,60}?)\s+[-–—]+\s+(\S.*)")   # "Account - 42"
_DASH_EXTRA = {"my", "id", "name", "number", "no"}
# Kept from a line that is otherwise removed: known trade fields with a plain value that
# ends the segment. Anything less clear goes with the rest of the line.
_TRADE_PAIR = re.compile(
    r"(?:^|(?<=[,;|])\s*|(?<=[0-9])\s+|(?<=\blong)\s+|(?<=\bshort)\s+)"
    r"((?:entry|stop|target|exit|planned rr|realized r|rr|tp[0-9]?|sl)\s*[:=]\s*"
    r"[0-9]+(?:[.,][0-9]+){0,6}(?:\s*(?:-|–|to)\s*[0-9]+(?:[.,][0-9]+){0,6})?r?"
    r"|direction\s*[:=]\s*(?:long|short))"
    r"(?=\s*(?:$|[,;|])|\s+[A-Za-z][\w&/]*(?: [\w&/]+){0,2}\s*[:=])", re.I)
# Not removed, only pointed out: these are often fine, and often not.
_LOOK_AGAIN = re.compile(
    # Minute timeframes such as "15m" are not amounts; flagging them would crowd out real ones.
    r"[$€£¥₿]\s?[0-9]|\b(?!(?:[1-5]|10|15|20|30|45)\s?m\b)[0-9][0-9.,]{0,30}\s?(?:k|m|usd|usdt|usdc|eur|gbp|btc|eth|dollars|euros|"
    r"lots?|contracts?|shares|units|coins)\b|\b(?:risked|risking|sized|deposited|withdrew)\b"
    r"|\b(?:my|our|his|her|their) (?:account|wallet|broker|balance|size|position|fund)\b"
    r"|[\w.+-]{1,64}@[\w-]{1,64}\.|(?<!\w)@\w{2,}|https?://|\bwww\.|!\[|\+[0-9][0-9 ()-]{7,}"
    r"|\b(?:0x[0-9a-f]{8,}|[A-Za-z0-9]{24,})\b", re.I)
_LINE_PREFIX = re.compile(r"^[\s>]*(?:(?:[-*+]|[0-9]+[.)])\s+)?(?:\[[ xX]\]\s+)?")
_LIST_ITEM = re.compile(r"^[\s>]*(?:[-*+]|[0-9]+[.)])\s")
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*))?$")
_QUOTE = re.compile(r"^\s*(?:>\s?)+")
_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)\s*$")   # makes the line above it a heading
_TABLE_RULE = re.compile(r"^\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_ADDRESS = re.compile(r"^[\s>]*[a-z][a-z0-9+.-]*:(?://|\S{20})", re.I)   # a URL or wallet URI, not a label
_FENCE = re.compile(r"^[\s>]*(?:(?:[-*+]|[0-9]+[.)])\s+)?(`{3,}|~{3,})(.*)$")
_HEADER_LINE = re.compile(   # the space may be missing only after a supported key
    r"^([^\s:#>*|+-][^:\n]{0,40}):(?:\s+|$|(?<=^date:)|(?<=^symbol:)|(?<=^timeframe:))(.*)$", re.I)
_BOLD_LABEL = re.compile(r"\s*(\*\*|__)([^*_]+)\1\s*")   # "**Account**" alone on a line
_FRONTMATTER = re.compile(r"\s*(---|\+\+\+)[ \t]*\n(?:.*?\n)??(?:\1|\.\.\.)[ \t]*(?:\n|\Z)", re.S)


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
    """``label: value`` pairs on a line, including several on the same line."""
    pairs = []
    for part in re.split(r"[,;|]", _LINE_PREFIX.sub("", line)):
        part = re.sub(r"(?<=\w) ?#(?=\w)", ":", re.sub(r"[*`]", "", part))   # "Account #42"
        segments = part.replace("：", ":").replace("=", ":").split(":")
        for n, label in enumerate(segments[:-1]):
            value = segments[n + 1].strip()
            pairs.append((label, value))
            # A later label follows the previous value: "Entry: 100 Size: 2", "Stop 95. Size: 2".
            tail = label[-200:]
            pairs.append((re.split(r"[0-9]\S*\s+|[.!?]\s+", tail)[-1], value))
            if n and tail.split():
                pairs.append((tail.split()[-1], value))
    return pairs


def _dash_label(line: str) -> bool:
    """True for "Account - 42". Dashes are common in prose, so this is stricter than a colon."""
    match = _DASH_LABEL.match(re.sub(r"[*`]", "", _LINE_PREFIX.sub("", line)))
    if not match or not _is_sensitive(match.group(1)):
        return False
    words = re.findall(r"[^\W_]+", match.group(1).lower())
    if re.search(r"[0-9@]", match.group(2)):
        return len(words) <= 3
    return all(w in _SENSITIVE_WORDS or w in _DASH_EXTRA for w in words)


def _trade_pairs(line: str) -> Optional[str]:
    """The known trade fields of a line that is being removed, as a new line."""
    prefix = _LINE_PREFIX.match(line).group(0)
    kept = [m.group(1) for m in _TRADE_PAIR.finditer(re.sub(r"[*`]", "", line[len(prefix):]))]
    return prefix + ", ".join(kept) if kept else None


def lines_to_check(document: str, limit: int = 15) -> Tuple[List[Tuple[int, str]], int]:
    """Lines of the copy that mention money, sizes, links or contacts, and how many more.

    A prompt for the reviewer, not a complete list: names, for one, are not detected.
    """
    found = [(n, line.strip()) for n, line in enumerate(document.split("\n"), 1) if _LOOK_AGAIN.search(line)]
    return found[:limit], max(0, len(found) - limit)


def _heading(lines: List[str], i: int) -> Optional[Tuple[int, str, bool]]:
    """``(level, text, quoted)`` when a heading starts at line i, in # or underlined style."""
    quoted = lines[i].lstrip().startswith(">")
    line = _QUOTE.sub("", lines[i])
    match = _HEADING.match(line)
    if match:
        return len(match.group(1)), match.group(2) or "", quoted
    below = lines[i + 1] if i + 1 < len(lines) else ""
    if quoted != below.lstrip().startswith(">"):
        return None
    below = _QUOTE.sub("", below)
    if (not line.strip() or "|" in line or _LIST_ITEM.match(line) or _UNDERLINE.match(line)
            or line.partition(":")[2].strip() or not _UNDERLINE.match(below)):
        return None
    return (1 if "=" in below else 2), line, quoted


def _fences(lines: List[str]) -> Dict[int, int]:
    """Closed code fences: ``{first line: line after the last}``. An unclosed one is ignored."""
    fences: Dict[int, int] = {}
    start, mark = -1, ""
    for i, line in enumerate(lines):
        match = _FENCE.match(line)
        if not match:
            continue
        run, rest = match.groups()
        if start < 0:
            if run[0] == "~" or "`" not in rest:
                start, mark = i, run
        elif run[0] == mark[0] and len(run) >= len(mark) and not rest.strip():
            fences[start] = i + 1
            start = -1
    return fences


def _table_end(lines: List[str], i: int, fence_edges: Set[int]) -> int:
    """The line after the table starting at line i, or i when there is none."""
    def row(n):
        return _LINE_PREFIX.sub("", lines[n]) if n < len(lines) else ""

    ruled = "|" in row(i) and "|" in row(i + 1) and _TABLE_RULE.match(row(i + 1))
    end = i
    while end < len(lines) and (row(end).startswith("|") or (
            ruled and row(end).strip() and end not in fence_edges and not _heading(lines, end))):
        end += 1
    return end


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def _drop_sensitive(lines: List[str], removed: Counter) -> List[str]:
    out: List[str] = []
    fences = _fences(lines)
    in_fence = {n for start, end in fences.items() for n in range(start, end)}
    closers = {end - 1 for end in fences.values()}
    fence_edges = closers | set(fences)

    def heading_at(n):   # "# text" in a code block is a comment, not a heading
        return None if n in in_fence else _heading(lines, n)

    i = 0
    while i < len(lines):
        line = lines[i]

        if i in fences:
            inner = (_HEADING.match(_QUOTE.sub("", code)) for code in lines[i:fences[i]])
            if any(m and _is_sensitive((m.group(2) or "").partition(":")[0]) for m in inner):
                removed["sensitive"] += 1
                i = fences[i]
                continue

        heading = heading_at(i)
        if heading:
            level, text, quoted = heading
            if _is_sensitive(text.partition(":")[0]):
                removed["sensitive"] += 1
                i += 1
                while i < len(lines):
                    if quoted and not lines[i].lstrip().startswith(">"):
                        break
                    nested = heading_at(i)
                    if nested and nested[0] <= level and nested[2] == quoted:
                        break
                    i += 1
                continue
            out.append(line)
            i += 1
            continue

        end = _table_end(lines, i, fence_edges)
        if end > i:
            # Dropping one row or cell could leave its values behind, so drop the table.
            table = lines[i:end]
            cells = [re.sub(r"[*`]", "", c).partition(":")[0] for row in table for c in row.split("|")]
            labels = [label for row in table for label, _ in _labels(row)]
            if any(_is_sensitive(label) for label in cells + labels):
                removed["sensitive"] += 1
            else:
                out.extend(table)
            i = end
            continue

        pairs = _labels(line)
        bold = _BOLD_LABEL.fullmatch(line)
        if bold and not pairs:
            pairs = [(bold.group(2), "")]
        dashed = _dash_label(line)
        if not dashed and not any(_is_sensitive(label) for label, _ in pairs):
            out.append(line)
            i += 1
            continue

        removed["sensitive"] += 1
        kept = _trade_pairs(line)
        if kept:
            out.append(kept)
        i += 1
        # The value may sit below its label: indented, or directly under a bare "Label:",
        # or as a list, table or code block under it, with or without a blank line between.
        bare = bool(pairs) and not pairs[-1][1] and not _LIST_ITEM.match(line)
        first = i + 1 if i < len(lines) and not lines[i] else i
        listed = bare and first < len(lines) and _LIST_ITEM.match(lines[first]) is not None
        if bare and first in fences:
            i = fences[first]
            continue
        if bare and _table_end(lines, first, fence_edges) > first:
            i = _table_end(lines, first, fence_edges)
            continue
        while i < len(lines) and i not in closers:   # keep the end of a block the label is in
            following = lines[i]
            if not following:   # blank lines are already single
                after = lines[i + 1] if i + 1 < len(lines) else ""
                if _indent(after) <= _indent(line) and not (listed and _LIST_ITEM.match(after)):
                    break
                bare = False
            elif _indent(following) <= _indent(line) and not (listed and _LIST_ITEM.match(following)) and (
                    not bare or heading_at(i)
                    or (_labels(following) and not _ADDRESS.match(following))):
                break
            i = fences.get(i, i + 1)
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
    text, n = _LEFTOVER_TAG.subn("&lt;", text)
    removed["html"] += n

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

    front = _FRONTMATTER.match(text)
    while front:
        text = text[front.end():]
        removed["frontmatter"] += 1
        # An exported note that already had frontmatter carries two blocks. Later ones must
        # look like fields, so text between two horizontal rules is kept.
        front = _FRONTMATTER.match(text)
        if front and not re.match(r"\s*\S+[ \t]*\n\s*[\w-]+[ \t]*[:=]", front.group(0)):
            front = None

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
            header.setdefault(key, match.group(2).strip())
            if key not in ("date", "symbol", "timeframe"):
                removed["metadata"] += 1

    body = "\n".join(_drop_sensitive(lines[i:], removed))
    parts = [title, "\n".join(_metadata_lines(header, meta)), body.strip("\n")]
    document = "\n\n".join(p for p in parts if p.strip())
    document = re.sub(r"\n{3,}", "\n\n", document) + "\n"
    return document, {kind: n for kind, n in removed.items() if n}
