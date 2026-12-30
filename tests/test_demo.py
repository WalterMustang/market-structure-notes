"""Checks for the static "Try a sample journal" demo (demo/site).

The demo is a separate, dependency-free page. These tests make sure what it
exports is what the real tool writes and reads, and that the page stays
static, offline and Pages-safe. Node is needed for the export tests (it is on
GitHub's ubuntu runners); they skip without it.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from msn import cli, store

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
SITE = DEMO / "site"
WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"
NODE = shutil.which("node")


def _load_build():
    spec = importlib.util.spec_from_file_location("demo_build", DEMO / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = _load_build()


class DemoExportCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not NODE:
            raise unittest.SkipTest("node not installed")
        # templates.js is generated, never committed: build it for the test.
        cls._tmp = tempfile.TemporaryDirectory()
        cls._generated = SITE / "templates.js"
        cls._had = cls._generated.exists()
        cls._generated.write_text(build.render_templates_js(), encoding="utf-8")
        run = subprocess.run([NODE, str(DEMO / "e2e" / "export.mjs")],
                             capture_output=True, text=True, check=True, cwd=cls._tmp.name)
        cls.out = json.loads(run.stdout)

    @classmethod
    def tearDownClass(cls):
        if not cls._had:
            cls._generated.unlink(missing_ok=True)
        cls._tmp.cleanup()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        notes = Path(self._tmp.name) / "notes"
        notes.mkdir()
        self._orig = (store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR, cli.ROOT)
        store.NOTES_DIR, store.STORE_FILE = notes, notes / ".msn.json"
        cli.NOTES_DIR, cli.ROOT = notes, Path(self._tmp.name)
        self.notes = notes

    def tearDown(self):
        store.NOTES_DIR, store.STORE_FILE, cli.NOTES_DIR, cli.ROOT = self._orig
        self._tmp.cleanup()

    def test_demo_templates_are_real_templates(self):
        self.assertEqual(set(self.out["sample"]), set(build.DEMO_TEMPLATES))
        self.assertTrue(set(build.DEMO_TEMPLATES) <= set(cli.list_templates()))

    def test_untouched_template_matches_msn_new_byte_for_byte(self):
        """Same date/symbol/timeframe through the demo and through `msn new`."""
        for name in build.DEMO_TEMPLATES:
            with self.subTest(template=name):
                cli.create_note(name, "sol", "15m", "2026-03-02")
                note = self.notes / "2026-03-02-SOL-15M.md"
                self.assertEqual(self.out["blank"][name], note.read_text())
                note.unlink()  # `msn new` refuses to reuse an ID, so clear it for the next template
                store.delete_note_meta("2026-03-02-SOL-15M")

    def test_sample_covers_every_field(self):
        for name in build.DEMO_TEMPLATES:
            with self.subTest(template=name):
                self.assertEqual(sorted(self.out["fieldIds"][name]), sorted(self.out["sampleIds"][name]))

    def test_sample_keeps_template_structure(self):
        """Sample export has exactly the template's headings and field labels, in order."""
        def skeleton(text):
            return [re.sub(r"^(- [^:]+:|-).*$", r"\1", ln) for ln in text.splitlines()
                    if ln.startswith(("#", "-"))]
        for name in build.DEMO_TEMPLATES:
            with self.subTest(template=name):
                self.assertEqual(skeleton(self.out["sample"][name]["markdown"]),
                                 skeleton(cli.load_template(name)))

    def test_sample_is_clearly_fictional(self):
        for name in build.DEMO_TEMPLATES:
            md = self.out["sample"][name]["markdown"]
            self.assertIn("Invented example", md)

    def test_exports_are_read_by_the_real_tool(self):
        """Drop each sample export into notes/ and let the tool's own code read it."""
        for name in build.DEMO_TEMPLATES:
            sample = self.out["sample"][name]
            (self.notes / sample["filename"]).write_text(sample["markdown"])
            with self.subTest(template=name):
                note_id = sample["filename"][:-3]
                meta = store.get_note_meta(note_id)
                self.assertIsNotNone(meta, "tool did not pick up the exported note")
                self.assertEqual((meta["symbol"], meta["timeframe"]), ("BTC", "4H"))
                self.assertEqual(meta["template"], name)
                self.assertEqual(meta["status"], "idea")
                self.assertTrue(cli._valid_note_id(note_id))
                self.assertIsNotNone(cli._note_file_exact(note_id))
                # `msn export json` reads the symbol with this regex.
                self.assertEqual(re.search(r"Symbol:\s*([A-Z0-9]+)", sample["markdown"]).group(1), "BTC")
            (self.notes / sample["filename"]).unlink()
            (self.notes / ".msn.json").unlink(missing_ok=True)

    def test_exports_are_read_by_the_web_viewer(self):
        try:
            from fastapi.testclient import TestClient
        except ImportError:
            self.skipTest("web extra not installed")
        sample = self.out["sample"]["wyckoff"]
        (self.notes / sample["filename"]).write_text(sample["markdown"])
        client = TestClient(cli.create_app(), base_url="http://127.0.0.1:8765")
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(sample["filename"][:-3], home.text)
        edit = client.get(f"/edit/{sample['filename']}")
        self.assertEqual(edit.status_code, 200)
        self.assertIn("Re-accumulation", edit.text)

    def test_typed_text_cannot_change_note_structure(self):
        md = self.out["edge"]["minimal"]
        self.assertEqual([ln for ln in md.splitlines() if ln.startswith("#")],
                         [ln for ln in cli.load_template("minimal").splitlines() if ln.startswith("#")])
        self.assertIn("- line one\n  ## Injected heading\n  - injected bullet\n  {{symbol}}", md)


