# Changelog — Market Structure Notes

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Fixed
- Creating a note for a date/symbol/timeframe that already exists (CLI `msn new` or
  the web "New Note" form) no longer overwrites the original Markdown or resets its
  status. It is refused with a clear message: the CLI exits 1 and suggests
  `msn edit <id>`; the web viewer shows a 409 page with a link to open the existing
  note. A different symbol, timeframe or date still creates a new note. (#13)
- Deleting a note in the web viewer now removes that note's own metadata record, and
  listings, totals and closed-trade stats count only notes whose Markdown file exists.
  Records already orphaned by earlier deletes are ignored, not rewritten or removed,
  and count again if the file comes back. A new note under a previously deleted ID
  starts fresh instead of inheriting the old status, P&L and tags. `msn import` is
  unchanged. (#14)
- `msn stats` no longer crashes when an imported note's `closed_at` is a bare number
  and other closed notes have text timestamps.
- `msn import` keeps a numeric symbol or timeframe as text, so `0700` keeps its zero.
  It used to store a number, which crashed `msn stats`, `list` and `search`. Records
  already stored that way are now read as text without being rewritten.
- Win rates by template and by symbol, including the best-templates list, now divide
  by trades with a recorded result, like the overall rate. A closed trade with no
  result no longer lowers them.

### Changed
- The web viewer's pages now fit phone screens instead of showing zoomed out.
- The viewer's export links are labelled "Backup / export (full notes, not redacted)".
  What they contain is unchanged. (#18)
- README links the live demo near the top.

### Added
- Optional local Before and After chart images and private backups in the browser journal.
- Optional browser journal Setup Scorecard with closed-trade filters, win rate, realized R and matching notes.
- Browser journal: an optional `journal.html` page next to the sample demo, starting
  empty. New notes from the repo's templates, list and search, status and paper-trade
  fields, Markdown download, and backup, restore and import with a preview. It never
  replaces a note without asking. Data stays in the browser; its JSON backup is its own
  format, which `msn` cannot import. See `docs/browser-journal.md`.
- Web viewer: **Share redacted copy** on a note opens an editable Markdown preview and
  downloads it as `shared-note.md` only on request. Metadata comes from an allowlist;
  comments, frontmatter, HTML, note IDs, local paths and lines labelled as account, size
  or money details are left out. It never writes to the note or its metadata, and the
  page loads nothing external. It lists lines worth a second look, such as amounts and
  links. Redaction is not complete, and the page says so. (#18)
- `msn stats` takes optional `--tag`, `--from YYYY-MM-DD` and `--to YYYY-MM-DD`
  filters. They summarize matching closed trades with counts with and without
  realized R, win rate and expectancy. Tags match exactly and case-sensitively;
  dates are inclusive UTC days of `closed_at`, and notes without a readable
  `closed_at` are listed as left out of a date range. The filters do not change
  unfiltered output. No web viewer or demo change. (#19)
- `docs/weekly-review-worksheet.md`: a copyable weekly paper-trade review worksheet,
  with a fictional filled example in `docs/weekly-review-example.md`, linked from the
  first paper-trade walkthrough. It separates trading outcomes from execution and
  works with existing commands. (#22)
- `skills/market-note-to-journal`: a portable Agent Skill (`SKILL.md`) that turns rough
  observations into a reviewable note in the existing templates. Preview by default,
  observation / interpretation / paper-trade plan kept apart, missing details marked
  `unknown`, private details left out, no overwrite. Includes three fictional examples
  and `tests/test_market_note_skill.py`. No CLI, viewer or format change.
- `demo/`: a static "Try a sample journal" page (fictional BTC/4H sample; Wyckoff,
  Price Action and Minimal templates; live Markdown preview; download and reset).
  Runs entirely in the browser with no backend, storage or analytics, and exports
  the same Markdown `msn new` writes. Built from `templates/` by `demo/build.py`.
- `.github/workflows/pages.yml`: deploys `demo/site` to GitHub Pages from `main`
  only. Needs Settings → Pages → Source → GitHub Actions once. See `demo/README.md`.
- `tests/test_demo.py`: checks demo exports against the real CLI/store (and the web
  viewer when installed), plus static/offline and workflow-guard rules.

### Security
- Raised the `[web]` install floors so a normal install cannot select releases
  with high or critical advisories: FastAPI, Starlette, python-multipart, h11,
  AnyIO, and PyYAML. Jinja2, idna, and python-dotenv floors are raised as well
  so the CI `pip-audit` job stays clean. Python 3.10 is still supported.
- GitHub Actions are pinned to commit SHAs. The workflow token is read-only,
  checkout does not keep credentials, and CI audits the web extra with pip-audit.
- Host headers that contain a path, query, or userinfo are rejected. CSRF checks
  use the raw request path, so a crafted Host cannot hide `GET /delete` from the
  cross-site check.
- Note reads, exports, migration, and `msn edit` skip files whose real path
  leaves `notes/` (including symlinks). Ids are not interpolated into globs.
- Markdown preview loads DOMPurify 3.5.1 with a pinned subresource integrity hash.
  Template names in the create form are escaped.
- `msn serve` does not trust `X-Forwarded-*` headers. Uvicorn enables that by default.
- Web viewer now binds to `127.0.0.1` by default (was `0.0.0.0`, exposing the
  unauthenticated viewer to the whole network). New `msn serve --host` flag to opt
  in to other interfaces, with a warning.
- Host-header allowlist (loopback names by default) blocks DNS-rebinding reads of
  notes from malicious websites.
- Cross-site request checks (`Origin` / `Sec-Fetch-Site`) on every POST and on the
  `GET /delete` route block CSRF. Same-origin use and non-browser clients are unaffected.
- All dynamic values in web pages are HTML-escaped (fixes reflected XSS via `q` /
  `symbol` / `status`, and stored XSS via note content, IDs, tags and P&L fields).
- Markdown preview is sanitized with DOMPurify; `marked` is pinned with SRI.
- `/create` and `msn new` validate template names (no path traversal) and
  symbol/timeframe/date (filename-safe characters only).
- `/set-status` and `/set-pnl` only accept existing notes; `direction`/`result`
  must be valid choices and numbers must be finite.
- `msn import` skips records whose frontmatter `id` is not a safe note ID.
- Responses carry `X-Content-Type-Options`, `X-Frame-Options`, `frame-ancestors`
  CSP and `Referrer-Policy` headers.

### Fixed
- Calculated planned R:R and realized R refresh when trade prices or direction
  are corrected. Manual overrides and older values with unknown provenance
  are preserved. Use `msn pnl <note-id> --recalculate-r` to recompute a note's
  stored R values from its current inputs.
- Web index page crashed with HTTP 500 (`KeyError: 'win_rate'`): win-rate stats
  live under `get_stats()["performance"]`.

### Added
- `tests/test_web_security.py`: security regression tests (the HTTP-level ones
  need the `[web]` extra plus `httpx`; CI installs both).

## [0.3.0] - 2026-06-04

Correctness & durability. v0.2 shipped analytics that were subtly wrong and a
metadata layer with no recovery story; this release fixes both.

### Added
- Completed trade data model: `pnl` now has `direction` (long/short), `stop`,
  `target`, and `realized_r`; notes gain a `closed_at` timestamp. New fields are
  additive and back-compatible (`_ensure_schema` backfills old records idempotently).
- R derivation: realized R is computed from direction/entry/stop/exit, and planned
  R:R from entry/stop/target. Manually entered values always take precedence.
- `msn pnl` flags: `--direction`, `--stop`, `--target`, `--realized-r`. The web P&L
  form gains the matching inputs.
- Expectancy analytics in `msn stats`: expectancy (avg realized R per trade), avg
  win R, avg loss R. "Best performing templates" now ranks by expectancy.
- `msn import --from <dir>`: rebuilds/merges the metadata store from exported
  Markdown frontmatter (read-only; never writes into `notes/`). Pairs with
  `msn export --format markdown` as a full backup/restore path.
- First automated test suite (`tests/`, stdlib `unittest`): schema/migration, R
  derivation, expectancy, streak ordering, corrupt-store recovery, import round-trip.

### Changed
- `msn export --format markdown` frontmatter now includes direction/stop/target/
  realized_r/closed_at, so exports are a complete backup.

### Fixed
- `avg_rr` averaged *planned* R:R across closed trades regardless of outcome (a
  losing 3R plan counted as +3). It is now labelled "planned" and demoted below
  expectancy as the headline.
- Streaks ordered by note `updated_at`, so editing an old note silently re-ordered
  win/loss chronology. They now order by `closed_at`.
- A corrupt `.msn.json` was silently discarded. It is now backed up to
  `.msn.json.corrupt-<timestamp>` with a warning, never lost unannounced.

---

## [0.2.0] - 2026-05-29

### Added
- Complete v0.1 roadmap implementation
- Local JSON metadata store (`notes/.msn.json`) with auto-migration for existing `.md` notes
- Structured fields per note: `status` (idea/paper/closed), `pnl` (entry/exit/rr/result), `tags`
- Rich CLI commands:
  - `msn list --status paper --symbol BTC`
  - `msn stats` (win rate, counts by status/symbol/template)
  - `msn status <id> <new_status>`
  - `msn pnl <id> --entry X --exit Y --rr Z --result win`
  - `msn tag <id> <tag>`
  - `msn edit <id>` (opens in $EDITOR with fallback)
- Web viewer fully powered by metadata store:
  - Cards now show status badges, P&L summary, tags
  - Quick status change buttons directly on the list
  - Full P&L editing form on every note's edit page
  - Status filter pills + improved symbol pills
- Better template detection during migration (reads first heading)
- `examples/` folder with realistic starter notes
- `CONTRIBUTING.md` and updated `ROADMAP.md`
- `CHANGELOG.md`

### Changed
- `msn list` now shows status icons, P&L result, and tags by default
- `create_note` automatically registers metadata with correct template
- Version bumped to 0.2.0 (v0.1 feature complete)
- README completely refreshed with new command examples and v0.1 status

### Fixed
- Template field now correctly populated for existing notes

---

## [1.0.0] - 2026-05-29 (Initial personal release)

- Initial CLI + basic web viewer
- Template system (Wyckoff, SMC, etc.)
- Core commands: new, list, search, export, serve

---

## [Unreleased]

### Added
- `msn export --format markdown`: Exports every note as a clean Markdown file with real YAML frontmatter (id, status, symbol, timeframe, template, full pnl block, tags, timestamps). The resulting files drop straight into Obsidian, Logseq, or Notion with zero extra work.
- Advanced review analytics in `msn stats`:
  - Streaks: longest win streak, longest loss streak, current streak (calculated chronologically from closed trades)
  - Best performing templates: ranked by simple score (win_rate × avg RR), requires min 2 closed trades for ranking. Top 5 shown.
- Simple template versioning (v0.2):
  - On note creation, `msn` now records `template_hash` (first 8 chars of SHA256 of the template content at that moment).
  - `msn list --verbose` shows the hash for notes that have one.
  - The hash travels with the note in structured exports and metadata.
  - Lets you detect when a template has changed since a note was written. Old notes get an empty hash (acceptable for v0.2).

### v0.2 Complete
- Final polish: `msn edit` now gives clear file path + practical editor suggestions when $EDITOR is not set (removed fragile fallback input loop).
- Note linking convention established and documented: write `[[2026-05-29-BTC-4H]]` in any note for cross-references. IDs are stable and human-readable.
- v0.2 roadmap fully delivered. See ROADMAP.md for v0.3 ideas.

### Fixed
- CI failure + runtime error when running `msn serve` or importing the web app: `python-multipart` was missing from the `[web]` optional dependencies. FastAPI's `Form(...)` requires it for route registration. Now explicitly declared so `pip install 'market-structure-notes[web]'` works correctly out of the box.
- Improved error messages in `create_app()` and `serve()` to mention the full web extra and what it pulls in.

### Planned for v0.2+
- Better analytics (win rate by template, avg R:R per symbol)
- Template versioning
- More example notes with real trade reviews

---

**Note**: This tool is for personal note-taking and paper trading analysis only. No live execution.
