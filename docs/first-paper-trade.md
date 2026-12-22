# Your first paper-trade review

Use two **fictional** trades to practice the journal workflow: idea → paper → closed → review. Nothing here places a trade or uses live prices. You’ll need Git, Python 3.10 or later, and a Bash shell (Git Bash on Windows).

Want to try the note editor without installing anything? [Open the sample journal](https://waltermustang.github.io/market-structure-notes/). The live demo lets you edit and download a sample; use the local CLI below to record outcomes and review stats.

## 1. Start in a throwaway checkout

From a scratch directory, clone a fresh copy and make a practice workspace containing only the CLI and templates. This excludes the sample notes bundled with the repo. The CLI uses the `notes/` beside the source package, so simply switching directories while using an existing installation doesn't isolate the data.

```sh
git clone https://github.com/WalterMustang/market-structure-notes.git msn-paper-source
mkdir msn-paper-practice
cp -R msn-paper-source/msn msn-paper-source/templates msn-paper-practice/
cd msn-paper-practice
python -m msn.cli list
```

The list should be empty. If it isn’t, stop and check that you’re in the new practice directory. On systems where Python 3 is named `python3` or `py -3`, substitute that for `python` throughout.

## 2. Record a winner

Create the idea, record a fictional long entry at 100 with a stop at 95 and target at 110, then mark the paper trade closed after logging the exit. The target is part of the plan; the exit is what happened in this example.

```sh
python -m msn.cli new --template minimal --symbol DEMOA --timeframe 4H --date 2026-03-10
python -m msn.cli pnl 2026-03-10-DEMOA-4H --direction long --entry 100 --stop 95 --target 110
python -m msn.cli status 2026-03-10-DEMOA-4H paper
python -m msn.cli pnl 2026-03-10-DEMOA-4H --exit 110 --result win
python -m msn.cli status 2026-03-10-DEMOA-4H closed
```

## 3. Record a loser

This fictional short enters at 200 with a stop at 205 and a target at 190. It exits at 205.

```sh
python -m msn.cli new --template minimal --symbol DEMOB --timeframe 4H --date 2026-03-11
python -m msn.cli pnl 2026-03-11-DEMOB-4H --direction short --entry 200 --stop 205 --target 190
python -m msn.cli status 2026-03-11-DEMOB-4H paper
python -m msn.cli pnl 2026-03-11-DEMOB-4H --exit 205 --result loss
python -m msn.cli status 2026-03-11-DEMOB-4H closed
```

## 4. Review the results

```sh
python -m msn.cli list --status closed
python -m msn.cli stats
```

**R** is one unit of initial risk, measured here by the distance from the entry to the stop. **Realized R** compares the actual price move in your trade's direction with that distance. It isn't the same as the planned reward-to-risk ratio.

| Paper trade | Initial risk | Move in trade direction | Realized R |
| --- | ---: | ---: | ---: |
| DEMOA (long) | 5 | +10 | +2.00R |
| DEMOB (short) | 5 | −5 | −1.00R |

The CLI should show **1 win, 1 loss, 0 breakevens**, and **+0.50R per trade** over 2 trades: `(+2 − 1) / 2`. That's the *expectancy* reported for these two closed notes, not a prediction about future trades.

## 5. Turn the results into one thing to practice

Numbers say what happened, not what to do next. Use the [weekly review worksheet](weekly-review-worksheet.md) to check whether each trade followed its plan and to pick one thing to practice; here is a [fictional filled example](weekly-review-example.md). Your two practice notes belong to the week you closed them, not the March dates in their IDs.

When you finish, you can discard both scratch directories. Your existing journal is untouched.
