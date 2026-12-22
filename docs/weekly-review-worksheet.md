# Weekly paper-trade review worksheet

A review answers two different questions: **what happened**, and **what should I practice next?** Allow one worksheet per week. See a [fictional filled example](weekly-review-example.md), or start with the [first paper-trade walkthrough](first-paper-trade.md) if you have no closed notes yet.

## 1. Pick a week

Use Monday to Sunday, in UTC. A trade belongs to the week of its `closed_at`: the first time it was marked `closed`, with `msn status <ID> closed` or in the web viewer. That is not the date in the note ID, and if you logged the close late, it is not when the paper exit happened.

## 2. Find the closed notes

If you run the tool as `python -m msn.cli`, as in the walkthrough's practice workspace, type that wherever this page says `msn`.

```sh
msn list --status closed
msn export --format structured
```

`list` shows every closed note but not when it closed. The export writes `export-structured.json` to the top folder of your `msn` checkout; each note's `meta` holds `closed_at`, `pnl.result` and `pnl.realized_r`. To print just those for closed notes, run this from that folder:

```sh
python -c 'import json
for n in json.load(open("export-structured.json"))["notes"]:
    m = n["meta"]
    if m["status"] == "closed":
        print(m["closed_at"], m["id"], m["pnl"]["result"], m["pnl"]["realized_r"])'
```

`None` means the value is missing. A note with no `closed_at` can't be placed in a week, so list it separately instead of guessing.

To check your counts, `msn stats` takes the same Monday and Sunday, for example `msn stats --from 2026-03-09 --to 2026-03-15`. It reports matching trades, how many have or miss realized R, and names closed notes it couldn't date. It doesn't list the matching notes or judge whether you followed your plan.

Then open each note from your week and read what you wrote:

```sh
msn edit <ID>   # uses $EDITOR; without one, it prints the file's path
```

The export contains the full text of every note, so keep it private and delete it when you're done.

## 3. Copy and fill in

Save your copy anywhere **except `notes/`**: `msn` treats every `.md` file there as a trade note.

```markdown
# Weekly review: YYYY-MM-DD to YYYY-MM-DD (Monday to Sunday, UTC)

## Trades reviewed

| Note ID | Closed (UTC) | Result | Realized R | Followed the plan? |
| --- | --- | --- | --- | --- |
|  |  |  |  | yes / no / can't tell |

- Trades reviewed:
- With realized R:
- Missing realized R (which notes, and why):
- Closed notes I couldn't date:

## Outcomes: what happened

- Wins / losses / breakevens / no result:
- Average realized R (only the notes that have it):

## Execution: what I did

- One observation:
- The note it comes from (ID, and the line or field that shows it):

## Next week

- One thing I will practice:
- How I'll know I did it:
```

## Reading it honestly

- **Outcome and execution are separate.** A losing trade can follow the plan, and a winning one can break it. Judge "followed the plan?" from what the note says you intended, not from the result.
- **Missing R is missing, not zero.** Leave it out of the average. Don't invent a stop after the fact to fill the gap.
- **A few trades describe only those notes.** They don't show an edge or predict how future trades will go.
