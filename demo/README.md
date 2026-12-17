# Try a sample journal (static demo)

A single static page that lets someone try the `msn` templates without installing anything. It is a demo of the local-first tool, not a second implementation: the CLI and web viewer are untouched, and the page imports nothing from `msn/`.

- Starts with a clearly fictional BTC/4H sample (invented numbers, "points", no market data).
- Templates offered: Wyckoff, Price Action, Minimal, read from the repo's real `templates/*.md`.
- Live preview (rendered or raw Markdown), **Download Markdown**, **Reset sample**.
- No backend, accounts, keys, analytics or storage. State lives in page memory; the only output is a file download.

## Layout

| Path | What | Published? |
|---|---|---|
| `site/index.html`, `style.css`, `app.js` | page and DOM glue | yes |
| `site/core.js` | pure logic: parse template, build Markdown (mirrors `msn new`), validate | yes |
| `site/sample.js` | the fictional sample values | yes |
| `site/templates.js` | **generated** from `templates/` by `build.py`, gitignored | yes (built in CI) |
| `build.py` | writes `site/templates.js` | no |
| `e2e/` | Playwright phone-width check and the export dumper used by tests | no |

Only `demo/site/` is uploaded to Pages. The repo root, `notes/` and `examples/` are never published.

## Run it locally

```bash
python demo/build.py                      # generate demo/site/templates.js
python -m http.server 8000 -d demo/site   # then open http://localhost:8000
```

(Opening `index.html` as a `file://` URL also works.) To check it under the same sub-path as GitHub Pages, any server that maps `/market-structure-notes/` to `demo/site` will do; `e2e/phone.mjs` does exactly that.

## Checks

```bash
python demo/build.py
python -m unittest tests.test_demo -v     # export vs. the real tool, static/offline rules, workflow guard
node demo/e2e/phone.mjs ./demo-e2e-out    # iPhone-width browser run; saves screenshots and real downloads
```

`tests/test_demo.py` also runs in the normal `python -m unittest discover -s tests`. The export tests need Node and skip without it.

## How the export matches the tool

`core.js` does what `msn new` does (`substitute()` plus `create_note()`): same placeholders, symbol and timeframe upper-cased, filename `YYYY-MM-DD-SYMBOL-TIMEFRAME.md`, symbol/timeframe validated with the CLI's own rule. A template left untouched exports byte-for-byte what `msn new` writes. Typed text is normalised so it can never add a heading or bullet to the note.

## Editing templates

Change `templates/*.md` as usual; the demo picks it up on the next build. If you rename a field in one of the three demo templates, update `site/sample.js` (a test fails until every field has sample text).

## Deploying

`.github/workflows/pages.yml` runs only on pushes to `main` (never on pull requests or forks). One-time setup: **Settings → Pages → Build and deployment → Source → GitHub Actions**. The workflow does not enable Pages itself; until you do, its `deploy` job fails with a Pages error, and you can re-run it afterwards. The site is then at `https://waltermustang.github.io/market-structure-notes/`.
