# AGENTS.md

Shared instructions for coding agents (Codex, Claude Code, Cursor, Starchild and others). `CLAUDE.md` imports this file; edit rules here only.

## Project

Market Structure Notes (`msn`) is a local-first CLI plus optional web viewer for structured technical-analysis notes and paper-trade review (Wyckoff, SMC/ICT, price action, volume profile). Pure-stdlib core, Python 3.10+. Version lives in both `pyproject.toml` and `msn/__init__.py` (`__version__`); bump them together and keep `CHANGELOG.md` (Keep a Changelog, SemVer) and `ROADMAP.md` truthful when shipping.

Philosophy: small, auditable, boring. A feature must earn its place through a concrete paper-trading or review benefit. Non-goals: live execution or broker integration, cloud sync, AI-written notes, heavy web frameworks or databases. Of v0.4 (sharing), only the local redacted copy (#18) exists; the rest is optional, do not start it speculatively.

## Commands

```bash
pip install -e .               # core, no dependencies
pip install -e '.[web]' httpx  # web viewer and web tests (web tests skip without them)
python -m unittest discover -s tests -v
msn --version && msn templates && msn stats
python -c "from msn.cli import create_app; create_app()"
msn serve                      # http://127.0.0.1:8765, loopback by default, no auth
```

CI (`.github/workflows/ci.yml`, Python 3.10 to 3.12) runs the tests, the CLI smoke commands, the web import, a wheel-install check that templates ship inside the package, and `pip-audit` on the web extra. Smoke commands run against the real `notes/` and may migrate `notes/.msn.json`: check `git status` and never commit incidental changes to user notes or the store.

## Layout

- `msn/cli.py` is the live entrypoint (`msn = "msn.cli:main"`): argparse CLI with 12 subcommands in `main()` plus the whole web viewer in `create_app()` (FastAPI imported lazily so the core stays dependency-free). Keep `--help` text in sync.
- `msn/store.py` is the single source of truth for metadata (status, P&L, tags, timestamps) in `notes/.msn.json`.
- `msn/share.py` builds the redacted share copy: pure functions, no I/O. Metadata is an explicit allowlist; a new store field stays out of shared copies unless added there on purpose.
- `notes/` holds user notes as plain `.md`; `templates/` holds auto-discovered templates (packaged as `msn/templates` in the wheel); `examples/` is reference only.
- `demo/` is the static browser demo (`demo/site` is the only folder published to GitHub Pages by `.github/workflows/pages.yml`, from `main` only). It imports nothing from `msn/`, reads `templates/` through `demo/build.py`, and must stay backend-free and relative-path only. The sample page (`index.html`) stays storage-free. The personal journal (`journal.html`) keeps notes in `localStorage`, touched only by `journal-store.js`: never replace a note without a revision check or an explicit confirmation, and never write over data that cannot be read. `journal-core.js` mirrors the note ID, R values and frontmatter of `msn/`, so change both together. See `demo/README.md` and `docs/browser-journal.md`; `tests/test_demo.py` and `tests/test_browser_journal.py` guard it.
- `skills/` holds portable Agent Skills (`SKILL.md` convention). `skills/market-note-to-journal` is instructions plus fictional examples only: no code, no network, no second note format. Its field table must match `templates/*.md`; `tests/test_market_note_skill.py` checks that and runs its examples through the real tool.
- `scripts/msn.py`, `PROJECT.md` and `project.yaml` are stale v1.0.0 artifacts; do not edit them for current work. `preview/server.py` is a Starchild preview wrapper, not the entrypoint.

## Invariants

- Never delete or rewrite user `.md` notes in migrations or refactors. `_migrate_existing_notes` and `_ensure_schema()` must stay safe and idempotent; backfill only missing fields.
- `rr` and `realized_r` are derived from price fields, but a manually supplied value is never overwritten. Expectancy is the mean `realized_r` over closed trades.
- Note ID is the filename stem `YYYY-MM-DD-SYMBOL-TIMEFRAME`, used as store key, CLI argument and web route. `create_note()` (used by `msn new` and the web create form) creates the file exclusively and raises `DuplicateNoteError` instead of overwriting, so code must never write a note file or its record without going through it. (The `market-note-to-journal` skill may write a hand-made note only after explicit user confirmation, with a no-overwrite create; msn then migrates it in.)
- Stats and listings (`list_notes_meta()`, `get_stats()`) count only records whose Markdown file exists; a record left by a deleted note is ignored, not rewritten. The web delete route also removes that note's own record via `delete_note_meta()`.
- `template_hash` (short sha256 of the template at creation) and `[[NOTE-ID]]` cross-references must be preserved.
- Paths are anchored to the repo: `cli.py` and `store.py` each define `ROOT` and their own `NOTES_DIR`. Tests must patch `store.NOTES_DIR` / `store.STORE_FILE` and, for CLI file I/O, `cli.NOTES_DIR` and `cli.ROOT`.
- Exports and `msn import --from <dir>` are read-only with respect to `notes/`.

- The share routes (`/share/{filename}`, `/share-download`) write nothing. Read metadata there with `peek_note_meta()`, never `get_note_meta()` or `load_store()`, which can rewrite or rename the store. Backups and exports stay complete and unredacted.

## Web security

- User-supplied filenames go through `_safe_note_path()`; never open raw paths.
- Escape every dynamic value in HTML with `_esc()` and in URLs with `_q()`.
- `_request_allowed()` (the `security_guard` middleware) enforces the Host allowlist and blocks cross-site writes, including `GET /delete/{filename}`. New mutations must be POST routes covered by that guard.
- The share page is standalone (no `BASE_HTML`, scripts or CDN) with a `default-src 'none'` CSP. Keep it that way: it shows private text. Its `strict-origin` referrer policy keeps note IDs out of download metadata.
- Keep `msn serve` on loopback by default; there is no authentication.

## Extending

- Template: add a `.md` to `templates/` (`{{date}}`, `{{symbol}}`, `{{timeframe}}` placeholders).
- Metadata field: `_default_meta()` and `set_note_meta()` in `store.py`, then CLI and web.
- Analytics: extend `get_stats()` in `store.py`, with a test in `tests/`.

## Pull requests

Use a branch and a PR to `main`. Never push directly to `main` or merge your own PR. Report changes, checks and results, skipped checks, remaining risks and rollback steps for risky changes. Keep credentials, real trade notes and private data out of commits, logs and PRs.
