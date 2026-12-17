# Agent skills

Portable Agent Skills (folders with a `SKILL.md`, the Agent Skills convention) for working with Market Structure Notes. A skill is instructions plus examples that an AI coding agent loads on demand. Nothing here is an API, a service or a dependency, and the skills add no journal format of their own.

## market-note-to-journal

Turns rough observations you type or paste into a **reviewable Markdown note** in the existing msn template format.

What it does:

- Picks one existing template (`msn templates`), tells you which and why, and lists alternatives.
- Keeps three things apart: what you **observed**, your **interpretation**, and your **paper-trade plan**.
- Uses only facts you gave. Anything missing is `unknown`; it never invents prices, direction, size, stops, dates or outcomes, and a plan stays a plan, never a completed trade.
- If the date, symbol or timeframe is missing, you get a clearly marked **draft** with no file name, not a file that looks ready to import.
- Leaves private account details (account numbers, balances, keys, emails; by default also position size and risk) out of the draft and says so by category.
- Returns a **preview** by default. It writes a file only if you explicitly ask and confirm the exact path, and never overwrites an existing note.

What it does not do: read your journal or other notes, run `msn list/search/stats/serve/import`, send anything anywhere, give buy or sell signals, judge your setup, or compute R:R or sizes. For paper-trade numbers you gave, it suggests `msn pnl ...` commands for you to run yourself.

### Use it from Claude Code

1. Install msn so the templates can be found (`pip install -e .` in a checkout), or open Claude Code in this repo.
2. Install the skill, either for this repo only:

   ```bash
   mkdir -p .claude/skills
   cp -r skills/market-note-to-journal .claude/skills/    # or: ln -s ../../skills/market-note-to-journal .claude/skills/market-note-to-journal
   ```

   or for every project on your machine:

   ```bash
   mkdir -p ~/.claude/skills
   cp -r skills/market-note-to-journal ~/.claude/skills/
   ```

   If the `skills` folder did not exist when Claude Code started, restart it.
3. Ask for it by name, or just describe what you want and let Claude match the skill:

   ```text
   /market-note-to-journal DEMO 4H, 2026-03-10. Price ran from 100 to 112, pulled back to 106 ...
   ```

4. Read the preview. Ask for another template, correct anything, and only then say where to save it, for example `save it to notes/2026-03-10-DEMO-4H.md`. msn picks a new `.md` up from `notes/` by itself, and fills in symbol, timeframe and template from the text.

### Other agents

Any agent that supports the Agent Skills `SKILL.md` convention can use the same folder: copy `skills/market-note-to-journal/` into that agent's skills directory. The skill needs only a way to read the template files and (optionally) write one file.

### Examples and tests

`skills/market-note-to-journal/examples/` has three fictional cases with the exact expected reply: a [well-formed setup](market-note-to-journal/examples/01-complete-setup/), [incomplete observations](market-note-to-journal/examples/02-incomplete-observations/) that stay a draft, and a note with [private account details](market-note-to-journal/examples/03-private-details/) that are left out.

`tests/test_market_note_skill.py` checks the package against the Agent Skills conventions and the real `templates/`, runs the complete and private examples through the actual journal code in a temporary directory (read, list, search, stats, web viewer, `msn pnl`, no-overwrite), checks that the incomplete example invents nothing, and checks that no private value appears in a draft. It tests the examples and the written rules; it does not run a live model.
