"""Regression tests for #13 (duplicate notes overwrite the original) and
#14 (deleted notes still count in statistics).

Fictional data in temporary directories only. The web tests need the `[web]`
extra plus httpx and are skipped without them, like tests/test_web_security.py.
"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from msn import cli, store  # noqa: E402

try:
    from fastapi.testclient import TestClient
    HAVE_WEB = True
except Exception:  # fastapi or httpx missing
    HAVE_WEB = False

WIN_ID = "2026-02-02-TEST-4H"     # closed, +2R
LOSS_ID = "2026-02-03-TEST-1H"    # closed, -1R


class _Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.notes = self.tmp / "notes"
        self.notes.mkdir()
        self._saved = (cli.NOTES_DIR, cli.ROOT, cli.TEMPLATES_DIR, store.NOTES_DIR, store.STORE_FILE)
        shutil.copytree(cli.TEMPLATES_DIR, self.tmp / "templates")
        cli.TEMPLATES_DIR = self.tmp / "templates"
        cli.NOTES_DIR = self.notes
        cli.ROOT = self.tmp
        store.NOTES_DIR = self.notes
        store.STORE_FILE = self.notes / ".msn.json"

    def tearDown(self):
        cli.NOTES_DIR, cli.ROOT, cli.TEMPLATES_DIR, store.NOTES_DIR, store.STORE_FILE = self._saved
        shutil.rmtree(self.tmp)

    def make(self, symbol, timeframe, date="2026-02-02", template="minimal"):
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.create_note(template, symbol, timeframe, date)

    def close_trade(self, note_id, exit_price):
        """Close a fictional long (entry 100, stop 90): exit 120 = +2R win, 90 = -1R loss."""
        store.update_pnl(note_id, direction="long", entry=100, stop=90, exit=exit_price,
                         result="win" if exit_price > 100 else "loss")
        store.set_status(note_id, "closed")

    def store_bytes(self):
        return store.STORE_FILE.read_bytes()


class TestDuplicateCreate(_Isolated):
    """#13"""

    def setUp(self):
        super().setUp()
        self.path = self.make("TEST", "4H")
        self.note_id = "2026-02-02-TEST-4H"
        self.path.write_text("# My own analysis\nKeep this exact text.\n")
        store.update_pnl(self.note_id, direction="long", entry=100, stop=90)
        store.set_status(self.note_id, "paper")
        store.add_tag(self.note_id, "keepme")
        self.meta_before = json.loads(json.dumps(store.get_note_meta(self.note_id)))
        self.store_before = self.store_bytes()

    def assert_original_untouched(self):
        self.assertEqual(self.path.read_text(), "# My own analysis\nKeep this exact text.\n")
        self.assertEqual(store.get_note_meta(self.note_id), self.meta_before)
        self.assertEqual(self.meta_before["status"], "paper")
        self.assertEqual(self.store_bytes(), self.store_before)

    def test_duplicate_is_refused_and_original_preserved(self):
        with self.assertRaises(cli.DuplicateNoteError) as ctx:
            self.make("TEST", "4H", template="wyckoff")
        self.assertIsInstance(ctx.exception, ValueError)
        self.assertEqual(ctx.exception.note_id, self.note_id)
        self.assert_original_untouched()

    def test_symbol_and_timeframe_case_do_not_bypass_the_check(self):
        with self.assertRaises(cli.DuplicateNoteError):
            self.make("test", "4h")
        self.assert_original_untouched()

    def test_message_is_actionable(self):
        with self.assertRaises(cli.DuplicateNoteError) as ctx:
            self.make("TEST", "4H")
        msg = str(ctx.exception)
        self.assertIn(self.note_id, msg)
        self.assertIn("Nothing was changed", msg)
        self.assertIn(f"msn edit {self.note_id}", msg)
        self.assertIn("different --symbol, --timeframe or --date", msg)

    def test_different_symbol_timeframe_or_date_still_create_new_notes(self):
        self.make("DEMO", "4H")
        self.make("TEST", "1D")
        self.make("TEST", "4H", date="2026-02-09")
        names = sorted(p.name for p in self.notes.glob("*.md"))
        self.assertEqual(names, ["2026-02-02-DEMO-4H.md", "2026-02-02-TEST-1D.md",
                                 "2026-02-02-TEST-4H.md", "2026-02-09-TEST-4H.md"])
        for nid in ("2026-02-02-DEMO-4H", "2026-02-02-TEST-1D", "2026-02-09-TEST-4H"):
            self.assertEqual(store.get_note_meta(nid)["status"], "idea")
        # ...and the original is still exactly as it was.
        self.assertEqual(store.get_note_meta(self.note_id), self.meta_before)
        self.assertEqual(self.path.read_text(), "# My own analysis\nKeep this exact text.\n")

    def test_hand_written_note_without_a_record_is_protected_too(self):
        hand = self.notes / "2026-03-01-DEMO-1D.md"
        hand.write_text("written by hand\n")
        before = self.store_bytes()
        with self.assertRaises(cli.DuplicateNoteError):
            self.make("DEMO", "1D", date="2026-03-01")
        self.assertEqual(hand.read_text(), "written by hand\n")
        self.assertEqual(self.store_bytes(), before)

    def test_cli_refuses_with_message_and_nonzero_exit(self):
        argv = ["msn", "new", "--template", "wyckoff", "--symbol", "TEST",
                "--timeframe", "4H", "--date", "2026-02-02"]
        err = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn("already exists", err.getvalue())
        self.assertIn(f"msn edit {self.note_id}", err.getvalue())
        self.assert_original_untouched()

    def test_cli_still_creates_a_different_note(self):
        argv = ["msn", "new", "--template", "minimal", "--symbol", "DEMO",
                "--timeframe", "4H", "--date", "2026-02-02"]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            cli.main()
        self.assertTrue((self.notes / "2026-02-02-DEMO-4H.md").is_file())
        # The store gained a record for the new note, so compare the original's own record.
        self.assertEqual(store.get_note_meta(self.note_id), self.meta_before)
        self.assertEqual(self.path.read_text(), "# My own analysis\nKeep this exact text.\n")


