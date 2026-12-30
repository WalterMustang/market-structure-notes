"""Checks for the personal browser journal (demo/site/journal.html).

The journal is a separate JavaScript implementation of a small part of the tool,
so these tests hold it against the real Python code: templates, note IDs, R
values, frontmatter bytes and both directions of the file round trip, with two
fictional paper trades. They also check that it never silently overwrites or
loses a stored note. Node is needed (it is on GitHub's ubuntu runners); those
tests skip without it. demo/e2e/journal.mjs covers the page in a real browser.
"""
import contextlib
import importlib.util
import io
import json
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from msn import cli, store

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
SITE = DEMO / "site"
BRIDGE = DEMO / "e2e" / "journal-bridge.mjs"
NODE = shutil.which("node")
NOW = "2026-03-12T09:00:00.000000Z"
KEY = "msn.journal.v1"
JOURNAL_SCRIPTS = ("journal-charts.js", "journal-core.js", "journal-store.js", "journal.js")

# Two invented paper trades (the ones in docs/first-paper-trade.md).
TRADES = (
    {"symbol": "DEMOA", "date": "2026-03-10", "direction": "long", "entry": "100", "stop": "95",
     "target": "110", "exit": "110", "result": "win", "realized_r": 2.0},
    {"symbol": "DEMOB", "date": "2026-03-11", "direction": "short", "entry": "200", "stop": "205",
     "target": "190", "exit": "205", "result": "loss", "realized_r": -1.0},
)


def _trade_id(trade):
    return f"{trade['date']}-{trade['symbol']}-4H"


