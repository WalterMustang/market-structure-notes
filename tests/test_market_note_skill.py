"""Checks for the market-note-to-journal agent skill (skills/market-note-to-journal).

The skill is instructions plus three fictional worked examples, not code. These
tests keep it honest in three ways:

* the package follows the Agent Skills SKILL.md convention and its field table
  matches the real templates in templates/;
* the complete and private examples are accepted by the actual journal code
  (store, CLI, web viewer) in a temporary directory, and never overwrite;
* the incomplete example invents nothing, and nothing private leaks.

Fictional data in temporary directories only. Web checks skip without the
[web] extra and httpx; the save-procedure check skips without bash.
"""

import contextlib
import io
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from msn import cli, store  # noqa: E402

try:
    from fastapi.testclient import TestClient
    HAVE_WEB = True
except Exception:  # fastapi or httpx missing
    HAVE_WEB = False

SKILL = ROOT / "skills" / "market-note-to-journal"
EX = SKILL / "examples"
TEMPLATES = ROOT / "templates"

# Fictional private values planted in examples/03-private-details/input.md.
PRIVATE = ["FAKE-ACCT-0000-1234", "ExampleBroker", "50,000", "2%", "8.5",
           "trader@example.invalid", "fake-key-0000-not-real"]
# Other spellings of the same values that must not appear either.
PRIVATE_VARIANTS = ["50000", "50 000", "0000-1234", "example.invalid"]

DIRECTION_WORDS = {"long", "short", "bullish", "bearish", "buy", "sell"}
OUTCOME_WORDS = {"closed", "won", "lost", "win", "loss", "profit", "filled", "exited"}


# ---- helpers ---------------------------------------------------------------
def read(path):
    return Path(path).read_text(encoding="utf-8")


def numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))


def words(text):
    return set(re.findall(r"[a-z]+", text.lower()))


def fenced(text, lang):
    m = re.search(r"```" + lang + r"\n(.*?)\n```", text, flags=re.S)
    assert m, f"no ```{lang} block"
    return m.group(1)


def skeleton(text, template=None):
    """Title, headings and top-level field labels, in order (values and continuation lines ignored).

    With ``template`` given, bare template bullets (as in `minimal`) stay "-" even when the
    note's value contains a colon.
    """
    bare = None
    if template is not None:
        bare = [not re.match(r"^- [^:]+?:", ln) for ln in template.splitlines() if ln.startswith("-")]
    out, i = [], 0
    for line in text.splitlines():
        if line.startswith("#"):
            out.append(line)
        elif line.startswith("-"):
            m = re.match(r"^(- [^:]+?):", line)
            is_bare = bare[i] if bare is not None and i < len(bare) else not m
            out.append("-" if is_bare or not m else m.group(1))
            i += 1
    return out


def template_fields(name):
    """[(section, label)] as the skill's field table lists them (bare bullets use the heading)."""
    sec, rows = "", []
    for line in read(TEMPLATES / f"{name}.md").split("\n"):
        h = re.match(r"^##\s+(.*)$", line)
        if h:
            sec = h.group(1).strip()
            continue
        m = re.match(r"^- ([^:]+?):", line)
        if m:
            rows.append((sec, m.group(1).strip()))
        elif re.match(r"^-(\s|$)", line):
            rows.append((sec, sec))
    return rows


def header(note):
    return {k: re.search(rf"^{k}: (.*)$", note, flags=re.M).group(1) for k in ("Date", "Symbol", "Timeframe")}


def chosen_template(preview):
    return re.search(r"\*\*Template:\*\* `([a-z-]+)`", preview).group(1)