class TestRecreateAfterDelete(_Isolated):
    """A new note must not inherit a deleted note's stale record."""

    def test_recreated_note_starts_fresh_when_a_stale_record_is_left_behind(self):
        path = self.make("TEST", "4H")
        self.close_trade(WIN_ID, 120)
        store.add_tag(WIN_ID, "old-tag")
        path.unlink()  # the old delete path: file gone, record left behind
        self.assertIn(WIN_ID, store.load_store()["notes"])

        self.make("TEST", "4H")  # not a duplicate: the old note no longer exists
        meta = store.get_note_meta(WIN_ID)
        self.assertEqual(meta["status"], "idea")
        self.assertEqual(meta["tags"], [])
        self.assertIsNone(meta["pnl"]["realized_r"])
        self.assertIsNone(meta["pnl"]["result"])
        self.assertFalse(meta.get("closed_at"))
        self.assertEqual(store.get_stats()["closed_notes"], 0)


class TestStatsAfterDelete(_Isolated):
    """#14 at the store level: orphaned records are ignored, never rewritten."""

    def setUp(self):
        super().setUp()
        self.win_path = self.make("TEST", "4H", date="2026-02-02")
        self.loss_path = self.make("TEST", "1H", date="2026-02-03")
        self.close_trade(WIN_ID, 120)
        self.close_trade(LOSS_ID, 90)

    def test_both_closed_notes_count_before_any_delete(self):
        perf = store.get_stats()["performance"]
        self.assertEqual((perf["wins"], perf["losses"]), (1, 1))
        self.assertEqual(perf["expectancy"], 0.5)  # (2 - 1) / 2

    def test_orphaned_record_is_ignored_but_kept(self):
        loss_before = json.loads(json.dumps(store.get_note_meta(LOSS_ID)))
        self.win_path.unlink()  # what the old delete handler left behind

        stats = store.get_stats()
        self.assertEqual(stats["total_notes"], 1)
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["by_symbol"], {"TEST": 1})
        self.assertEqual([m["id"] for m in store.list_notes_meta()], [LOSS_ID])
        self.assertEqual(store.list_notes_meta(status="closed")[0]["id"], LOSS_ID)
        perf = stats["performance"]
        self.assertEqual((perf["wins"], perf["losses"], perf["expectancy"]), (0, 1, -1.0))
        self.assertEqual(store.get_note_meta(LOSS_ID), loss_before)

        # Non-destructive: the orphan is still in the store file.
        self.assertIn(WIN_ID, json.loads(self.store_bytes())["notes"])

    def test_restoring_the_file_brings_the_record_back(self):
        text = self.win_path.read_text()
        self.win_path.unlink()
        self.assertEqual(store.get_stats()["closed_notes"], 1)
        self.win_path.write_text(text)
        self.assertEqual(store.get_stats()["closed_notes"], 2)

    def test_import_recovery_still_works(self):
        """Lost .msn.json + frontmatter export -> `import` restores stats."""
        export = self.tmp / "export"
        export.mkdir()
        for nid in (WIN_ID, LOSS_ID):
            meta = store.get_note_meta(nid)
            (export / f"{nid}.md").write_text(cli._build_yaml_frontmatter(meta) + "\n# body\n")
        store.STORE_FILE.unlink()  # simulate the lost store

        with contextlib.redirect_stdout(io.StringIO()):
            cli.import_notes(str(export))
        perf = store.get_stats()["performance"]
        self.assertEqual((perf["wins"], perf["losses"], perf["expectancy"]), (1, 1, 0.5))

    def test_imported_record_without_a_note_file_is_kept_not_counted(self):
        export = self.tmp / "export"
        export.mkdir()
        ghost = store._default_meta("2026-04-01-DEMO-1D", symbol="DEMO", timeframe="1D", template="minimal")
        ghost["status"] = "closed"
        (export / f"{ghost['id']}.md").write_text(cli._build_yaml_frontmatter(ghost) + "\n")
        with contextlib.redirect_stdout(io.StringIO()):
            cli.import_notes(str(export))

        self.assertIn(ghost["id"], store.load_store()["notes"])       # kept
        self.assertEqual(store.get_stats()["closed_notes"], 2)         # not counted
        (self.notes / f"{ghost['id']}.md").write_text("# restored\n")
        self.assertEqual(store.get_stats()["closed_notes"], 3)         # counted once the note exists


