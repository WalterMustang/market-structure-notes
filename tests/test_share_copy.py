"""Tests for the redacted share copy (#18).

Every account, name, price and path here is fictional, in temporary directories only.
"""

import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from html import unescape
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from msn import cli, store  # noqa: E402
from msn.share import SHARE_FILENAME, build_share_copy, lines_to_check  # noqa: E402

try:
    from fastapi.testclient import TestClient
    HAVE_WEB = True
except Exception:  # fastapi or httpx missing
    HAVE_WEB = False

NOTE_ID = "2026-03-10-DEMO-4H"

NOTE = f"""---
account_id: FAKE-ACCT-001
---
# Price Action Note

Date: 2026-03-10
Symbol: DEMO
Timeframe: 4H
Broker: Fictional Broker Ltd
Desk code: FAKE-DESK-77

## Market Context
- Higher timeframe bias: up
<!-- private: FAKE-COMMENT-A -->
%% FAKE-COMMENT-B %%
[//]: # (FAKE-COMMENT-C)

## Trade Idea
- Setup: retest of 100 with Jordan Example
- Entry zone: 100 to 101
- Position size: 2.5 lots
- **Account balance:** $12,345
- Wallet:
  - FAKE-WALLET-9
- Notes: see [[2026-03-09-DEMO-1D]] and {NOTE_ID}
- Chart: ![shot](/home/fictional/My Charts/shot.png)

| Account | Balance |
| --- | --- |
| FAKE-TABLE-1 | 999 |
"""

SECRETS = ("FAKE-", "Fictional Broker", "2.5 lots", "12,345", "999", "fictional", "My Charts",
           NOTE_ID, "2026-03-09-DEMO-1D", "META-")


def _record():
    meta = store._default_meta(NOTE_ID, "DEMO", "4H", "price-action")
    meta.update(status="closed", tags=["META-TAG-acct"], template_hash="META-HASH",
                closed_at="2026-03-12T01:02:03Z", created_at="2026-03-10T01:02:03Z",
                account_id="META-ACCT", balance=54321, future_field="META-FUTURE")
    meta["pnl"].update(direction="long", entry=100, stop=95, target=110, exit=110, rr=2.0,
                       realized_r=2.0, result="win", position_size="META-SIZE", cash_pnl=777)
    return meta


def share(text, meta=None, note_id=NOTE_ID):
    return build_share_copy(text, meta or {}, note_id)