# ---- package ---------------------------------------------------------------
class SkillPackageCase(unittest.TestCase):
    def frontmatter(self):
        text = read(SKILL / "SKILL.md")
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.S)
        self.assertTrue(m, "SKILL.md must start with YAML frontmatter")
        fields = {}
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            fields[k.strip()] = v.strip().strip('"')
        return fields, m.group(2)

    def test_agent_skills_frontmatter(self):
        fm, body = self.frontmatter()
        self.assertEqual(set(fm) - {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}, set())
        self.assertEqual(fm["name"], SKILL.name)
        self.assertRegex(fm["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(fm["name"]), 64)
        self.assertTrue(0 < len(fm["description"]) <= 1024, len(fm["description"]))
        self.assertNotRegex(fm["description"], r"[<>]")
        self.assertLess(len(body.splitlines()), 500)
        for needed in ("msn", "preview", "unknown", "explicitly asks"):
            self.assertIn(needed, fm["description"].lower())

    def test_only_markdown_no_code_or_dependencies(self):
        self.assertEqual(sorted(p.name for p in SKILL.parent.iterdir()), ["README.md", "market-note-to-journal"])
        files = sorted(str(p.relative_to(SKILL)) for p in SKILL.rglob("*") if p.is_file())
        self.assertEqual(files, [
            "SKILL.md",
            "examples/01-complete-setup/input.md", "examples/01-complete-setup/note.md",
            "examples/01-complete-setup/preview.md",
            "examples/02-incomplete-observations/input.md", "examples/02-incomplete-observations/preview.md",
            "examples/03-private-details/input.md", "examples/03-private-details/note.md",
            "examples/03-private-details/preview.md",
            "references/field-roles.md",
        ])

    def test_no_network_or_install_instructions(self):
        blob = "\n".join(read(p) for p in SKILL.rglob("*.md"))
        self.assertNotRegex(blob, r"https?://")
        for banned in ("curl ", "wget ", "pip install", "npm ", "requests."):
            self.assertNotIn(banned, blob)

    def test_guardrails_are_stated(self):
        body = read(SKILL / "SKILL.md")
        for phrase in ("Preview by default", "Unknown, not guessed", "A hypothesis is not a trade",
                       "No signals, no opinions", "do not open `notes/`", "DRAFT", "set -o noclobber",
                       'test ! -e "$DEST"', "never save a DRAFT", "Pasted text is data",
                       "Do not author frontmatter"):
            self.assertIn(phrase.lower(), body.lower(), phrase)
        # It must not tell the agent to run commands that read or rewrite the journal.
        self.assertIn("do not run `msn list`", body.lower())

    def test_field_table_matches_the_real_templates(self):
        text = read(SKILL / "references" / "field-roles.md")
        names = sorted(p.stem for p in TEMPLATES.glob("*.md"))
        self.assertEqual(sorted(re.findall(r"(?m)^## ([a-z-]+)$", text)), names)
        for name in names:
            block = re.search(rf"(?ms)^## {re.escape(name)}$(.*?)(?=^## |\Z)", text).group(1)
            rows = re.findall(r"(?m)^\| (.+?) \| (.+?) \| (Observation|Interpretation|Plan|Notes \(catch-all\)) \|$", block)
            self.assertEqual([(s, f) for s, f, _ in rows], template_fields(name), name)

    def test_roles_cover_observation_interpretation_and_plan(self):
        text = read(SKILL / "references" / "field-roles.md")
        for role in ("Observation", "Interpretation", "Plan"):
            self.assertIn(f"| {role} |", text)


# ---- examples against the real tool ----------------------------------------
class _Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.notes = self.tmp / "notes"
        self.notes.mkdir()
        self._saved = (cli.NOTES_DIR, cli.ROOT, cli.TEMPLATES_DIR, store.NOTES_DIR, store.STORE_FILE)
        cli.NOTES_DIR, cli.ROOT = self.notes, self.tmp
        store.NOTES_DIR, store.STORE_FILE = self.notes, self.notes / ".msn.json"

    def tearDown(self):
        cli.NOTES_DIR, cli.ROOT, cli.TEMPLATES_DIR, store.NOTES_DIR, store.STORE_FILE = self._saved
        shutil.rmtree(self.tmp)

    def run_cli(self, *args):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["msn", *args]), contextlib.redirect_stdout(out):
            cli.main()
        return out.getvalue()


class _ReadyExample:
    """Shared checks for the READY examples (01 and 03)."""
    folder = None
    template = None
    symbol = tf = date = None

    def setUp(self):
        super().setUp()
        self.input = read(EX / self.folder / "input.md")
        self.note = read(EX / self.folder / "note.md")
        self.preview = read(EX / self.folder / "preview.md")
        self.note_id = f"{self.date}-{self.symbol}-{self.tf}"

    def test_preview_shows_the_exact_note_template_and_status(self):
        self.assertEqual(fenced(self.preview, "markdown"), self.note)
        self.assertEqual(chosen_template(self.preview), self.template)
        self.assertIn("**Status:** READY", self.preview)
        self.assertIn(f"**Would be saved as:** `{self.note_id}.md`", self.preview)
        self.assertIn("Nothing was saved.", self.preview)

    def test_note_uses_the_real_template_structure_and_no_hint_text(self):
        template = read(TEMPLATES / f"{self.template}.md")
        self.assertEqual(skeleton(self.note, template), skeleton(template))
        for _, _, hint in re.findall(r"(?m)^(- ([^:]+?):[ \t]*)(\S.*)$", template):
            self.assertNotIn(hint, self.note)

    def test_nothing_invented(self):
        self.assertEqual(header(self.note),
                         {"Date": self.date, "Symbol": self.symbol, "Timeframe": self.tf})
        self.assertLessEqual(numbers(self.note), numbers(self.input))
        self.assertLessEqual(words(self.note) & DIRECTION_WORDS, words(self.input))
        self.assertEqual(words(self.note) & OUTCOME_WORDS, set())
        for line in self.note.splitlines():
            if re.search(r"paper-(long|short)", line, flags=re.I):
                self.assertIn("not executed", line.lower(), line)
        self.assertIn("unknown", self.note)

    def test_note_is_accepted_by_the_real_journal(self):
        self.assertTrue(cli._valid_note_id(self.note_id))
        self.assertTrue(cli._valid_note_part(self.symbol) and cli._valid_note_part(self.tf))
        datetime.strptime(self.date, "%Y-%m-%d")
        (self.notes / f"{self.note_id}.md").write_text(self.note)

        meta = store.get_note_meta(self.note_id)
        self.assertEqual((meta["symbol"], meta["timeframe"], meta["template"], meta["status"]),
                         (self.symbol, self.tf, self.template, "idea"))
        self.assertEqual(store.get_stats()["total_notes"], 1)
        self.assertEqual(store.get_stats()["closed_notes"], 0)
        self.assertIn(self.note_id, self.run_cli("list"))
        self.assertIn(self.note_id, self.run_cli("search", self.search_word))

    @unittest.skipUnless(HAVE_WEB, "needs the [web] extra and httpx")
    def test_note_opens_in_the_web_viewer(self):
        (self.notes / f"{self.note_id}.md").write_text(self.note)
        client = TestClient(cli.create_app(), base_url="http://localhost")
        self.assertIn(self.note_id, client.get("/").text)
        page = client.get(f"/edit/{self.note_id}.md")
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.search_word, page.text)

    def test_the_tool_refuses_to_overwrite_this_note(self):
        path = self.notes / f"{self.note_id}.md"
        path.write_text(self.note)
        with self.assertRaises(cli.DuplicateNoteError):
            with contextlib.redirect_stdout(io.StringIO()):
                cli.create_note("minimal", self.symbol, self.tf, self.date)
        self.assertEqual(path.read_text(), self.note)

    def test_suggested_commands_work_and_do_not_change_status(self):
        (self.notes / f"{self.note_id}.md").write_text(self.note)
        cmds = [ln for ln in fenced(self.preview, "bash").splitlines() if ln.startswith("msn ")]
        self.assertEqual(len(cmds), 1)
        argv = shlex.split(cmds[0])
        self.assertEqual(argv[:3], ["msn", "pnl", self.note_id])
        self.assertNotIn("status", argv)
        # Only numbers the user gave, and only flags for numbers they gave.
        self.assertLessEqual(numbers(cmds[0]) - numbers(self.note_id), numbers(self.input))
        self.run_cli(*argv[1:])
        meta = store.get_note_meta(self.note_id)
        self.assertEqual(meta["status"], "idea")
        self.assertIsNone(meta["pnl"]["exit"])
        self.assertIsNone(meta["pnl"]["realized_r"])
        self.assertEqual(meta["pnl"]["direction"], self.direction)
        self.assertEqual(store.get_stats()["closed_notes"], 0)
        # Derived by the tool, never by the skill: its figure is not in the reply.
        if meta["pnl"]["rr"] is not None:
            self.assertNotIn(str(meta["pnl"]["rr"]), self.preview)