@unittest.skipUnless(HAVE_WEB, "needs the [web] extra and httpx")
class TestWebViewer(_Isolated):
    def setUp(self):
        super().setUp()
        self.client = TestClient(cli.create_app(), base_url="http://localhost")

    # ---- #13 -------------------------------------------------------------
    def test_web_create_duplicate_shows_clear_error_and_keeps_original(self):
        r = self.client.post("/create", data={"template": "minimal", "symbol": "TEST", "timeframe": "4H"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        (path,) = self.notes.glob("*.md")
        note_id = path.stem
        path.write_text("# Original text\n")
        store.set_status(note_id, "paper")
        before = json.loads(json.dumps(store.get_note_meta(note_id)))
        store_before = self.store_bytes()

        r = self.client.post("/create", data={"template": "wyckoff", "symbol": "test", "timeframe": "4h"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 409)
        self.assertIn("That note already exists", r.text)
        self.assertIn(note_id, r.text)
        self.assertIn(f'href="/edit/{note_id}.md"', r.text)  # explicit next step: open it
        self.assertEqual(path.read_text(), "# Original text\n")
        self.assertEqual(store.get_note_meta(note_id), before)
        self.assertEqual(before["status"], "paper")
        self.assertEqual(self.store_bytes(), store_before)

        # A different symbol or timeframe still works.
        for sym, tf in (("DEMO", "4H"), ("TEST", "1D")):
            r = self.client.post("/create", data={"template": "minimal", "symbol": sym, "timeframe": tf},
                                 follow_redirects=False)
            self.assertEqual(r.status_code, 303, (sym, tf))
        self.assertEqual(len(list(self.notes.glob("*.md"))), 3)
        self.assertEqual(path.read_text(), "# Original text\n")

    # ---- #14 -------------------------------------------------------------
    def _two_closed_notes(self):
        self.make("TEST", "4H", date="2026-02-02")
        self.make("TEST", "1H", date="2026-02-03")
        self.close_trade(WIN_ID, 120)
        self.close_trade(LOSS_ID, 90)

    def test_web_delete_removes_note_from_listing_totals_and_closed_stats(self):
        self._two_closed_notes()
        survivor = self.notes / f"{LOSS_ID}.md"
        survivor.write_text("# surviving note\n")
        survivor_meta = json.loads(json.dumps(store.get_note_meta(LOSS_ID)))

        home = self.client.get("/")
        self.assertIn(WIN_ID, home.text)
        self.assertIn(LOSS_ID, home.text)
        self.assertEqual(store.get_stats()["performance"]["expectancy"], 0.5)

        r = self.client.get(f"/delete/{WIN_ID}.md", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertFalse((self.notes / f"{WIN_ID}.md").exists())

        stats = store.get_stats()
        self.assertEqual(stats["total_notes"], 1)
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["by_status"], {"closed": 1})
        perf = stats["performance"]
        self.assertEqual((perf["wins"], perf["losses"], perf["expectancy"]), (0, 1, -1.0))
        self.assertEqual([m["id"] for m in store.list_notes_meta()], [LOSS_ID])
        self.assertEqual(store.list_notes_meta(symbol="TEST", status="closed")[0]["id"], LOSS_ID)

        # The surviving note and its outcome are unchanged.
        self.assertEqual(store.get_note_meta(LOSS_ID), survivor_meta)
        self.assertEqual(survivor.read_text(), "# surviving note\n")
        self.assertEqual(survivor_meta["pnl"]["realized_r"], -1.0)
        self.assertEqual(survivor_meta["status"], "closed")

        # The viewer no longer lists the deleted note, and the delete removed its record.
        home = self.client.get("/")
        self.assertNotIn(WIN_ID, home.text)
        self.assertIn(LOSS_ID, home.text)
        self.assertNotIn(WIN_ID, json.loads(self.store_bytes())["notes"])
        self.assertIn(LOSS_ID, json.loads(self.store_bytes())["notes"])

    def test_web_delete_then_create_same_id_starts_fresh(self):
        self._two_closed_notes()
        self.client.get(f"/delete/{WIN_ID}.md", follow_redirects=False)
        self.make("TEST", "4H", date="2026-02-02")
        meta = store.get_note_meta(WIN_ID)
        self.assertEqual((meta["status"], meta["tags"]), ("idea", []))
        self.assertIsNone(meta["pnl"]["result"])
        self.assertEqual(store.get_stats()["closed_notes"], 1)

    def test_web_delete_of_a_missing_note_changes_nothing(self):
        self._two_closed_notes()
        # a pre-existing orphan record (note file already gone) is not touched either
        ghost = store._default_meta("2026-05-05-DEMO-1D", symbol="DEMO", timeframe="1D", template="minimal")
        s = store.load_store()
        s["notes"][ghost["id"]] = ghost
        store.save_store(s)
        before = self.store_bytes()
        for name in ("2026-09-09-NONE-1D.md", f"{ghost['id']}.md"):
            r = self.client.get(f"/delete/{name}", follow_redirects=False)
            self.assertEqual(r.status_code, 303)
        self.assertEqual(self.store_bytes(), before)
        self.assertEqual(store.get_stats()["closed_notes"], 2)

    def test_web_home_ignores_legacy_orphans(self):
        self._two_closed_notes()
        (self.notes / f"{WIN_ID}.md").unlink()  # legacy: deleted before this fix
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn(WIN_ID, home.text)
        self.assertIn(LOSS_ID, home.text)


if __name__ == "__main__":
    unittest.main()