class BuildTests(unittest.TestCase):
    def test_fictional_note_before_and_after(self):
        document, removed = share(NOTE, _record())
        self.assertEqual(document, """# Price Action Note

Date: 2026-03-10
Symbol: DEMO
Timeframe: 4H
Status: closed
Direction: long
Result: win
Entry: 100
Stop: 95
Target: 110
Exit: 110
Planned R:R: 2.0
Realized R: 2.0

## Market Context
- Higher timeframe bias: up

## Trade Idea
- Setup: retest of 100 with Jordan Example
- Entry zone: 100 to 101
- Notes: see [linked note] and [note ID removed]
- Chart: ![shot]([path removed])
""")
        for secret in SECRETS + ("54321", "777", "T01:02:03"):
            self.assertNotIn(secret, document)
        self.assertEqual(removed, {"frontmatter": 1, "metadata": 2, "comments": 3,
                                   "sensitive": 4, "ids": 2, "paths": 1})

    def test_inputs_are_not_modified(self):
        meta = _record()
        before = json.dumps(meta)
        share(NOTE, meta)
        self.assertEqual(json.dumps(meta), before)

    def test_supported_metadata_with_unexpected_values_is_omitted(self):
        meta = _record()
        meta.update(status="acct 42", symbol="DEMO\nAccount: 42", timeframe=["4H"])
        meta["pnl"].update(direction="x 42", result="$42", entry="42 lots", stop=float("nan"),
                           target=True, exit=None, rr={"a": 42}, realized_r="42")
        self.assertEqual(share("# T\n", meta)[0], "# T\n")
        self.assertEqual(share("# T\n", {"pnl": "broken"})[0], "# T\n")

    def test_every_template_survives_unchanged(self):
        for path in cli.TEMPLATES_DIR.glob("*.md"):
            with self.subTest(template=path.stem):
                text = cli.substitute(path.read_text(), {"date": "2026-03-10", "symbol": "DEMO", "timeframe": "4H"})
                document, removed = share(text)
                self.assertEqual(document.strip(), text.strip())
                self.assertEqual(removed, {})

    def test_sensitive_labels(self):
        for line in ("Account: 42", "- Account #: 42", "* **Acct ID** = 42", "accountId: 42",
                     "position_size: 42", "- [x] Size: 42", "> Balance: 42", "Balance (USD): 42",
                     "P&L: 42", "Risk amount: 42", "Leverage: 42x", "Order ID: 42", "API key: 42",
                     "Entry: 100, Size: 42", "Symbol: DEMO | Broker: 42", "1. Equity: 42",
                     "- Account:\n  42", "- Account:\n\n  42", "Account:\n42", "Account:\n- 42",
                     "## Account\n42\n### Sub\n42", "| Size | X |\n|---|---|\n| 42 | 1 |"):
            with self.subTest(line=line):
                document, removed = share(f"# T\n\n## S\n- keep one\n\n{line}\n\n## Next\n- keep two\n")
                self.assertNotIn("42", document)
                self.assertIn("- keep one", document)
                self.assertIn("- keep two", document)
                self.assertEqual(removed, {"sensitive": 1})

    def test_sensitive_values_in_other_markdown_forms(self):
        for line in ("Accounts:\n- Main: 42\n- Spare: 42", "Accounts:\n\n- Main: 42\n\n- Spare: 42",
                     "Broker:\nhttps://broker.example/u/42", "- Entry: 100 Size: 42",
                     "- Direction: long Size: 42", "- Plan: size: 42", "- Stop 95. Size: 42",
                     "Account | Balance\n--- | ---\nA | 42", "> | Account | B |\n> |---|---|\n> | A | 42 |",
                     "Account\n-------\n42", "> ## Account\n> 42", "Net liquidation: 42",
                     "- Account #42", "Buying power: 42", "Realized profit: 42", "Number of contracts: 42"):
            with self.subTest(line=line):
                document, removed = share(f"# T\n\n## S\n- keep one\n\n{line}\n\n## Next\n- keep two\n")
                self.assertNotIn("42", document)
                self.assertIn("- keep one", document)
                self.assertIn("## Next\n- keep two", document)
                self.assertEqual(removed, {"sensitive": 1})

    def test_dash_labels(self):
        for line in ("Account - 42", "- **Balance** — $42", "- Position size – 42", "- Broker - Fictional Ltd 42"):
            with self.subTest(line=line):
                self.assertEqual(share(f"# T\n\n## S\n{line}\n- keep\n"), ("# T\n\n## S\n- keep\n", {"sensitive": 1}))
        self.assertNotIn("Fictional", share("# T\n\n## S\nMy broker - Fictional Ltd\n")[0])
        for line in ("Equity - weak all week", "Leverage flush - longs out", "Range - 90 to 100",
                     "Closed my position - waiting for 100", "- - -"):
            with self.subTest(line=line):
                self.assertIn(line, share(f"# T\n\n## S\n{line}\n")[0])

    def test_trade_fields_survive_beside_a_private_label(self):
        for line, kept in (("- Entry: 100, Size: 42, Stop: 95", "- Entry: 100, Stop: 95"),
                           ("Entry: 100 Size: 42 Target: 110-120", "Entry: 100, Target: 110-120"),
                           ("> Direction: long; Account: 42", "> Direction: long"),
                           ("Size: 42 | SL: 95.5", "SL: 95.5")):
            with self.subTest(line=line):
                self.assertEqual(share(f"# T\n\n## S\n{line}\n"), (f"# T\n\n## S\n{kept}\n", {"sensitive": 1}))
        # Unclear values and unknown labels go with the line.
        for line in ("Account: A, Spare: 42", "Size: 1, Stop: 42 lots", "Account stop: 42", "Size: 1, Target: $42",
                     "Balance: 1, Entry: 42 with Sam", "Size: 42,000", "Account: Entry: 42", "Broker stop: 42, Size: 1"):
            with self.subTest(line=line):
                self.assertNotIn("42", share(f"# T\n\n## S\n{line}\n")[0])

    def test_lines_to_check(self):
        flagged = ("risked 2k with Sam", "up $500", "bought 3 contracts", "ask jo@example.com", "via @someone",
                   "https://example.com", "![shot](a.png)", "in my account", "0xabcdef0123456789")
        for line in flagged:
            self.assertEqual(lines_to_check(f"# T\n\n{line}\n"), ([(3, line)], 0))
        for line in ("Entry: 100", "sweep of the lows at 100, then 4H close", "Realized R: 2.0"):
            self.assertEqual(lines_to_check(line), ([], 0))
        self.assertEqual(lines_to_check("$5\n" * 20)[1], 5)
        # Timeframes must not fill the list and hide an amount further down.
        self.assertEqual(lines_to_check("Timeframe: 15M\n" + "1m sweep, 5m close\n" * 20 + "up 500 usd"),
                         ([(22, "up 500 usd")], 0))
        for line in ("up 1.5m", "made 12m", "$5m"):
            self.assertEqual(lines_to_check(line)[0], [(1, line)])

    def test_removal_stops_at_the_next_part_of_the_note(self):
        for line in ("Account\n---\n42\n\nLevels\n---\nkeep", "Size: 42\n---\nkeep", "Size: 42\nSetup: keep",
                     "Account:\n42\n\n- keep", "> ## Account\n> 42\n\nkeep"):
            with self.subTest(line=line):
                document = share(f"# T\n\n## S\n{line}\n")[0]
                self.assertNotIn("42", document)
                self.assertIn("keep", document)

    def test_code_fences_are_not_read_as_headings(self):
        for line in ("## Account\n```\n# export\nid 42\n```", "Account:\n```\nid 42\n\nid 42\n```",
                     "Account:\n\n```\n42\n```", "```\n# Account sync\n42\n```"):
            with self.subTest(line=line):
                document, removed = share(f"# T\n\n## S\n{line}\n\n## Next\n- keep\n")
                self.assertEqual(document.replace("\n\n", "\n"), "# T\n## S\n## Next\n- keep\n")
                self.assertEqual(removed, {"sensitive": 1})
        text = "# T\n\n## S\n```\n# setup\nx\n```\n- keep\n"
        self.assertEqual(share(text), (text, {}))
        self.assertNotIn("42", share("# T\n\n```\nunclosed\n\n## Account\n42\n")[0])

    def test_quoted_and_wrapped_definitions(self):
        for line in ("> [//]: # (SECRET)", "- [//]: # (SECRET)", "> [r]: javascript:SECRET", "[r]:\n  javascript:SECRET"):
            with self.subTest(line=line):
                self.assertNotIn("SECRET", share(f"# T\n\n## S\n{line}\n")[0])
        self.assertIn("> [r]: https://example.com/a", share("# T\n\n## S\n> [r]: https://example.com/a\n")[0])

    def test_ordinary_market_wording_is_kept(self):
        for line in ("- Equal highs: 100", "- Equity markets: weak", "- Range size: 20 points",
                     "- Balance area: 90 to 100", "- Exchange inflows: rising", "- COT positioning: long",
                     "price < 100 and > 90", "- Chart: https://example.com/home/x",
                     "- Link: <https://example.com>", "| Level | Price |\n|---|---|\n| VAH | 100 |",
                     "Level | Price\n--- | ---\nVAH | 100", "Levels\n------\n- VAH: 100",
                     "- Chart: https://example.com/a?b=c", "- Session: 09:30 open: strong",
                     "- Long if price <VAH and RSI >50"):
            with self.subTest(line=line):
                self.assertIn(line, share(f"# T\n\n## S\n{line}\n")[0])

    def test_sensitive_title_is_replaced(self):
        self.assertTrue(share("# Account 42\n\ntext\n")[0].startswith("# Shared note\n"))

    def test_html_and_active_links_are_removed(self):
        document, _ = share("""# T

## S
<script>alert(1)</script><img src=x onerror=alert(1)><div hidden>shown</div>
[a](javascript:alert(1)) [b](JaVa&#83;cript:alert(1)) [c](java\\script:x) [d](data:text/html,x)
<vbscript:x>
[e]: javascript:alert(1)
[ok](https://example.com/a) [mail](mailto:a@example.com) [rel](chart.png)
""")
        for bad in ("<script", "<img", "<div", "onerror", "javascript", "cript:", "data:"):
            self.assertNotIn(bad, document)
        for kept in ("shown", "(https://example.com/a)", "(mailto:a@example.com)", "(chart.png)"):
            self.assertIn(kept, document)

    def test_unusual_tags_are_still_removed(self):
        for tag in ("<x onclick=bad()>", "<x a b onclick=bad()>", "<x a b onclick = bad()>", "<div hidden>",
                    "<br/>", "</div>", "<x\na\nonclick=bad()>", "<script async defer>bad()</script>",
                    "<iframe a b>bad"):
            with self.subTest(tag=tag):
                self.assertEqual(share(f"# T\n\n## S\nkeep{tag}\n")[0], "# T\n\n## S\nkeep\n")

    def test_comments_cannot_hide_behind_each_other(self):
        for text in ("<!-<!-- x -->- SECRET -->", "<!-- SECRET", "<!-- a\nSECRET\n-->", "%%<!-- %% SECRET -->",
                     "<scr<b x>ipt>SECRET</script>"):
            with self.subTest(text=text):
                self.assertNotIn("SECRET", share(f"# T\n\n## S\n{text}")[0])

    def test_crafted_input_fails_closed_and_stays_fast(self):
        self.assertEqual(share("# T\n" + "<!-" * 3000 + "- SECRET -->" * 3000)[0], "# Shared note\n")
        started = time.monotonic()
        for text in ("[[" * 50_000, "(" * 100_000 + ": 1", "# " + "#" * 100_000 + "x",
                     "T\n\n## x" + " " * 100_000 + "x", "\n" * 100_000 + "x", "- Size: 1\n\n" * 10_000,
                     "## S\n" + "1" * 100_000 + ": 1", "a:" * 50_000, "## S\n" + "a | b\n- | -\n" * 10_000,
                     "Size:\n\n" + "- a: 1\n\n" * 10_000,
                     "1." * 50_000, "## S\nSize: 1, Entry: " + "1," * 50_000,
                     "## S\n" + "```a\n" * 20_000, "## S\n" + "```\n# x\n```\n" * 10_000,
                     "<a " * 30_000, "<?" * 50_000, '<a "' * 25_000, "- " * 50_000, "[\\" * 50_000,
                     "/home/" + ", a" * 30_000, "---\na: 1\n" * 10_000):
            share(text)
            lines_to_check(text)
        self.assertLess(time.monotonic() - started, 10)   # several of these once took minutes

    def test_paths_including_windows_names_with_spaces(self):
        for path in (r"C:\Users\Jane Example\x.png", "/Users/jane/x.png", "~/notes/x", "file:///srv/jane/x",
                     "D:/Trading/jane/x.png", r"\\nas\jane\x.png", "/mnt/c/Users/jane/x", "/Volumes/jane/x"):
            document, removed = share(f"# T\n\n## S\n- shot at {path}\n")
            self.assertIn("- shot at [path removed]\n", document)
            self.assertEqual(removed, {"paths": 1})

    def test_leftover_markup_is_shown_as_text_not_left_live_or_hidden(self):
        for tag in ('<img alt="a<b" src=x onerror=bad()>', "<div onclick=bad()\n\n<https://example.com>",
                    "<details open ontoggle=bad() x=<>", '<x:y a="<" onclick=bad()>', "<? SECRET", "<! x"):
            with self.subTest(tag=tag):
                document = share(f"# T\n\n## S\n{tag}\n")[0]
                self.assertNotRegex(document, r"<(?!https:|! )[A-Za-z?!]")
        for hidden in ("<? SECRET ?>", "<!X SECRET>", "<![CDATA[SECRET]]>"):
            self.assertNotIn("SECRET", share(f"# T\n\n## S\n{hidden}\n")[0])

    def test_nested_and_escaped_definitions(self):
        for line in ("- > [//]: # (SECRET)", "- - [r]: javascript:SECRET", "[a\\]b]: javascript:SECRET"):
            with self.subTest(line=line):
                self.assertNotIn("SECRET", share(f"# T\n\n## S\n{line}\n")[0])

    def test_a_label_inside_a_code_block_does_not_remove_its_end(self):
        for inner in ("Account:", "x\nSize:", "Level | Size\n--- | ---\n1 | 42"):
            with self.subTest(inner=inner):
                document = share(f"# T\n\n## S\n```\n{inner}\n```\nkeep me\n")[0]
                self.assertNotIn("42", document)
                self.assertEqual(document.count("```"), 2)
                self.assertIn("```\nkeep me\n", document)

    def test_values_under_bold_labels_and_tables_after_a_blank_line(self):
        for line in ("**Account**\n- Main 42", "__Broker__\n\n- 42", "Account:\n\n| Main | 42 |\n|---|---|\n| b | 42 |"):
            with self.subTest(line=line):
                self.assertEqual(share(f"# T\n\n## S\n{line}\n\nkeep\n")[0].replace("\n\n", "\n"), "# T\n## S\nkeep\n")
        self.assertIn("**Setup**\n- keep", share("# T\n\n## S\n**Setup**\n- keep\n")[0])

    def test_repeated_frontmatter_and_header_without_spaces(self):
        block = "---\nid: x\ntags:\n  - SECRET\n---\n"
        self.assertEqual(share(f"{block}\n{block}# T\n\ntext\n"), ("# T\n\ntext\n", {"frontmatter": 2}))
        self.assertIn("plain words", share(f"{block}\n---\nplain words\n---\n")[0])
        self.assertEqual(share("# T\n\nSymbol:DEMO\nDesk code: SECRET\n\ntext\n")[0], "# T\n\nSymbol: DEMO\n\ntext\n")

    def test_paths_with_commas_and_apostrophes_in_folder_names(self):
        for path in (r"C:\Users\Example, Jane\x.png", "/home/O'Example/x.png"):
            self.assertIn("- at [path removed]\n", share(f"# T\n\n## S\n- at {path}\n")[0])
        self.assertIn("[path removed], then long", share("# T\n\n## S\n- ~/a.png, then long\n")[0])

    def test_empty_crlf_and_untitled_notes(self):
        self.assertEqual(share("")[0], "# Shared note\n")
        self.assertEqual(share("\ufeff# T\r\n\r\nSymbol: DEMO\r\n\r\ntext\x00\r\n")[0], "# T\n\nSymbol: DEMO\n\ntext\n")