def setUpModule():
    """templates.js is generated, never committed: build it for these tests."""
    global _GENERATED, _HAD_GENERATED
    spec = importlib.util.spec_from_file_location("demo_build", DEMO / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    _GENERATED = SITE / "templates.js"
    _HAD_GENERATED = _GENERATED.exists()
    _GENERATED.write_text(build.render_templates_js(), encoding="utf-8")


def tearDownModule():
    if not _HAD_GENERATED:
        _GENERATED.unlink(missing_ok=True)


def js(op, **request):
    run = subprocess.run([NODE, str(BRIDGE)], input=json.dumps({"op": op, **request}),
                         capture_output=True, text=True, encoding="utf-8")
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


def browser_note(symbol="DEMOA", date="2026-03-10", template="minimal", now=NOW):
    return js("newNote", template=template, now=now,
              input={"symbol": symbol, "timeframe": "4H", "date": date})


def browser_trades():
    """The two trades, entered the way a person would: idea -> paper -> closed."""
    out = {}
    for trade in TRADES:
        note = browser_note(trade["symbol"], trade["date"])
        plan = {k: trade[k] for k in ("direction", "entry", "stop", "target")}
        paper = js("edit", meta=note["meta"], now=NOW, changes={"status": "paper", **plan})
        closed = js("edit", meta=paper["meta"], now=NOW, changes={
            "status": "closed", "exit": trade["exit"], "result": trade["result"], "tags": "practice"})
        assert not paper["errors"] and not closed["errors"]
        out[note["id"]] = {"rev": 3, "meta": closed["meta"], "markdown": note["markdown"]}
    return out


@unittest.skipUnless(NODE, "node not installed")
class JournalCase(unittest.TestCase):
    """A throwaway CLI workspace; .workspace() switches to another one."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig = (store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR, cli.ROOT)
        self.workspace("a")

    def tearDown(self):
        store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR, cli.ROOT = self._orig
        self._tmp.cleanup()

    def workspace(self, name):
        self.root = Path(self._tmp.name) / name
        self.notes = self.root / "notes"
        self.notes.mkdir(parents=True, exist_ok=True)
        store.NOTES_DIR, store.STORE_FILE = self.notes, self.notes / ".msn.json"
        cli.NOTES_DIR, cli.ROOT = self.notes, self.root
        return self.root

    def msn(self, *argv):
        """Run the real command line, returning what it prints."""
        out = io.StringIO()
        with mock.patch("sys.argv", ["msn", *argv]), contextlib.redirect_stdout(out):
            cli.main()
        return out.getvalue()

    def cli_trades(self):
        for trade in TRADES:
            note_id = _trade_id(trade)
            self.msn("new", "--template", "minimal", "--symbol", trade["symbol"],
                     "--timeframe", "4H", "--date", trade["date"])
            self.msn("pnl", note_id, "--direction", trade["direction"], "--entry", trade["entry"],
                     "--stop", trade["stop"], "--target", trade["target"])
            self.msn("status", note_id, "paper")
            self.msn("pnl", note_id, "--exit", trade["exit"], "--result", trade["result"])
            self.msn("status", note_id, "closed")
            self.msn("tag", note_id, "practice")

    def records(self):
        return store.load_store()["notes"]

    def files(self, paths):
        return [{"name": p.name, "text": p.read_text()} for p in sorted(paths)]


class TemplateAndRuleParityTests(JournalCase):
    def test_scorecard_closed_returns_and_utc_filters(self):
        def note(day, r=None, result=None, status="closed", tag="test", tf="4H"):
            return {"meta": {"status": status, "closed_at": day, "tags": [tag],
                             "symbol": "DEMO", "template": "minimal", "timeframe": tf,
                             "pnl": {"realized_r": r, "result": result}}}

        notes = {
            "win": note("2026-03-09T23:00:00-01:00", 2, "win"),
            "loss": note("2026-03-10T23:59:59.999999", -1, "loss"),
            "missing": note("2026-03-11", result="breakeven"),
            "zero": note("2026-03-10", 0, tf="1H"),
            "other": note(NOW, 4, tag="test-more"),
            "case": note(NOW, 5, tag="Test"),
            "open": note(NOW, 8, "win", "paper"),
            "idea": note(NOW, 9, "win", "idea"),
            "bad": note("2026-02-30", 3),
        }
        notes["bad"]["meta"]["pnl"].update(realized_r_source="derived", entry=1, stop=1)

        def score(**bounds):
            return js("scorecard", notes=notes, filters=dict(tag="test", timeframe="4H", **bounds))

        day = "2026-03-10"
        pair = score(**{"from": day, "to": day})
        self.assertCountEqual(pair["ids"], ["win", "loss"])
        self.assertEqual(pair["undated"], ["bad"])
        self.assertEqual((pair["wins"], pair["results"], pair["countR"], pair["total"]), (1, 2, 2, 1))
        self.assertEqual(score(to=day), pair)
        all_closed = score()
        self.assertEqual(all_closed["invalid"], ["bad"])
        self.assertEqual((all_closed["results"], all_closed["countR"]), (3, 2))
        self.assertIsNone(score(**{"from": "2026-03-11"})["total"])
        self.assertEqual(score(symbol="OTHER")["ids"], [])
        self.assertEqual(score(template="other")["ids"], [])
        zero = js("scorecard", notes=notes, filters={"timeframe": "1H"})
        self.assertEqual((zero["total"], zero["countR"], zero["results"]), (0, 1, 0))

    def test_every_repo_template_makes_the_note_msn_new_makes(self):
        self.assertEqual(sorted(js("templates")), cli.list_templates())
        for name in cli.list_templates():
            with self.subTest(template=name):
                self.msn("new", "--template", name, "--symbol", "sol", "--timeframe", "15m",
                         "--date", "2026-03-02")
                note_id = "2026-03-02-SOL-15M"
                made = js("newNote", template=name, now=NOW,
                          input={"symbol": "sol", "timeframe": "15m", "date": "2026-03-02"})
                self.assertEqual(made["id"], note_id)
                self.assertEqual(made["markdown"], (self.notes / f"{note_id}.md").read_text())
                record = self.records()[note_id]
                for key in ("created_at", "updated_at"):
                    record.pop(key)
                    made["meta"].pop(key)
                self.assertEqual(made["meta"], record)
                (self.notes / f"{note_id}.md").unlink()
                store.delete_note_meta(note_id)

    def test_note_ids_and_new_note_input_follow_the_cli(self):
        ids = ["2026-01-01-BTC-4H", "a", "a_b.c-d", "A" * 128, "A" * 129, "", "../x", "a..b", ".hidden",
               "-a", "a b", "a/b", "a\\b", "é", "constructor"]
        self.assertEqual(js("validIds", ids=ids), [cli._valid_note_id(i) for i in ids])
        for symbol in ("BTC/USDT", "..", "", "A" * 33, "a b"):
            with self.subTest(symbol=symbol):
                made = browser_note(symbol=symbol)
                self.assertIn("symbol", made["errors"])
                self.assertFalse(cli._valid_note_part(symbol))
        self.assertIn("date", browser_note(date="2026-02-30")["errors"])

    def test_r_values_match_derive_r_including_rounding_ties(self):
        rng = random.Random(20260312)
        cases = [
            # exact ties at two decimals: 1/8, 3/8, -1/8, 5/8
            {"direction": "long", "entry": 8, "stop": 0, "target": 9, "exit": 11},
            {"direction": "long", "entry": 8, "stop": 0, "target": 13, "exit": 7},
            {"direction": "short", "entry": 100, "stop": 108, "target": 95, "exit": 101},
            {"direction": "long", "entry": 100, "stop": 100, "target": 120, "exit": 120},
            {"direction": None, "entry": 100, "stop": 90, "target": 130, "exit": 120},
            {"direction": "long", "entry": 100, "stop": 90, "exit": 120, "rr": 7.0, "realized_r": 9.9},
            {"direction": "long", "entry": None, "stop": 90, "rr": 3.0, "rr_source": "derived"},
            {"direction": "long", "entry": 100, "stop": 90, "exit": 99.999, "target": 100.001},
            # look like ties but are not: scaling by 100 and rounding gets these wrong
            {"direction": "long", "entry": 1000, "stop": 0, "target": 1015, "exit": 1045},
            {"direction": "long", "entry": 1000, "stop": 0, "target": 1025, "exit": 975},
        ]
        for _ in range(400):
            step = rng.choice([1, 0.5, 0.25, 0.1, 0.01, 0.001])
            cases.append({"direction": rng.choice(["long", "short"]),
                          **{k: round(rng.randint(1, 4000) * step, 4)
                             for k in ("entry", "stop", "target", "exit")}})
        got = js("deriveR", pnls=cases)
        for case, browser in zip(cases, got):
            expected = dict(case)
            store._derive_r(expected)
            for key in ("rr", "realized_r", "rr_source", "realized_r_source"):
                self.assertEqual(browser.get(key), expected.get(key), (key, case))

    def test_frontmatter_is_byte_for_byte_what_the_cli_writes(self):
        meta = store._default_meta("2026-01-01-BTC-4H", symbol="BTC", timeframe="4H", template="smc")
        meta.update(status="closed", tags=["a: b", "#x", "two words"], closed_at=NOW)
        for values in ((100.0, 0.5, 105000.25), (1e-07, 1e20, -0.0), (-1.0, 1 / 3, 1e16)):
            meta["pnl"].update(direction="short", entry=values[0], stop=values[1], target=values[2],
                               exit=0.0001, rr=2.0, rr_source="manual", result="loss")
            browser = js("frontmatter", meta=meta, markdown="# body\n")
            self.assertEqual(browser, cli._build_yaml_frontmatter(meta) + "\n# body\n")

    def test_typed_numbers(self):
        texts = ["", " 105000 ", "0.5", ".5", "1,5", "0,125", "-2", "+2", "1,234", "1,234.5", "1 000",
                 "abc", "nan", "inf", "1e9"]
        parsed = js("parseNumbers", texts=texts)
        values = [p.get("value", "error") for p in parsed]
        self.assertEqual(values, [None, 105000, 0.5, 0.5, 1.5, 0.125, -2, 2] + ["error"] * 7)

    def test_editing_keeps_overrides_and_stamps_closed_once(self):
        meta = browser_note()["meta"]
        meta = js("edit", meta=meta, now=NOW, changes={
            "direction": "long", "entry": "100", "stop": "90", "exit": "120", "status": "closed"})["meta"]
        self.assertEqual((meta["pnl"]["realized_r"], meta["closed_at"]), (2, NOW))
        later = "2026-04-01T00:00:00.000000Z"
        meta = js("edit", meta=meta, now=later, changes={"realized_r": "1.5", "status": "paper"})["meta"]
        meta = js("edit", meta=meta, now=later, changes={"stop": "95", "status": "closed"})["meta"]
        self.assertEqual((meta["pnl"]["realized_r"], meta["pnl"]["realized_r_source"]), (1.5, "manual"))
        self.assertEqual(meta["closed_at"], NOW, "closed_at is stamped once")
        meta = js("edit", meta=meta, now=later, changes={"realized_r": ""})["meta"]
        self.assertEqual((meta["pnl"]["realized_r"], meta["pnl"]["realized_r_source"]), (4, "derived"))
        bad = js("edit", meta=meta, now=later, changes={"entry": "1,234"})
        self.assertIn("entry", bad["errors"])
        self.assertEqual(bad["meta"]["pnl"]["entry"], 100)

    def test_field_view_never_rewrites_text_it_was_not_asked_to(self):
        hand_written = ("# Mine\n\nFree paragraph.\n\n## Levels\n- Support: 100\n  and 98\n"
                        "- https://example.com/x\n-\n- [ ] task\n\n### Sub\ntrailing  \n")
        texts = [cli.load_template(n) for n in cli.list_templates()] + [hand_written, "", "no bullets"]
        for text, result in zip(texts, js("fields", texts=texts)):
            self.assertEqual(result["unchanged"], text)
        result = js("fields", texts=[hand_written], edits=[[0, "101\n## not a heading\n\n- not a bullet"]])[0]
        self.assertEqual(result["fields"][0], {"section": "Levels", "label": "Support", "value": "100\nand 98"})
        self.assertEqual(result["edited"], hand_written.replace(
            "- Support: 100\n  and 98\n", "- Support: 101\n  ## not a heading\n  - not a bullet\n"))

    def test_editing_a_field_keeps_its_nested_indentation(self):
        for text in ("- Levels:\n  - 100\n    - 98\n", "- Levels: 100\n  - 98\n    swept\n"):
            with self.subTest(text=text):
                value = js("fields", texts=[text])[0]["fields"][0]["value"]
                result = js("fields", texts=[text], edits=[[0, value + "!"]])[0]
                self.assertEqual(result["edited"], text[:-1] + "!\n")

    def test_typed_text_with_a_colon_does_not_become_a_label(self):
        typed = "## Observation\n- Note: range holds\n"
        bare = js("fields", texts=[typed], template="minimal")[0]["fields"]
        self.assertEqual([(f["label"], f["value"]) for f in bare], [("", "Note: range holds")])
        labelled = js("fields", texts=["- Pattern: pin bar: bullish\n- Mine: 1\n"], template="price-action")[0]
        self.assertEqual([(f["label"], f["value"]) for f in labelled["fields"]],
                         [("Pattern", "pin bar: bullish"), ("", "Mine: 1")])


class CliRoundTripTests(JournalCase):
    """Two fictional trades through the files the CLI really writes and reads."""

    def test_structured_export_imports_with_every_field(self):
        self.cli_trades()
        self.msn("export", "--format", "structured")
        result = js("readImport", now=NOW, files=self.files([self.root / "export-structured.json"]))
        self.assertEqual(result["rejected"], [])
        self.assertEqual({e["id"]: e["meta"] for e in result["entries"]}, self.records())
        for entry in result["entries"]:
            self.assertEqual(entry["markdown"], (self.notes / f"{entry['id']}.md").read_text())

    def test_markdown_export_imports_and_writes_back_the_same_bytes(self):
        self.cli_trades()
        self.msn("export", "--format", "markdown")
        exported = sorted((self.root / "export" / "markdown").glob("*.md"))
        result = js("readImport", now=NOW, files=self.files(exported))
        self.assertEqual(result["rejected"], [])
        self.assertEqual(len(result["entries"]), 2)
        for path, entry in zip(exported, sorted(result["entries"], key=lambda e: e["id"])):
            self.assertEqual(entry["markdown"], (self.notes / path.name).read_text())
            self.assertEqual(js("frontmatter", meta=entry["meta"], markdown=entry["markdown"]),
                             path.read_text())

    def _restore_into_cli(self, notes, order=("import", "copy")):
        """What the journal page tells a person to do to move notes to msn."""
        inbox = Path(self._tmp.name) / "inbox"
        inbox.mkdir(exist_ok=True)
        for note_id, note in notes.items():
            (inbox / f"{note_id}.msn.md").write_text(
                js("frontmatter", meta=note["meta"], markdown=note["markdown"]))
        for step in order:
            if step == "import":
                self.msn("import", "--from", str(inbox))
            elif step == "copy":
                for note_id, note in notes.items():
                    (self.notes / f"{note_id}.md").write_text(note["markdown"])
            else:
                self.msn(step)

    def test_two_browser_trades_reach_msn_stats(self):
        notes = browser_trades()
        for trade in TRADES:
            self.assertEqual(notes[_trade_id(trade)]["meta"]["pnl"]["realized_r"], trade["realized_r"])
        self._restore_into_cli(notes)
        records = self.records()
        for note_id, note in notes.items():
            # template_hash is the one field the frontmatter does not carry.
            self.assertEqual(records[note_id] | {"template_hash": note["meta"]["template_hash"]}, note["meta"])
            self.assertEqual((self.notes / f"{note_id}.md").read_text(), note["markdown"])
        stats = store.get_stats()
        perf = stats["performance"]
        self.assertEqual((stats["closed_notes"], perf["wins"], perf["losses"], perf["expectancy"]),
                         (2, 1, 1, 0.5))
        self.assertIn("+0.50R per trade", self.msn("stats"))

    def test_why_the_documented_restore_order_matters(self):
        """Another msn command between copy and import keeps default metadata."""
        notes = browser_trades()
        self._restore_into_cli(notes, order=("copy", "list", "import"))
        self.assertEqual({r["status"] for r in self.records().values()}, {"idea"})

    def test_cli_to_browser_and_back_to_a_second_workspace(self):
        self.cli_trades()
        original = self.records()
        self.msn("export", "--format", "markdown")
        files = self.files((self.root / "export" / "markdown").glob("*.md"))
        planned = js("plan", notes={}, files=files, now=NOW)["plan"]
        notes = {n["id"]: {"rev": 1, "meta": n["meta"], "markdown": n["markdown"]} for n in planned["add"]}
        backup = js("backup", notes=notes, now=NOW)
        restored = js("plan", notes={}, now=NOW,
                      files=[{"name": "msn-journal-backup-2026-03-12.json", "text": backup}])["plan"]
        notes = {n["id"]: {"rev": 1, "meta": n["meta"], "markdown": n["markdown"]} for n in restored["add"]}

        self.workspace("b")
        self._restore_into_cli(notes)
        for note_id, record in self.records().items():
            self.assertEqual(record | {"template_hash": original[note_id]["template_hash"]}, original[note_id])


class ImportPlanTests(JournalCase):
    def plan(self, notes, files):
        result = js("plan", notes=notes, files=files, now=NOW)
        return result["plan"], result["parsed"]["rejected"] + result["plan"]["rejected"]

    def backup_file(self, notes, name="backup.json"):
        return {"name": name, "text": js("backup", notes=notes, now=NOW)}

    def test_same_new_and_changed_notes_are_told_apart(self):
        notes = browser_trades()
        a, b = sorted(notes)
        backup = self.backup_file(notes)
        plan, rejected = self.plan(notes, [backup])
        self.assertEqual((len(plan["same"]), plan["add"], plan["conflicts"], rejected), (2, [], [], []))

        mine = json.loads(json.dumps(notes))
        del mine[b]
        mine[a]["meta"]["status"] = "paper"
        mine[a]["markdown"] += "\nmine only\n"
        plan, _ = self.plan(mine, [backup])
        self.assertEqual([n["id"] for n in plan["add"]], [b])
        conflict = plan["conflicts"][0]
        self.assertEqual((conflict["id"], conflict["textChanged"], conflict["rev"]), (a, True, 3))
        self.assertIn({"field": "status", "mine": "paper", "theirs": "closed"}, conflict["changes"])
        self.assertEqual(js("lineDiff", mine=mine[a]["markdown"], theirs=conflict["markdown"]),
                         [{"op": "-", "line": "mine only"}, {"op": "-", "line": ""}])

    def test_an_overlong_symbol_line_is_left_out_of_the_metadata(self):
        text = "Symbol: " + "y" * 300 + "\nTimeframe: 4h\n"
        result = js("readImport", now=NOW, files=[{"name": "2026-03-10-LONG-4H.md", "text": text}])
        meta = result["entries"][0]["meta"]
        self.assertEqual((meta["symbol"], meta["timeframe"]), ("", "4H"))
        self.assertEqual(result["entries"][0]["markdown"], text)

    def test_plain_markdown_over_a_note_keeps_its_trade_fields(self):
        notes = browser_trades()
        a = sorted(notes)[0]
        plan, _ = self.plan(notes, [{"name": f"{a}.md", "text": "# Minimal Structure Note\r\nrewritten\r\n"}])
        conflict = plan["conflicts"][0]
        self.assertTrue(conflict["textOnly"])
        self.assertEqual(conflict["meta"], notes[a]["meta"])
        self.assertEqual(conflict["markdown"], "# Minimal Structure Note\nrewritten\n")

    def test_frontmatter_import_keeps_what_frontmatter_cannot_carry(self):
        notes = browser_trades()
        a = sorted(notes)[0]
        notes[a]["meta"]["self_review"] = "followed"
        text = js("frontmatter", meta=notes[a]["meta"], markdown=notes[a]["markdown"])
        plan, _ = self.plan(notes, [{"name": f"{a}.msn.md", "text": text}])
        self.assertEqual((len(plan["same"]), plan["conflicts"]), (1, []))

    def test_bad_input_is_refused_with_a_reason(self):
        notes = browser_trades()
        a = sorted(notes)[0]
        good = json.loads(js("backup", notes={a: notes[a]}, now=NOW))

        def variant(**changes):
            data = json.loads(json.dumps(good))
            entry = data["notes"][0]
            for key, value in changes.items():
                if key in ("id", "markdown", "meta"):
                    entry[key] = value
                elif key == "pnl":
                    entry["meta"]["pnl"].update(value)
                else:
                    entry["meta"][key] = value
            return json.dumps(data)

        bad_files = {
            "cut off": js("backup", notes=notes, now=NOW)[:80],
            "other json": '{"hello": 1}',
            "newer backup": json.dumps(good | {"version": 2}),
            "path id": variant(id="../x", meta={}),
            "status": variant(status="open"),
            "price": variant(pnl={"entry": "100"}),
            "direction": variant(pnl={"direction": "up"}),
            "tag injection": variant(tags=["x\nstatus: closed"]),
            "field injection": variant(symbol="BTC\nstatus: closed"),
            "other id": variant(meta={"id": "2026-01-01-ETH-1D"}),
            "no text": variant(markdown=None),
        }
        for label, text in bad_files.items():
            with self.subTest(label):
                plan, rejected = self.plan({}, [{"name": f"{label}.json", "text": text}])
                self.assertEqual((plan["add"], plan["conflicts"], len(rejected)), ([], [], 1), rejected)
        _, rejected = self.plan({}, [{"name": "a b.md", "text": "x"}, {"name": "photo.png", "text": "x"},
                                     {"name": "open.md", "text": "---\nid: x\nstatus: idea\n"}])
        self.assertEqual(len(rejected), 3)

    def test_two_versions_of_one_note_are_never_guessed_between(self):
        notes = browser_trades()
        other = json.loads(json.dumps(notes))
        for note in other.values():
            note["markdown"] += "changed\n"
        plan, rejected = self.plan({}, [self.backup_file(notes, "1.json"), self.backup_file(other, "2.json")])
        self.assertEqual((plan["add"], len(rejected)), ([], 4))
        a = sorted(notes)[0]
        plan, rejected = self.plan(notes, [{"name": f"{a.lower()}.md", "text": "x"}])
        self.assertEqual((plan["add"], len(rejected)), ([], 1))
        self.assertIn("letter case", rejected[0]["reason"])


class StoreSafetyTests(JournalCase):
    def stored(self):
        notes = browser_trades()
        data = {"format": "msn-browser-journal", "version": 1, "last_backup_at": None,
                "notes": {k: v | {"rev": 1} for k, v in notes.items()}}
        return sorted(notes), notes, json.dumps(data)

    def run_store(self, raw, steps, **extra):
        initial = {} if raw is None else {KEY: raw}
        return js("store", initial=initial, steps=steps, **extra)

    def test_starts_empty(self):
        out = self.run_store(None, [["read"]])
        self.assertEqual(out["results"][0]["data"]["notes"], {})
        self.assertEqual(out["items"], {})

    def test_never_overwrites_an_existing_or_newer_note(self):
        (a, b), notes, raw = self.stored()
        meta, text = notes[a]["meta"], "new text"
        out = self.run_store(raw, [
            ["add", a, meta, text], ["add", a.lower(), meta, text],
            ["save", a, 0, meta, text], ["remove", a, 7], ["save", "2026-01-01-GONE-1H", 1, meta, text],
        ])
        self.assertEqual([r["reason"] for r in out["results"]],
                         ["exists", "exists", "changed", "changed", "deleted"])
        self.assertEqual(out["items"][KEY], raw)

        out = self.run_store(raw, [["save", a, 1, meta, "first tab"], ["save", a, 1, meta, "stale tab"]])
        self.assertEqual(out["results"][1]["reason"], "changed")
        self.assertEqual(json.loads(out["items"][KEY])["notes"][a]["markdown"], "first tab")

    def test_a_failed_write_leaves_the_stored_bytes_alone(self):
        (a, b), notes, raw = self.stored()
        meta = notes[a]["meta"]
        new = {"id": "2026-04-01-NEW-1H", "meta": meta | {"id": "2026-04-01-NEW-1H"}, "markdown": "n"}
        out = self.run_store(raw, [
            ["fail", True], ["add", new["id"], new["meta"], "n"], ["save", a, 1, meta, "x"], ["remove", a, 1],
            ["applyImport", [new], [{"id": a, "rev": 1, "meta": meta, "markdown": "x"}]],
            ["markBackup", NOW], ["setDraft", a, {}],
        ])
        self.assertEqual([r["reason"] for r in out["results"][1:6]], ["write"] * 5)
        self.assertIs(out["results"][6], False)
        self.assertEqual(out["items"], {KEY: raw})

    def test_import_is_all_or_nothing(self):
        (a, b), notes, raw = self.stored()
        meta = notes[a]["meta"]
        new = {"id": "2026-04-01-NEW-1H", "meta": meta | {"id": "2026-04-01-NEW-1H"}, "markdown": "n"}
        stale = {"id": b, "rev": 99, "meta": notes[b]["meta"], "markdown": "x"}
        out = self.run_store(raw, [["applyImport", [new], [{"id": a, "rev": 1, "meta": meta, "markdown": "x"}, stale]]])
        self.assertEqual((out["results"][0]["reason"], out["results"][0]["ids"]), ("changed", [b]))
        self.assertEqual(out["items"][KEY], raw)

    def test_unreadable_or_newer_data_is_never_written_over(self):
        (a, _), notes, raw = self.stored()
        meta = notes[a]["meta"]
        newer = raw.replace('"version": 1', '"version": 2')
        broken_record = raw.replace('"rev": 1', '"rev": "one"', 1)
        for label, bad, reason in (("cut off", raw[:50], "damaged"), ("other", '{"a":1}', "damaged"),
                                   ("record", broken_record, "damaged"), ("newer", newer, "newer")):
            with self.subTest(label):
                out = self.run_store(bad, [["read"], ["add", "2026-04-01-NEW-1H", meta, "x"],
                                           ["save", a, 1, meta, "x"], ["applyImport", [], []]])
                self.assertEqual([r["reason"] for r in out["results"]], [reason] * 4)
                self.assertEqual(out["items"], {KEY: bad})

        out = self.run_store(raw[:50], [["fail", True], ["setAside"], ["fail", False], ["setAside"], ["read"]])
        self.assertEqual(out["results"][1]["reason"], "write")
        self.assertEqual(out["items"], {f"{KEY}.damaged-2026-03-12T00:00:00.000000Z": raw[:50]})
        self.assertEqual(out["results"][4]["data"]["notes"], {})
        self.assertEqual(self.run_store(newer, [["setAside"]])["items"], {KEY: newer})

    def test_nothing_is_written_that_could_not_be_read_back(self):
        (a, _), notes, raw = self.stored()
        meta = notes[a]["meta"]
        long_tag = meta | {"tags": ["x" * 201]}
        other = "2026-04-01-NEW-1H"
        out = self.run_store(raw, [
            ["save", a, 1, long_tag, "x"], ["save", a, 1, meta, "x" * 200001],
            ["add", other, long_tag | {"id": other}, "x"],
            ["applyImport", [{"id": other, "meta": long_tag | {"id": other}, "markdown": "x"}], []], ["read"],
        ])
        self.assertEqual([r["reason"] for r in out["results"][:4]], ["invalid"] * 4)
        self.assertTrue(out["results"][4]["ok"])
        self.assertEqual(out["items"], {KEY: raw})

    def test_a_stale_tab_cannot_overwrite_a_deleted_and_recreated_note(self):
        (a, _), notes, raw = self.stored()
        meta = notes[a]["meta"]
        out = self.run_store(raw, [["remove", a, 1], ["add", a, meta, "recreated"], ["save", a, 1, meta, "stale tab"]])
        self.assertEqual(out["results"][2]["reason"], "changed")
        self.assertEqual(json.loads(out["items"][KEY])["notes"][a]["markdown"], "recreated")

    def test_a_draft_that_cannot_be_written_is_held_while_the_page_is_open(self):
        draft = {"form": {}, "baseMeta": {}, "markdown": "typed", "baseMarkdown": "", "baseRev": 1}
        out = self.run_store(None, [["fail", True], ["setDraft", "a", draft], ["getDraft", "a"], ["hasHeldDrafts"],
                                    ["clearDraft", "a"], ["getDraft", "a"], ["hasHeldDrafts"]])
        results = out["results"]
        self.assertEqual((results[1], results[2], results[3]), (False, draft, True))
        self.assertEqual((results[5], results[6]), (None, False))

    def test_unreadable_drafts_are_copied_before_being_written_over(self):
        drafts_key = f"{KEY}.drafts"
        out = js("store", initial={drafts_key: "{cut off"}, steps=[["setDraft", "a", {}]])
        self.assertEqual(out["items"][f"{drafts_key}.damaged-2026-03-12T00:00:00.000000Z"], "{cut off")
        self.assertEqual(json.loads(out["items"][drafts_key]), {"a": {}})

    def test_blocked_storage_is_reported(self):
        out = self.run_store(None, [["read"], ["add", "a", {}, "x"], ["setDraft", "a", {}]], blocked=True)
        self.assertEqual([out["results"][0]["reason"], out["results"][1]["reason"], out["results"][2]],
                         ["unavailable", "unavailable", False])


class JournalPageTests(unittest.TestCase):
    """The page stays static, offline, and apart from the sample."""

    def code(self, name):
        return re.sub(r"/\*.*?\*/|(?m:^\s*//.*$)", "", (SITE / name).read_text(), flags=re.S)

    def test_same_strict_csp_as_the_sample_page(self):
        def csp(name):
            return re.search(r'Content-Security-Policy" content="([^"]+)"', (SITE / name).read_text()).group(1)
        self.assertEqual(csp("journal.html"), csp("index.html"))

    def test_assets_are_local_and_the_sample_is_not_loaded(self):
        html = (SITE / "journal.html").read_text()
        for attr in re.findall(r'\b(?:src|href)="([^"]+)"', html):
            self.assertTrue(attr.startswith(("./", "data:")), attr)
        self.assertNotIn("sample.js", html)
        self.assertNotIn("MSN_SAMPLE", "".join(self.code(n) for n in JOURNAL_SCRIPTS))
        self.assertNotRegex((SITE / "journal.css").read_text(), r"url\(|@import|https?://")
        self.assertIn('href="./journal.html"', (SITE / "index.html").read_text())

    def test_no_network_apis_and_only_the_store_touches_storage(self):
        network = r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|navigator\.serviceWorker)\b"
        storage = r"\b(localStorage|sessionStorage|indexedDB|document\.cookie)\b"
        markup = r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function"
        for name in JOURNAL_SCRIPTS:
            with self.subTest(name):
                self.assertNotRegex(self.code(name), network)
                self.assertNotRegex(self.code(name), markup)
                if name != "journal-store.js":
                    self.assertNotRegex(self.code(name), storage)

    def test_backup_format_is_documented(self):
        text = (ROOT / "docs" / "browser-journal.md").read_text()
        for needed in ("msn-browser-backup", '"version": 1', "msn-journal-backup-", "msn import --from"):
            self.assertIn(needed, text)


if __name__ == "__main__":
    unittest.main()
