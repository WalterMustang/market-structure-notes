"""Security regression tests for the web viewer and untrusted-input paths.

The pure-function checks run with the stdlib only; the HTTP-level tests need
the `[web]` extra plus httpx (for FastAPI's TestClient) and are skipped without.
"""

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from msn import cli, store  # noqa: E402

try:
    from fastapi.testclient import TestClient
    HAVE_WEB = True
except Exception:  # fastapi or httpx missing
    HAVE_WEB = False

NOTE_ID = "2026-01-01-BTC-4H"
XSS = '"><script>alert(1)</script>'


class _IsolatedNotes(unittest.TestCase):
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
        (self.notes / f"{NOTE_ID}.md").write_text("# Note\n")

    def tearDown(self):
        cli.NOTES_DIR, cli.ROOT, cli.TEMPLATES_DIR, store.NOTES_DIR, store.STORE_FILE = self._saved
        shutil.rmtree(self.tmp)


class TestInputValidation(_IsolatedNotes):
    def test_template_name_cannot_traverse(self):
        (self.tmp / "secret.md").write_text("SECRET")
        with self.assertRaises(FileNotFoundError):
            cli.load_template("../secret")

    def test_create_note_rejects_unsafe_symbol_and_timeframe(self):
        for sym, tf in (("../x", "4H"), ("BTC", "4H/../../x"), ("<b>", "4H"), ("", "4H")):
            with self.assertRaises(ValueError):
                cli.create_note("minimal", sym, tf)
        with self.assertRaises(ValueError):
            cli.create_note("minimal", "BTC", "4H", date_str="../../x")
        self.assertEqual(sorted(p.name for p in self.notes.glob("*.md")), [f"{NOTE_ID}.md"])

    def test_create_note_still_accepts_normal_input(self):
        with redirect_stdout(io.StringIO()):
            path = cli.create_note("minimal", "btc", "15m", date_str="2026-02-02")
        self.assertEqual(path.name, "2026-02-02-BTC-15M.md")

    def test_edit_lookup_cannot_escape_notes(self):
        outside = self.tmp / "secret.md"
        outside.write_text("SECRET")
        self.assertIsNone(cli._find_note_file("../secret"))
        self.assertIsNone(cli._find_note_file("../*"))
        self.assertIsNone(cli._find_note_file("*"))
        self.assertIsNone(cli._find_note_file(f"{NOTE_ID}/../../secret"))
        found = cli._find_note_file(NOTE_ID)
        self.assertEqual(found, (self.notes / f"{NOTE_ID}.md").resolve())
        self.assertEqual(cli._find_note_file("2026-01-01-BTC").name, f"{NOTE_ID}.md")

    def test_search_does_not_read_ids_outside_notes(self):
        outside = self.tmp / "secret.md"
        outside.write_text("UNIQUESECRETSTRING")
        store.save_store({"version": 1, "notes": {
            "../../secret": {"id": "../../secret", "status": "idea", "symbol": "", "tags": [], "pnl": {}},
            NOTE_ID: store._default_meta(NOTE_ID),
        }})
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.search_notes("UNIQUESECRETSTRING")
        self.assertIn("No matches", buf.getvalue())
        self.assertNotIn("../../secret", buf.getvalue())

    def test_import_skips_unsafe_ids(self):
        src = self.tmp / "import"
        src.mkdir()
        (src / "evil.md").write_text("---\nid: ../../etc/x\nstatus: idea\n---\n")
        (src / "xss.md").write_text("---\nid: <img src=x onerror=alert(1)>\nstatus: idea\n---\n")
        (src / "ok.md").write_text(f"---\nid: {NOTE_ID}\nstatus: paper\nupdated_at: 2999-01-01\n---\n")
        with redirect_stdout(io.StringIO()):
            cli.import_notes(str(src))
        self.assertEqual(list(store.load_store()["notes"]), [NOTE_ID])