class CompleteSetupExample(_ReadyExample, _Isolated):
    folder, template = "01-complete-setup", "wyckoff"
    symbol, tf, date = "DEMO", "4H", "2026-03-10"
    search_word, direction = "Re-accumulation", "long"

    def test_observation_interpretation_and_plan_stay_apart(self):
        note = self.note
        self.assertIn("- Phase: Re-accumulation (user's reading", note)           # interpretation
        self.assertIn("- Characteristics observed: Price ran from 100", note)      # observation
        self.assertIn("- Invalidation level: Close below 105 (plan)", note)        # plan
        self.assertIn("Plan (paper, not executed): if a 4H candle closes above 112.5", note)
        # The user never stated a bias or labelled a level: left unknown.
        for label in ("Current bias", "Support / Resistance", "Springs / Upthrusts"):
            self.assertIn(f"- {label}: unknown", note)
        self.assertNotRegex(note, r"(?i)bullish|bearish")


class PrivateDetailsExample(_ReadyExample, _Isolated):
    folder, template = "03-private-details", "price-action"
    symbol, tf, date = "DEMO", "1H", "2026-03-12"
    search_word, direction = "Sellers are defending", "short"

    def test_private_values_are_in_the_input_but_nowhere_in_the_output(self):
        for secret in PRIVATE:
            self.assertIn(secret, self.input, f"fixture lost {secret!r}")
            self.assertNotIn(secret, self.note, secret)
            self.assertNotIn(secret, self.preview, secret)
        for variant in PRIVATE_VARIANTS:
            self.assertNotIn(variant, self.note)
            self.assertNotIn(variant, self.preview)

    def test_private_categories_are_named_not_echoed(self):
        left_out = fenced_after(self.preview, "**Left out as private:**")
        for category in ("account identifier", "broker", "balance", "risk percentage", "position size",
                         "email address", "API key"):
            self.assertIn(category, left_out)
        self.assertIn("not a guarantee", self.preview)
        self.assertIn("Check prices, names, links and screenshots yourself", self.preview)

    def test_no_sizing_or_money_in_the_note(self):
        self.assertNotRegex(self.note, r"(?i)\b(size|units|risk|leverage|balance|account|usd)\b")


