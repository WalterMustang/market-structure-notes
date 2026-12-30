# Browser demo: sample page and personal journal

Two static pages for using the `msn` templates without installing anything. The CLI and web viewer are untouched, and neither page imports anything from `msn/`.

## Try a sample journal (`index.html`)

A demo of the local-first tool, not a second implementation.

- Starts with a clearly fictional BTC/4H sample (invented numbers, "points", no market data).
- Templates offered: Wyckoff, Price Action, Minimal, read from the repo's real `templates/*.md`.
- Live preview (rendered or raw Markdown), **Download Markdown**, **Reset sample**.
- No backend, accounts, keys, analytics or storage. State lives in page memory; the only output is a file download.

## My journal (`journal.html`)

An optional personal workspace that starts empty. Unlike the sample page it keeps notes, in this browser's `localStorage`. No backend, accounts, uploads or signals. What it does, its backup format, its limits and how it moves to and from `msn` are in [`docs/browser-journal.md`](../docs/browser-journal.md).

## Layout

| Path | What | Published? |
|---|---|---|
| `site/index.html`, `style.css`, `app.js` | page and DOM glue | yes |
| `site/core.js` | pure logic: parse template, build Markdown (mirrors `msn new`), validate | yes |
| `site/sample.js` | the fictional sample values | yes |
| `site/journal.html`, `journal.css`, `journal.js` | journal page and DOM glue | yes |
| `site/journal-core.js` | journal logic: records, R values, frontmatter, import checks (mirrors parts of `msn/`) | yes |
| `site/journal-charts.js` | image validation, resizing and private backup decoding | yes |
| `site/journal-store.js` | the only code that touches browser storage | yes |
| `site/templates.js` | **generated** from `templates/` by `build.py`, gitignored | yes (built in CI) |
| `build.py` | writes `site/templates.js` | no |
| `e2e/` | Playwright checks, plus the small Node scripts the unit tests use | no |

Only `demo/site/` is uploaded to Pages. The repo root, `notes/` and `examples/` are never published.

## Run it locally

```bash
python demo/build.py                      # generate demo/site/templates.js
python -m http.server 8000 -d demo/site   # then open http://localhost:8000
```

(Opening `index.html` or `journal.html` as a `file://` URL also works.) To check it under the same sub-path as GitHub Pages, any server that maps `/market-structure-notes/` to `demo/site` will do; `e2e/phone.mjs` does exactly that.

## Checks

```bash
python demo/build.py
python -m unittest tests.test_demo -v     # export vs. the real tool, static/offline rules, workflow guard
node demo/e2e/phone.mjs ./demo-e2e-out    # iPhone-width browser run; saves screenshots and real downloads
python -m unittest tests.test_browser_journal -v    # journal vs. the real tool, round trips, storage safety
node demo/e2e/chart-store.mjs                      # chart revisions, quota and legacy backups
node demo/e2e/journal.mjs ./journal-e2e-out         # journal at 390px and desktop, offline and file://
```

Both test files also run in the normal `python -m unittest discover -s tests`. The tests that execute the pages' JavaScript need Node and skip without it. CI does not run the two Playwright checks; run them by hand after changing a page.

## How the export matches the tool

`core.js` does what `msn new` does (`substitute()` plus `create_note()`): same placeholders, symbol and timeframe upper-cased, filename `YYYY-MM-DD-SYMBOL-TIMEFRAME.md`, symbol/timeframe validated with the CLI's own rule. A template left untouched exports byte-for-byte what `msn new` writes. Typed text is normalised so it can never add a heading or bullet to the note.

## Editing templates

Change `templates/*.md` as usual; the demo picks it up on the next build. If you rename a field in one of the three demo templates, update `site/sample.js` (a test fails until every field has sample text).

## Deploying

`.github/workflows/pages.yml` runs only on pushes to `main` (never on pull requests or forks). One-time setup: **Settings → Pages → Build and deployment → Source → GitHub Actions**. The workflow does not enable Pages itself; until you do, its `deploy` job fails with a Pages error, and you can re-run it afterwards. The site is then at `https://waltermustang.github.io/market-structure-notes/`.