class TestRequestGuard(unittest.TestCase):
    hosts = cli.LOOPBACK_HOSTS

    def allowed(self, method, path, **headers):
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        headers.setdefault("host", "localhost:8765")
        return cli._request_allowed(method, path, headers, self.hosts)

    def test_same_origin_requests_pass(self):
        self.assertTrue(self.allowed("GET", "/"))
        self.assertTrue(self.allowed("POST", "/save/a.md", origin="http://localhost:8765",
                                     sec_fetch_site="same-origin"))
        self.assertTrue(self.allowed("POST", "/save/a.md"))  # non-browser client (curl)
        self.assertTrue(self.allowed("GET", "/", host="127.0.0.1:8765"))
        self.assertTrue(self.allowed("GET", "/", host="[::1]:8765"))

    def test_dns_rebinding_host_rejected(self):
        self.assertFalse(self.allowed("GET", "/export/json", host="attacker.example:8765"))

    def test_cross_site_writes_rejected(self):
        self.assertFalse(self.allowed("POST", "/save/a.md", origin="https://evil.example"))
        self.assertFalse(self.allowed("POST", "/save/a.md", origin="null"))
        self.assertFalse(self.allowed("POST", "/create", sec_fetch_site="cross-site"))
        self.assertFalse(self.allowed("GET", "/delete/a.md", sec_fetch_site="cross-site"))
        # Cross-site *reads* of plain pages (e.g. a link click) stay allowed.
        self.assertTrue(self.allowed("GET", "/", sec_fetch_site="cross-site"))

    def test_host_check_can_be_disabled(self):
        self.assertTrue(cli._request_allowed("GET", "/", {"host": "proxy.example"}, None))
        self.assertFalse(cli._request_allowed("POST", "/create", {"host": "proxy.example",
                                              "origin": "https://evil.example"}, None))

    def test_host_with_path_or_query_is_rejected(self):
        # "localhost:8765/hidden?" must not collapse to the allowed name "localhost".
        self.assertFalse(self.allowed("GET", "/export/json", host="localhost:8765/hidden?"))
        self.assertFalse(self.allowed("GET", "/", host="localhost/delete"))
        self.assertFalse(self.allowed("GET", "/", host="localhost:notaport"))
        self.assertTrue(self.allowed("GET", "/", host="localhost:8765"))
        self.assertTrue(self.allowed("GET", "/", host="[::1]:8765"))


