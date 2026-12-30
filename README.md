# Market Structure Notes

**Structured technical analysis note-taking — CLI + optional web viewer.**

A clean, local-first tool for writing consistent market structure notes using reusable templates (Wyckoff, SMC, Price Action, Volume Profile, Macro, and more). Zero trading logic, zero data collection — just a solid foundation you can extend.

**Public repo:** https://github.com/WalterMustang/market-structure-notes

## [Try a sample journal](https://waltermustang.github.io/market-structure-notes/)

Edit a fictional sample note in your browser and download it as Markdown, with no install and no upload (it runs entirely in the page; [how the demo works](demo/README.md)).

**[Start your own journal](https://waltermustang.github.io/market-structure-notes/journal.html)** (optional): paper-trade notes kept in your browser, with optional Before and After charts, search, a Setup Scorecard, trade fields, Markdown download and backup. No account, no upload and no sync, so keep backups. It is not the whole CLI and its JSON backup is not an `msn import` format ([what it does and how to recover](docs/browser-journal.md)).

---

## Why this exists

Most traders write notes in random Markdown files or Notion. Over time it becomes messy and inconsistent. This tool gives you a simple, repeatable structure so every note follows the same logic — making review and pattern recognition much easier.

- 8 ready-to-use templates
- Works completely offline
- Installs in one command
- Optional browser viewer for fast browsing
- Easy to add your own templates

---

## Quick start

New to the journal? Follow the [first paper-trade walkthrough](docs/first-paper-trade.md) to record two fictional trades and review the results in an isolated workspace.

```bash
pip install -e .
msn --help
msn templates
msn new --template wyckoff --symbol BTC --timeframe 4H

# v0.1 rich commands
msn list --status paper --symbol BTC
msn stats
msn stats --tag breakout --from 2026-03-01 --to 2026-03-31   # closed trades only
msn status 2026-05-29-BTC-4H paper
msn pnl 2026-05-29-BTC-4H --entry 105000 --exit 108500 --rr 2.1 --result win
msn tag 2026-05-29-BTC-4H liquidity
msn edit 2026-05-29-BTC-4H     # opens in $EDITOR

msn serve
```

Then open http://localhost:8765 — the web viewer now shows status, P&L, tags, and lets you change status or log P&L directly from the browser.

### Filtering statistics

With no options, `msn stats` covers every note. Any of `--tag`, `--from` or `--to` switches to a short summary of **closed** trades only: matching count, with and without realized R, win rate and expectancy, each with its denominator.

- `--tag` matches one whole tag, exactly and case-sensitively (`breakout` does not match `Breakout` or `breakout-retest`).
- `--from` and `--to` are inclusive UTC calendar dates (`YYYY-MM-DD`), and either can be used alone. They compare against `closed_at`, the first time the note was marked `closed`, not the date in the note ID or the last edit.
- With a date option, closed notes that have no readable `closed_at` are left out and listed by ID.
- Win rate counts trades with a recorded result; expectancy counts trades with a realized R.

### Share a redacted copy

In the web viewer, open a note and choose **Share redacted copy**. You get an editable Markdown preview; nothing is downloaded until you press the button, and nothing is ever uploaded or posted. The original note and its metadata are not changed.

![The editable preview with its warning and download button, showing a fictional note](docs/images/share-redacted-copy.png)

- **Kept from the metadata:** date, symbol, timeframe, status, direction, result, prices and R values. Everything else is left out, including tags, timestamps, the note ID and unknown fields.
- **Removed from the text:** frontmatter, unrecognised header fields, comments, HTML, unsafe link targets, and lines, tables or sections labelled as account, size or money details. Known trade fields beside a private label, as in `Entry: 100, Size: 2`, are kept. Note IDs and local file paths become placeholders.
- **Not caught:** private details in ordinary sentences, such as "risked 2k with Sam". The page lists lines that mention money, sizes, links or contacts so you can check them first, but that list is not complete. **Read every line first.** Prices, names, dates, links, screenshots, identifiers and free text may still identify you.

This is not a backup. The **Backup / export** links and `msn export` still contain your complete, unredacted notes.

---

## Features (v0.1 complete)

- **Templates**: Wyckoff, SMC, Price Action, Minimal, Volume Profile, Macro, Session, and more
- **Rich metadata**: Every note has status (idea/paper/closed), P&L fields, and tags
- **CLI**: `new`, `list` (filter by status/symbol), `stats`, `status`, `pnl`, `tag`, `edit`, `search`, `export`, `import`, `serve`
- **Web viewer**: Rich cards with status badges, P&L summary, tags + quick status/P&L editing from browser
- **Share redacted copy** (web viewer): review and edit a redacted Markdown copy of one note, then download it ([details](#share-a-redacted-copy))
- **Agent skill**: [`market-note-to-journal`](skills/README.md) turns rough observations into a reviewable note in these templates (preview only; works from Claude Code and other agents that use `SKILL.md`)
- **Extensible**: Drop any `.md` file in `templates/` — the CLI discovers it automatically
- **Export**: JSON + zip bundles for Obsidian, Notion, or backup
- **Private & local**: Everything stays on your machine, zero cloud

---

## Installation

```bash
git clone https://github.com/WalterMustang/market-structure-notes.git
cd market-structure-notes
pip install -e .
```

Optional web dependencies:

```bash
pip install 'market-structure-notes[web]'
```

---

## Contributing

We welcome contributions — especially new templates, UI improvements, and bug fixes.

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to get started.

Good first issues are labeled `good first issue`.

---

## Roadmap

See [ROADMAP.md](ROADMAP.md) for planned work.

v0.1–v0.3 are complete (data layer, CLI, web, P&L, search, analytics, export +
expectancy/realized-R analytics and store recovery via `import`). See ROADMAP.md for what's next.
- Better CLI commands
- Cleaner web viewer

---

## License

MIT — free to use, modify, and distribute.

---

## Status

v1.0.0 — Daily driver ready. Public and open for contributions.

If this helps your workflow, star the repo and share it with others who write structured notes.