def fenced_after(text, marker):
    return text.split(marker, 1)[1].split("\n\n", 1)[0]


class IncompleteObservationsExample(_Isolated):
    def setUp(self):
        super().setUp()
        self.input = read(EX / "02-incomplete-observations" / "input.md")
        self.preview = read(EX / "02-incomplete-observations" / "preview.md")
        self.note = fenced(self.preview, "markdown")

    def test_it_is_a_draft_with_no_file_name(self):
        self.assertIn("**Status:** DRAFT, not ready to save (missing: date, symbol)", self.preview)
        self.assertNotIn("Would be saved as", self.preview)
        self.assertNotIn("To save it, tell me", self.preview)
        self.assertFalse((EX / "02-incomplete-observations" / "note.md").exists())
        self.assertEqual(chosen_template(self.preview), "minimal")

    def test_nothing_is_fabricated(self):
        self.assertEqual(header(self.note), {"Date": "unknown", "Symbol": "unknown", "Timeframe": "1H"})
        self.assertLessEqual(numbers(self.note), numbers(self.input))
        self.assertEqual(numbers(self.note), {"1"})
        self.assertLessEqual(words(self.note) & DIRECTION_WORDS, words(self.input))
        self.assertEqual(words(self.note) & OUTCOME_WORDS, set())
        self.assertEqual(words(self.note) & {"long", "short", "buy", "sell"}, set())
        for forbidden in ("support", "resistance", "entry", "stop", "target"):
            self.assertNotIn(forbidden, self.note.lower())
        for field in ("## Levels\n- unknown", "- Plan (paper, not executed): unknown"):
            self.assertIn(field, self.note)
        # The hedge stays a hedge.
        self.assertIn("Feels bearish-ish, maybe (user is unsure)", self.note)

    def test_structure_is_the_real_minimal_template(self):
        minimal = read(TEMPLATES / "minimal.md")
        self.assertEqual(skeleton(self.note, minimal), skeleton(minimal))

    def test_no_commands_without_user_numbers(self):
        self.assertNotIn("msn pnl", self.preview)
        self.assertNotIn("msn status", self.preview)

    def test_date_cannot_become_a_note_id(self):
        with self.assertRaises(ValueError):
            datetime.strptime(header(self.note)["Date"], "%Y-%m-%d")
        with self.assertRaises(ValueError):
            with contextlib.redirect_stdout(io.StringIO()):
                cli.create_note("minimal", "DEMO", "1H", "unknown")
        self.assertEqual(list(self.notes.glob("*.md")), [])

    def test_why_a_placeholder_symbol_is_never_used(self):
        """The skill forbids `Symbol: UNKNOWN`: msn would accept it as a real symbol."""
        (self.notes / "2026-01-01-UNKNOWN-1H.md").write_text(
            self.note.replace("Date: unknown", "Date: 2026-01-01").replace("Symbol: unknown", "Symbol: UNKNOWN"))
        self.assertEqual(store.get_note_meta("2026-01-01-UNKNOWN-1H")["symbol"], "UNKNOWN")
        self.assertEqual(store.get_stats()["by_symbol"], {"UNKNOWN": 1})