@unittest.skipUnless(HAVE_WEB, "web extra / httpx not installed")
class TestWebRoutes(_IsolatedNotes):
    def setUp(self):
        super().setUp()
        self.client = TestClient(cli.create_app(), base_url="http://localhost")

    def test_index_renders(self):
        # Regression: index used to KeyError on stats['win_rate'] (HTTP 500).
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(NOTE_ID, r.text)
        self.assertEqual(r.headers["x-frame-options"], "DENY")

    def test_reflected_query_params_escaped(self):
        r = self.client.get("/", params={"q": XSS, "symbol": XSS, "status": XSS})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("<script>alert(1)", r.text)

    def test_note_content_cannot_break_out_of_textarea(self):
        (self.notes / f"{NOTE_ID}.md").write_text("</textarea><script>alert(1)</script>")
        r = self.client.get(f"/edit/{NOTE_ID}.md")
        self.assertNotIn("</textarea><script>", r.text)
        self.assertIn("DOMPurify.sanitize", r.text)
        self.assertIn("dompurify@3.5.1/dist/purify.min.js", r.text)
        self.assertIn(
            "sha384-0wW2WsM7JTc/TTsxe+kNSzU+dvZH64ADzDeTAofsegjyZ0zHFqR13c2PNlRYidAV",
            r.text,
        )

    def test_status_and_pnl_require_existing_note(self):
        bad = "<img src=x onerror=alert(1)>"
        r1 = self.client.post(f"/set-status/{bad}", data={"status": "idea"}, follow_redirects=False)
        r2 = self.client.post("/set-pnl/missing", data={"entry": "1"}, follow_redirects=False)
        self.assertEqual((r1.status_code, r2.status_code), (404, 404))
        self.assertNotIn(bad, store.load_store()["notes"])

    def test_pnl_rejects_unexpected_values(self):
        with redirect_stdout(io.StringIO()):
            self.client.post(f"/set-pnl/{NOTE_ID}",
                             data={"result": "<script>", "direction": "long"},
                             follow_redirects=False)
            self.client.post(f"/set-pnl/{NOTE_ID}", data={"entry": "nan"}, follow_redirects=False)
        pnl = store.get_note_meta(NOTE_ID)["pnl"]
        self.assertIsNone(pnl["result"])
        self.assertIsNone(pnl["entry"])
        with redirect_stdout(io.StringIO()):
            self.client.post(f"/set-pnl/{NOTE_ID}", data={"result": "win", "entry": "100"},
                             follow_redirects=False)
        pnl = store.get_note_meta(NOTE_ID)["pnl"]
        self.assertEqual((pnl["result"], pnl["entry"]), ("win", 100.0))

    def test_pnl_form_keeps_calculated_values_out_of_override_fields(self):
        store.update_pnl(NOTE_ID, direction="long", entry=100, stop=90, target=140, exit=120)
        editor = self.client.get(f"/edit/{NOTE_ID}.md")
        self.assertIn('name="rr" value="" placeholder="4.0"', editor.text)
        self.assertIn('name="realized_r" value="" placeholder="2.0"', editor.text)

        response = self.client.post(f"/set-pnl/{NOTE_ID}", data={"stop": "95", "rr": "0"},
                                    follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        pnl = store.get_note_meta(NOTE_ID)["pnl"]
        self.assertEqual((pnl["rr"], pnl["realized_r"]), (0, 4.0))
        editor = self.client.get(f"/edit/{NOTE_ID}.md")
        self.assertIn('name="rr" value="0.0"', editor.text)

    def test_create_rejects_traversal(self):
        (self.tmp / "secret.md").write_text("SECRET")
        r = self.client.post("/create", data={"template": "../secret", "symbol": "X", "timeframe": "Y"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/create", data={"template": "minimal", "symbol": "a/../b", "timeframe": "4H"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 400)

    def test_cross_site_save_and_delete_blocked(self):
        path = self.notes / f"{NOTE_ID}.md"
        r = self.client.post(f"/save/{NOTE_ID}.md", data={"content": "pwned"},
                             headers={"Origin": "https://evil.example"}, follow_redirects=False)
        self.assertEqual(r.status_code, 403)
        r = self.client.get(f"/delete/{NOTE_ID}.md", headers={"Sec-Fetch-Site": "cross-site"},
                            follow_redirects=False)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(path.read_text(), "# Note\n")
        # Same-origin save still works.
        r = self.client.post(f"/save/{NOTE_ID}.md", data={"content": "ok"},
                             headers={"Origin": "http://localhost"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(path.read_text(), "ok")

    def test_foreign_host_rejected(self):
        r = self.client.get("/export/json", headers={"Host": "attacker.example"})
        self.assertEqual(r.status_code, 403)

    def test_template_names_are_escaped(self):
        evil = 'x"><img src=x onerror=alert(1)>'
        (cli.TEMPLATES_DIR / f"{evil}.md").write_text("# hi\n")
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('"><img', r.text)
        self.assertNotIn("<img src=x", r.text)

    def test_export_and_search_skip_symlink_escape(self):
        outside = self.tmp / "secret.md"
        outside.write_text("Symbol: SECRETSYMBOL\nUNIQUESECRETSTRING\n")
        (self.notes / "link.md").symlink_to(outside)
        exported = self.client.get("/export/json")
        self.assertNotIn("UNIQUESECRETSTRING", exported.text)
        self.assertNotIn("link.md", exported.text)
        # The query is reflected in the search box; the note itself must not appear.
        searched = self.client.get("/", params={"q": "UNIQUESECRETSTRING"})
        self.assertIn("No notes found", searched.text)
        self.assertNotIn("SECRETSYMBOL", searched.text)
        self.assertNotIn("link.md", searched.text)
        store._migrate_existing_notes(store.load_store())
        self.assertNotIn("link", store.load_store()["notes"])

    def test_cross_site_delete_uses_raw_path_when_host_has_no_allowlist(self):
        # Preview mode disables the Host allowlist. A Host that poisons
        # request.url.path must not hide /delete from the cross-site check.
        import asyncio

        app = cli.create_app(allowed_hosts=None)
        path = self.notes / f"{NOTE_ID}.md"
        sent = {}

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.setdefault("messages", []).append(message)

        scope = {
            "type": "http",
            "asgi": {"spec_version": "2.3", "version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": f"/delete/{NOTE_ID}.md",
            "raw_path": f"/delete/{NOTE_ID}.md".encode(),
            "query_string": b"",
            "headers": [
                (b"host", b"localhost/hidden?"),
                (b"sec-fetch-site", b"cross-site"),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("127.0.0.1", 80),
            "root_path": "",
        }
        asyncio.run(app(scope, receive, send))
        status = next(m["status"] for m in sent["messages"] if m["type"] == "http.response.start")
        self.assertEqual(status, 403)
        self.assertEqual(path.read_text(), "# Note\n")


if __name__ == "__main__":
    unittest.main()
