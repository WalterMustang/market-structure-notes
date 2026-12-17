**Preview, not saved**

**Template:** `wyckoff`. You called it a "Wyckoff-style read". Other templates you could use instead: `minimal`, `price-action` (tell me to switch).
**Status:** READY (date, symbol and timeframe all came from you)
**Would be saved as:** `2026-03-10-DEMO-4H.md`

```markdown
# Wyckoff Structure Note

Date: 2026-03-10
Symbol: DEMO
Timeframe: 4H

## Market Phase
- Phase: Re-accumulation (user's reading: buyers absorbing supply)
- Characteristics observed: Price ran from 100 to 112, pulled back to 106, then ranged between 106 and 112 for about a dozen candles.

## Structure & Price Action
- Key swing points: Run from 100 to 112; pullback to 106
- Volume behavior: Lower volume on the pullback; volume spiked on the push above 108.
- Effort vs Result: unknown

## Key Levels
- Support / Resistance: unknown
- Springs / Upthrusts: unknown
- Sign of Strength / Weakness: unknown

## Bias & Plan
- Current bias: unknown
- Invalidation level: Close below 105 (plan)
- Notes: Plan (paper, not executed): if a 4H candle closes above 112.5, paper-long at 113, stop 108, target 124. Not in a trade yet.
```

**What I used from your words**

| Field | Kind | Your words |
|---|---|---|
| Phase | Interpretation | "I think it's re-accumulation, looks like buyers absorbing supply" |
| Characteristics observed | Observation | "ran from 100 up to 112, pulled back to 106 ... ranged between 106 and 112 for about a dozen candles" |
| Key swing points | Observation | "from 100 up to 112", "pulled back to 106" |
| Volume behavior | Observation | "on lower volume", "Volume spiked on the push above 108" |
| Invalidation level | Plan | "Invalid if it closes below 105" |
| Notes | Plan | "if a 4H candle closes above 112.5, paper-long at 113, stop 108, target 124" |

**Left unknown:** Effort vs Result, Support / Resistance, Springs / Upthrusts, Sign of Strength / Weakness, Current bias. You did not call any level support or resistance or state a bias, so I did not.

**Optional commands to run yourself** (these record your planned numbers; the status stays `idea`):

```bash
msn pnl 2026-03-10-DEMO-4H --direction long --entry 113 --stop 108 --target 124
```

Nothing was saved. To save it, tell me the exact path.
