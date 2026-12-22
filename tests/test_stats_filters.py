"""Tests for `msn stats --tag/--from/--to` (#19).

Fictional data in temporary directories only.
"""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

from msn import cli, store  # noqa: E402

WEEK = ["--from", "2026-03-09", "--to", "2026-03-15"]


def _meta(note_id, closed_at, result=None, realized_r=None, tags=(), status="closed"):
    meta = store._default_meta(note_id, symbol="DEMO", timeframe="4H", template="minimal")
    meta["status"] = status
    meta["pnl"]["result"] = result
    meta["pnl"]["realized_r"] = realized_r
    meta["tags"] = list(tags)
    meta["closed_at"] = closed_at
    meta["created_at"] = meta["updated_at"] = "2026-03-10T12:00:00Z"
    return meta


class _Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.notes = Path(tmp.name)
        saved = (store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR)
        self.addCleanup(self._restore, saved)
        store.NOTES_DIR = cli.NOTES_DIR = self.notes
        store.STORE_FILE = self.notes / ".msn.json"

    @staticmethod
    def _restore(saved):
        store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR = saved

    def seed(self, *metas):
        for m in metas:
            (self.notes / f"{m['id']}.md").write_text("# fictional\n")
        store.save_store({"version": 1, "notes": {m["id"]: m for m in metas}})

    def run_stats(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["msn", "stats", *args]), contextlib.redirect_stdout(out):
            cli.main()
        return out.getvalue()


class TagFilterTests(_Isolated):
    def setUp(self):
        super().setUp()
        self.seed(
            _meta("a", "2026-03-10T10:00:00Z", "win", 2.0, ["breakout", "london"]),
            _meta("b", "2026-03-11T10:00:00Z", "loss", -1.0, ["breakout"]),
            _meta("c", "2026-03-11T11:00:00Z", "loss", -1.0, ["Breakout"]),
            _meta("d", "2026-03-11T12:00:00Z", "loss", -1.0, ["breakout-retest"]),
            _meta("e", "2026-03-11T13:00:00Z", "loss", -1.0),
            _meta("f", "2026-03-11T14:00:00Z", "win", 9.0, ["breakout"], status="paper"),
        )

    def test_tag_matches_one_whole_tag_case_sensitively_and_closed_only(self):
        stats = store.get_stats(tag="breakout")
        self.assertEqual(stats["closed_notes"], 2)
        self.assertEqual(stats["total_notes"], 2)
        self.assertEqual(stats["performance"]["expectancy"], 0.5)
        self.assertEqual(stats["performance"]["win_rate"], 50.0)

    def test_tag_and_dates_must_both_match(self):
        stats = store.get_stats(tag="breakout", date_from=date(2026, 3, 11))
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["performance"]["expectancy"], -1.0)

    def test_tag_alone_does_not_need_a_close_date(self):
        self.seed(_meta("g", None, "win", 1.0, ["breakout"]))
        stats = store.get_stats(tag="breakout")
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["undated_closed"], [])

    def test_scalar_tags_value_is_one_whole_tag(self):
        meta = _meta("g", "2026-03-10T10:00:00Z", "win", 1.0)
        meta["tags"] = "breakout-retest"   # what importing `tags: breakout-retest` stores
        self.seed(meta)
        self.assertEqual(store.get_stats(tag="breakout")["closed_notes"], 0)
        self.assertEqual(store.get_stats(tag="breakout-retest")["closed_notes"], 1)

    def test_output(self):
        out = self.run_stats("--tag", "breakout")
        self.assertIn("Tag:               breakout (exact, case-sensitive)", out)
        self.assertIn("Matching trades:   2", out)
        self.assertIn("Expectancy:        +0.50R per trade  (over 2 with realized R)", out)
        self.assertNotIn("Closed (UTC)", out)
        self.assertNotIn("Performance by", out)


