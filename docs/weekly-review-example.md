# Filled weekly review (fictional example)

**Everything here is made up**: the symbols, prices, dates and note text. It shows how to fill in the [worksheet](weekly-review-worksheet.md). `DEMOA` and `DEMOB` use the same prices as the [walkthrough](first-paper-trade.md); `DEMOC` is added to show a missing R. The close dates are invented (your own will be the day you run the commands).

## What the three notes say

| Note ID | Recorded prices | Written in the note |
| --- | --- | --- |
| `2026-03-10-DEMOA-4H` | long, entry 100, stop 95, target 110, exit 110 | "Out at 95 or 110, nothing in between." / "110 traded, closed there." |
| `2026-03-11-DEMOB-4H` | short, entry 200, stop 205, target 190, exit 205 | "If 205 trades, I'm out." / "205 traded. Closed there and did not move the stop." |
| `2026-03-12-DEMOC-4H` | long, entry 50, exit 52, **no stop** | "Looks strong, buying at 50." / "Took it off at 52." |

---

# Weekly review: 2026-03-09 to 2026-03-15 (Monday to Sunday, UTC)

## Trades reviewed

| Note ID | Closed (UTC) | Result | Realized R | Followed the plan? |
| --- | --- | --- | --- | --- |
| `2026-03-10-DEMOA-4H` | 2026-03-10 | win | +2.00R | yes |
| `2026-03-11-DEMOB-4H` | 2026-03-11 | loss | −1.00R | yes |
| `2026-03-12-DEMOC-4H` | 2026-03-13 | win | missing | no, there was no exit plan |

- Trades reviewed: 3
- With realized R: 2
- Missing realized R (which notes, and why): 1. `DEMOC` has no stop, so there is no initial risk to measure the move against.
- Closed notes I couldn't date: none

## Outcomes: what happened

- Wins / losses / breakevens / no result: 2 / 1 / 0 / 0
- Average realized R (only the notes that have it): +0.50R over 2 notes, `(+2 − 1) / 2`

## Execution: what I did

- One observation: I entered `DEMOC` without deciding what would prove the idea wrong. It won, but I had no rule for getting out if it hadn't.
- The note it comes from: `2026-03-12-DEMOC-4H`. No stop is recorded, and the only reason written is "Looks strong, buying at 50."

`DEMOB` lost and still followed its plan: the stop was set in advance, price reached it, and the trade was closed there. `DEMOC` made money without a plan to follow.

## Next week

- One thing I will practice: before marking any note `paper`, record direction, entry and stop with `msn pnl`, and write one line saying what would make me exit.
- How I'll know I did it: every note I close next week has a recorded stop and that line.

---

These are three made-up notes. +0.50R describes the two that have a realized R; it says nothing about what later trades will do.