class DemoStaticCase(unittest.TestCase):
    """The page stays static, offline and relative-path only."""

    def site_files(self):
        return sorted(p.name for p in SITE.iterdir() if p.is_file() and p.name != "templates.js")

    def test_only_demo_assets_are_in_the_published_folder(self):
        self.assertEqual(self.site_files(), [
            "app.js", "core.js", "index.html",
            # the personal journal page (checked in test_browser_journal.py)
            "journal-charts.js", "journal-core.js", "journal-store.js", "journal.css", "journal.html", "journal.js",
            "sample.js", "style.css",
        ])
        self.assertFalse([p for p in SITE.rglob("*") if p.is_dir()])

    def test_generated_templates_file_matches_repo_templates(self):
        text = build.render_templates_js()
        for name in build.DEMO_TEMPLATES:
            self.assertIn(json.dumps((ROOT / "templates" / f"{name}.md").read_text(), ensure_ascii=True)[1:-1], text)
        self.assertIn("demo/site/templates.js", (ROOT / ".gitignore").read_text())

    def test_no_network_or_storage_apis(self):
        """The sample page saves nothing; only the separate journal page does."""
        banned = r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|localStorage|sessionStorage|indexedDB|document\.cookie|importScripts|navigator\.serviceWorker)\b"
        for name in ("app.js", "core.js", "sample.js"):
            code = (SITE / name).read_text()
            code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
            self.assertIsNone(re.search(banned, code), f"{name} uses a network/storage API")
        self.assertNotIn("innerHTML", (SITE / "app.js").read_text())

    def test_assets_are_relative_and_page_makes_no_third_party_requests(self):
        html = (SITE / "index.html").read_text()
        for attr in re.findall(r'\b(?:src|href)="([^"]+)"', html):
            if attr.startswith("data:"):
                continue
            if attr.startswith("https://github.com/WalterMustang/market-structure-notes"):
                continue  # the two outbound links
            self.assertTrue(attr.startswith("./"), f"asset path is not relative: {attr}")
        css = (SITE / "style.css").read_text()
        self.assertNotRegex(css, r"url\(|@import|https?://")
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("connect-src", html)  # falls back to default-src 'none'
        self.assertRegex(html, r'href="https://github\.com/WalterMustang/market-structure-notes#installation"')
        self.assertRegex(html, r'href="https://github\.com/WalterMustang/market-structure-notes/issues"')

    def test_no_analytics_or_trackers(self):
        def code_only(text):  # comments may say "no analytics"; scan code and markup only
            return re.sub(r"/\*.*?\*/|<!--.*?-->", "", text, flags=re.S).lower()
        blob = "".join(code_only((SITE / n).read_text()) for n in self.site_files())
        for word in ("analytics", "gtag", "googletagmanager", "plausible", "segment.com", "mixpanel", "sentry"):
            self.assertNotIn(word, blob)


class PagesWorkflowCase(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text()

    def test_never_runs_for_pull_requests_or_forks(self):
        self.assertNotRegex(self.text, r"(?m)^\s*pull_request(_target)?\s*:")
        self.assertRegex(self.text, r"branches:\s*\[\s*main\s*\]")
        self.assertGreaterEqual(self.text.count("if: github.ref == 'refs/heads/main'"), 2)
        self.assertIn("github.repository == 'WalterMustang/market-structure-notes'", self.text)

    def test_publishes_only_the_demo_site_folder(self):
        paths = re.findall(r"(?m)^\s*path:\s*(\S+)", self.text)
        self.assertIn("demo/site", paths)
        self.assertNotIn(".", paths)
        self.assertNotIn("./", paths)
        self.assertNotRegex(self.text, r"path:\s*(notes|examples|\.)\s*$")

    def test_least_privilege_and_no_pages_auto_enable(self):
        self.assertRegex(self.text, r"(?m)^permissions:\s*\n\s+contents: read")
        self.assertIn("pages: write", self.text)
        self.assertIn("id-token: write", self.text)
        self.assertNotIn("enablement", self.text)
        self.assertIn("persist-credentials: false", self.text)


if __name__ == "__main__":
    unittest.main()