class DateFilterTests(_Isolated):
    def test_both_boundaries_are_inclusive(self):
        self.seed(
            _meta("before", "2026-03-08T23:59:59.999999Z", "loss", -1.0),
            _meta("first", "2026-03-09T00:00:00Z", "win", 2.0),
            _meta("last", "2026-03-15T23:59:59.999999Z", "win", 1.0),
            _meta("after", "2026-03-16T00:00:00Z", "loss", -1.0),
        )
        stats = store.get_stats(date_from=date(2026, 3, 9), date_to=date(2026, 3, 15))
        self.assertEqual(stats["closed_notes"], 2)
        self.assertEqual(stats["performance"]["expectancy"], 1.5)

    def test_open_ended_and_single_day_ranges(self):
        self.seed(
            _meta("a", "2026-03-09T12:00:00Z", "win", 1.0),
            _meta("b", "2026-03-10T12:00:00Z", "win", 1.0),
            _meta("c", "2026-03-11T12:00:00Z", "win", 1.0),
        )
        day = date(2026, 3, 10)
        self.assertEqual(store.get_stats(date_from=day)["closed_notes"], 2)
        self.assertEqual(store.get_stats(date_to=day)["closed_notes"], 2)
        self.assertEqual(store.get_stats(date_from=day, date_to=day)["closed_notes"], 1)
        self.assertIn("Matching trades:   1", self.run_stats("--from", "2026-03-10", "--to", "2026-03-10"))

    def test_offsets_are_converted_to_utc_and_naive_times_are_utc(self):
        self.seed(
            _meta("east", "2026-03-16T01:00:00+02:00", "win", 1.0),   # 15th, 23:00 UTC
            _meta("west", "2026-03-08T23:00:00-02:00", "win", 1.0),   # 9th, 01:00 UTC
            _meta("naive", "2026-03-10T12:00:00", "win", 1.0),
            _meta("outside", "2026-03-15T23:00:00-02:00", "win", 1.0),  # 16th UTC
        )
        stats = store.get_stats(date_from=date(2026, 3, 9), date_to=date(2026, 3, 15))
        self.assertEqual(stats["closed_notes"], 3)

    def test_created_and_updated_dates_are_ignored(self):
        meta = _meta("2026-03-10-DEMO-4H", "2026-04-01T10:00:00Z", "win", 1.0)
        self.seed(meta)   # ID, created_at and updated_at are all inside the week
        self.assertIn("Matching trades:   0", self.run_stats(*WEEK))

    def test_missing_or_unreadable_closed_at_is_left_out_and_named(self):
        self.seed(
            _meta("dated", "2026-03-10T10:00:00Z", "win", 2.0),
            _meta("no-date", None, "loss", -1.0),
            _meta("blank", "", "loss", -1.0),
            _meta("junk", "last tuesday", "loss", -1.0),
            _meta("open", None, status="paper"),
        )
        stats = store.get_stats(date_from=date(2026, 3, 9))
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["undated_closed"], ["blank", "junk", "no-date"])
        out = self.run_stats(*WEEK)
        self.assertIn("Left out, no readable closed_at (3):\n  blank\n  junk\n  no-date\n", out)
        self.assertIn("Expectancy:        +2.00R per trade", out)

    def test_numeric_closed_at_does_not_crash_streak_ordering(self):
        self.seed(
            _meta("number", 20260310, "win", 1.0, ["x"]),   # imported bare number
            _meta("text", "2026-03-11T10:00:00Z", "win", 1.0, ["x"]),
        )
        self.assertEqual(store.get_stats()["closed_notes"], 2)
        self.assertEqual(store.get_stats(tag="x")["closed_notes"], 2)
        self.assertEqual(store.get_stats(date_from=date(2026, 3, 9))["undated_closed"], ["number"])

    def test_left_out_notes_respect_the_tag(self):
        self.seed(
            _meta("mine", None, "win", 1.0, ["x"]),
            _meta("other", None, "win", 1.0, ["y"]),
        )
        self.assertEqual(store.get_stats(tag="x", date_to=date(2026, 3, 15))["undated_closed"], ["mine"])