class _Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.notes = self.tmp / "notes"
        self.notes.mkdir()
        for module, name, value in ((cli, "NOTES_DIR", self.notes), (cli, "ROOT", self.tmp),
                                    (store, "NOTES_DIR", self.notes),
                                    (store, "STORE_FILE", self.notes / ".msn.json")):
            patcher = mock.patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.notes / f"{NOTE_ID}.md").write_text(NOTE)
        store.save_store({"version": 1, "notes": {NOTE_ID: _record()}})

    def snapshot(self):
        """Every file under the workspace: name, bytes and modification time."""
        return {str(p.relative_to(self.tmp)): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.tmp.rglob("*") if p.is_file()}


class PeekTests(_Isolated):
    def test_peek_never_writes_even_when_the_store_needs_migration_or_is_corrupt(self):
        (self.notes / "unregistered.md").write_text("# x\n")
        for content in ('{"notes": {"a": {"status": "paper"}}}', "{broken", "[]", '{"notes": {"a": 1}}'):
            store.STORE_FILE.write_text(content)
            before = self.snapshot()
            store.peek_note_meta("a")
            store.peek_note_meta("unregistered")
            self.assertEqual(self.snapshot(), before)
        store.STORE_FILE.unlink()
        self.assertEqual(store.peek_note_meta("a"), {})
        self.assertFalse(store.STORE_FILE.exists())