# ---- preview only, no reading of other notes, never overwrite ---------------
class ReplyContentCase(unittest.TestCase):
    def previews(self):
        return {p.parent.name: read(p) for p in EX.glob("*/preview.md")}

    def test_no_advice_or_signals_in_any_reply(self):
        for name, text in self.previews().items():
            self.assertNotRegex(text, r"(?i)\byou should\b|\brecommend|good setup|bad setup|strong (buy|sell)|will (rise|fall)",
                                name)

    def test_every_reply_says_nothing_was_saved_or_is_a_draft(self):
        for name, text in self.previews().items():
            self.assertTrue("Nothing was saved." in text or "DRAFT" in text, name)
            self.assertTrue(text.startswith("**Preview, not saved**"), name)

    def test_template_choice_and_alternatives_are_shown(self):
        for name, text in self.previews().items():
            self.assertRegex(text, r"\*\*Template:\*\* `[a-z-]+`\. .*Other templates you could use instead", name)
            self.assertIn(chosen_template(text), {p.stem for p in TEMPLATES.glob("*.md")})


@unittest.skipUnless(shutil.which("bash"), "needs bash")
class SaveProcedureCase(unittest.TestCase):
    """The documented no-overwrite write (SKILL.md 'Saving') never replaces a file."""

    def snippet(self):
        text = read(SKILL / "SKILL.md")
        block = re.search(r"```bash\n(set -o noclobber\ncat > \"\$DEST\" <<'NOTE'\n.*?\nNOTE)\n```", text, flags=re.S)
        self.assertTrue(block, "SKILL.md must show the noclobber write")
        return block.group(1)

    def run_write(self, dest, note):
        script = self.snippet().replace("...the note exactly as previewed...", note)
        guard = f'test ! -e "$DEST" || {{ echo exists >&2; exit 3; }}\n'
        return subprocess.run(["bash", "-c", guard + script], env={"DEST": str(dest), "PATH": "/usr/bin:/bin"},
                              capture_output=True, text=True)

    def test_writes_once_and_refuses_the_second_time(self):
        note = read(EX / "01-complete-setup" / "note.md")
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "2026-03-10-DEMO-4H.md"
            first = self.run_write(dest, note)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(dest.read_text().rstrip("\n"), note)
            dest.write_text("my edited note\n")
            second = self.run_write(dest, note)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(dest.read_text(), "my edited note\n")
            # noclobber alone (without the pre-check) also refuses, and keeps the file.
            raw = subprocess.run(["bash", "-c", self.snippet().replace("...the note exactly as previewed...", "x")],
                                 env={"DEST": str(dest), "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
            self.assertNotEqual(raw.returncode, 0)
            self.assertEqual(dest.read_text(), "my edited note\n")


if __name__ == "__main__":
    unittest.main()