class DenominatorTests(_Isolated):
    def test_missing_r_and_missing_result_have_their_own_denominators(self):
        self.seed(
            _meta("a", "2026-03-10T10:00:00Z", "win", 2.0),
            _meta("b", "2026-03-11T10:00:00Z", "loss", -1.0),
            _meta("c", "2026-03-12T10:00:00Z", "win", None),
            _meta("d", "2026-03-13T10:00:00Z", None, None),
        )
        out = self.run_stats(*WEEK)
        self.assertIn("Closed (UTC):      2026-03-09 to 2026-03-15 (inclusive)", out)
        self.assertIn("Matching trades:   4", out)
        self.assertIn("With realized R:   2", out)
        self.assertIn("Missing R:         2", out)
        self.assertIn("Wins / Losses / BE / no result:  2 / 1 / 0 / 1", out)
        self.assertIn("Win rate:          66.7%  (wins: 2 of 3 with a result)", out)
        self.assertIn("Expectancy:        +0.50R per trade  (over 2 with realized R)", out)

    def test_nothing_to_divide_by_is_na_not_zero(self):
        self.seed(_meta("a", "2026-03-10T10:00:00Z"))
        out = self.run_stats(*WEEK)
        self.assertIn("Win rate:          n/a", out)
        self.assertIn("Expectancy:        n/a", out)
        self.assertNotIn("0.0%", out)

    def test_manual_realized_r_is_used_as_stored(self):
        self.seed()
        (self.notes / "m.md").write_text("# fictional\n")
        store.update_pnl("m", direction="long", entry=100, stop=95, exit=110,
                         realized_r=1.25, result="win")
        store.set_status("m", "closed")
        before = store.STORE_FILE.read_bytes()
        self.assertIn("Expectancy:        +1.25R", self.run_stats("--from", "2000-01-01"))
        self.assertEqual(store.STORE_FILE.read_bytes(), before)

    def test_deleted_note_is_not_counted_or_named(self):
        self.seed(
            _meta("kept", "2026-03-10T10:00:00Z", "win", 2.0, ["x"]),
            _meta("gone", "2026-03-10T10:00:00Z", "loss", -1.0, ["x"]),
            _meta("gone-undated", None, "loss", -1.0, ["x"]),
        )
        (self.notes / "gone.md").unlink()
        (self.notes / "gone-undated.md").unlink()
        stats = store.get_stats(tag="x", date_from=date(2026, 3, 9))
        self.assertEqual(stats["closed_notes"], 1)
        self.assertEqual(stats["performance"]["expectancy"], 2.0)
        self.assertEqual(stats["undated_closed"], [])


class EmptyAndInvalidTests(_Isolated):
    def assert_empty(self, out):
        self.assertIn("Matching trades:   0", out)
        self.assertIn("No closed trades match", out)
        self.assertNotIn("Win rate:", out)
        self.assertNotIn("Expectancy:", out)

    def test_empty_journal(self):
        self.assert_empty(self.run_stats(*WEEK))

    def test_no_match(self):
        self.seed(_meta("a", "2026-03-10T10:00:00Z", "win", 2.0, ["x"]))
        self.assert_empty(self.run_stats("--tag", "nope"))
        self.assert_empty(self.run_stats("--from", "2027-01-01"))

    def test_bad_input_exits_2_without_touching_the_journal(self):
        (self.notes / "hand-written.md").write_text("# fictional\n")   # would be migrated
        for args, message in (
            (["--from", "2026-13-01"], "invalid date"),
            (["--from", "2026-02-30"], "invalid date"),
            (["--from", "2026-3-1"], "invalid date"),
            (["--from", "20260301"], "invalid date"),
            (["--to", "2026-03-01T00:00:00"], "invalid date"),
            (["--to", "2026-03-01\n"], "invalid date"),
            (["--to", "yesterday"], "invalid date"),
            (["--to", ""], "invalid date"),
            (["--tag", ""], "tag must not be empty"),
            (["--tag", "  "], "tag must not be empty"),
            (["--from", "2026-03-15", "--to", "2026-03-09"], "is after --to"),
        ):
            with self.subTest(args=args):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                    self.run_stats(*args)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn(message, err.getvalue())
                self.assertFalse(store.STORE_FILE.exists())


class UnfilteredUnchangedTests(_Isolated):
    # Captured from `msn stats` on main (05ab521) with this same fixture.
    EXPECTED = """
=== Market Structure Notes — Stats (v0.3 analytics) ===

Total notes:      4
By status:        {'closed': 3, 'paper': 1}
Paper notes:      1
Closed notes:     3
By symbol:        {'DEMO': 4}
By template:      {'minimal': 4}

--- Closed Trade Performance ---
Wins / Losses / BE:  2 / 1 / 0
Win rate:            66.7%
Expectancy:          +0.50R per trade  (over 2 trades with realized R)
Avg win:             +2.00R
Avg loss:            -1.00R

--- Performance by Template ---
  minimal             3 closed  |   66.7% win | exp +0.50R

--- Performance by Symbol ---
  DEMO    3 closed  |   66.7% win | exp +0.50R

--- Review Analytics ---
Longest win streak:  2
Longest loss streak: 1
Current streak:      -1  (positive = win streak)

--- Best Performing Templates (by expectancy, min 2 trades with realized R) ---
  minimal             2 scored  |   66.7% win  |  exp +0.50R

"""

    def test_output_and_result_shape_are_unchanged(self):
        self.seed(
            _meta("a", "2026-03-10T10:00:00Z", "win", 2.0, ["x"]),
            _meta("b", "2026-03-11T10:00:00Z", "loss", -1.0),
            _meta("c", None, "win", None),
            _meta("d", None, status="paper"),
        )
        self.assertEqual(self.run_stats(), self.EXPECTED)
        self.assertNotIn("undated_closed", store.get_stats())


if __name__ == "__main__":
    unittest.main()