@unittest.skipUnless(HAVE_WEB, "web extra / httpx not installed")
class WebTests(_Isolated):
    def setUp(self):
        super().setUp()
        self.client = TestClient(cli.create_app(), base_url="http://localhost")

    def preview(self, note_id=NOTE_ID):
        response = self.client.get(f"/share/{note_id}.md")
        self.assertEqual(response.status_code, 200)
        return response

    @staticmethod
    def textarea(html):
        return unescape(re.search(r"<textarea[^>]*>\n(.*?)</textarea>", html, re.S).group(1))

    def test_preview_shows_the_copy_and_the_warnings_without_the_removed_values(self):
        response = self.preview()
        self.assertEqual(self.textarea(response.text), share(NOTE, _record())[0])
        self.assertIn("does not catch everything", response.text)
        self.assertIn("Prices, names, dates, links, screenshots, identifiers and free text", response.text)
        visible = response.text.replace(f"/edit/{NOTE_ID}.md", "")   # the Cancel link
        for secret in SECRETS:
            if secret != "fictional":
                self.assertNotIn(secret, visible)

    def test_download_is_exactly_the_edited_preview(self):
        edited = self.textarea(self.preview().text).replace("Jordan Example", "a friend").replace("100", "[price]")
        edited += "\nMy words: é ≈ 📈 <b>&amp;</b> \\r\n\n"
        submitted = edited.replace("\n", "\r\n")   # what browsers send
        response = self.client.post("/share-download", data={"content": submitted},
                                    headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, edited.encode("utf-8"))
        self.assertNotIn(b"Jordan", response.content)
        self.assertEqual(response.headers["content-disposition"], 'attachment; filename="shared-note.md"')
        self.assertEqual(response.headers["content-type"], "text/markdown; charset=utf-8")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("DEMO", str(response.headers))
        self.assertNotIn(NOTE_ID, SHARE_FILENAME)

    def test_large_copy_is_complete_or_refused_never_truncated(self):
        text = "line of fictional text\n" * 40_000   # about 900 KB
        self.assertEqual(self.client.post("/share-download", data={"content": text}).content, text.encode())
        response = self.client.post("/share-download", data={"content": text * 2})
        self.assertEqual(response.status_code, 400)   # the web framework's 1 MB field limit
        self.assertNotIn("content-disposition", response.headers)

    def test_originals_keep_their_bytes_and_times_through_preview_download_and_cancel(self):
        self.client.get(f"/edit/{NOTE_ID}.md")
        before = self.snapshot()
        page = self.preview()
        self.client.post("/share-download", data={"content": self.textarea(page.text) + "edited"})
        cancel = re.search(r'class="cancel" href="([^"]+)"', page.text).group(1)
        self.assertEqual(self.client.get(cancel).status_code, 200)
        self.assertEqual(self.snapshot(), before)

    def test_preview_does_not_migrate_an_old_store_or_register_a_note(self):
        store.STORE_FILE.write_text(json.dumps({"notes": {NOTE_ID: {"id": NOTE_ID, "status": "paper"}}}))
        (self.notes / "hand-made.md").write_text("# x\n")
        before = self.snapshot()
        self.assertIn("Status: paper", self.preview().text)
        self.preview("hand-made")
        self.assertEqual(self.snapshot(), before)

    def test_note_content_is_escaped_and_the_page_loads_nothing(self):
        (self.notes / f"{NOTE_ID}.md").write_text(
            "# </textarea><script>alert(1)</script>\n\n## S\n</textarea\n<img src=//evil.example/x "
            "onerror=alert(1)\n\">\n![x](https://evil.example/pixel.png)\n{{ 7*7 }}\n<svg onload=alert(1)>")
        response = self.preview()
        self.assertEqual(response.text.count("</textarea"), 1)
        for bad in ("<script", "<img", "<svg", "<link", " src=", "//cdn"):
            self.assertNotIn(bad, response.text.replace("&lt;", "").replace("img src=//evil", ""))
        self.assertIn("&lt;/textarea", response.text)
        self.assertIn("{{ 7*7 }}", response.text)
        self.assertIn("# Shared note", response.text)
        policy = response.headers["content-security-policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("script-src", policy)
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertEqual(response.headers["referrer-policy"], "strict-origin")
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_lines_to_check_are_shown_escaped(self):
        (self.notes / f"{NOTE_ID}.md").write_text("# T\n\n## S\nup $5 & \"<\n")
        text = self.preview().text
        self.assertRegex(text, r"Line \d+: <code>up \$5 &amp; &quot;&lt;</code>")
        self.assertIn("Names, for example, are not detected", text)

    def test_traversal_missing_and_symlinked_notes_are_not_found(self):
        (self.tmp / "secret.md").write_text("OUTSIDE")
        os.symlink(self.tmp / "secret.md", self.notes / "link.md")
        for name in ("../secret.md", "..%2Fsecret.md", "%2e%2e%2fsecret.md", ".msn.json", "missing.md",
                     "link.md", "..%5csecret.md", "%3Cscript%3E.md"):
            with self.subTest(name=name):
                response = self.client.get(f"/share/{name}")
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("OUTSIDE", response.text)
                self.assertNotIn("script", response.text)

    def test_cross_site_and_foreign_host_requests_are_blocked(self):
        for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"},
                        {"Sec-Fetch-Site": "cross-site"}, {"Host": "evil.example"}):
            response = self.client.post("/share-download", data={"content": "x"}, headers=headers)
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(f"/share/{NOTE_ID}.md", headers={"Host": "evil.example"}).status_code, 403)
        self.assertEqual(self.client.get("/share-download").status_code, 405)

    def test_viewer_links_to_share_and_labels_backup_as_full(self):
        self.assertIn(f'href="/share/{NOTE_ID}.md"', self.client.get(f"/edit/{NOTE_ID}.md").text)
        self.assertIn("Backup / export (full notes, not redacted)", self.client.get("/").text)

    def test_backups_stay_complete_and_round_trip_after_sharing(self):
        self.client.post("/share-download", data={"content": self.textarea(self.preview().text)})
        exported = self.client.get("/export/json").json()["notes"]
        self.assertEqual([(n["filename"], n["content"]) for n in exported], [(f"{NOTE_ID}.md", NOTE)])
        with zipfile.ZipFile(io.BytesIO(self.client.get("/export/all").content)) as archive:
            self.assertEqual(archive.namelist(), [f"{NOTE_ID}.md"])
            self.assertEqual(archive.read(f"{NOTE_ID}.md").decode(), NOTE)
        with contextlib.redirect_stdout(io.StringIO()):
            cli.export_notes("structured")
            cli.export_notes("markdown")
            original = store.load_store()["notes"][NOTE_ID]
            structured = json.loads((self.tmp / "export-structured.json").read_text())["notes"][0]
            self.assertEqual((structured["meta"], structured["markdown"]), (original, NOTE))
            store.STORE_FILE.unlink()
            cli.import_notes(str(self.tmp / "export" / "markdown"))
        restored = store.load_store()["notes"][NOTE_ID]
        for key in ("status", "tags", "closed_at", "updated_at"):
            self.assertEqual(restored[key], original[key])
        for key in store._default_pnl():
            self.assertEqual(restored["pnl"][key], original["pnl"][key])


if __name__ == "__main__":
    unittest.main()
