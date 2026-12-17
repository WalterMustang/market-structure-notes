**Preview, not saved**

**Template:** `price-action`. You called it a "price action read". Other templates you could use instead: `minimal`, `smc` (tell me to switch).
**Status:** READY (date, symbol and timeframe all came from you)
**Would be saved as:** `2026-03-12-DEMO-1H.md`

```markdown
# Price Action Note

Date: 2026-03-12
Symbol: DEMO
Timeframe: 1H

## Candlestick Context
- Pattern: Price tagged 205 twice and failed both times
- Location: 205 (user calls it resistance)
- Confirmation: unknown

## Key Levels
- Horizontal levels: 205 (resistance, per the user)
- Trendlines / channels: unknown
- Previous day / week levels: unknown

## Market Context
- Higher timeframe bias: unknown
- Session behavior: unknown
- News / events: unknown

## Trade Idea
- Setup: Paper-short if a 1H candle closes below 200 (plan only, not executed)
- Entry zone: unknown
- Stop / Target: Stop 206, target 190
- Notes: Observed: Volume dried up.
  Interpretation (user's): Sellers are defending 205.
  Plan (paper, not executed): Invalid above 206.
```

**What I used from your words**

| Field | Kind | Your words |
|---|---|---|
| Pattern | Observation | "tagged 205 resistance twice and failed both times" |
| Location, Horizontal levels | Interpretation | "205 resistance" (the label "resistance" is yours) |
| Setup | Plan | "paper-short if a 1H candle closes below 200" |
| Stop / Target | Plan | "stop 206, target 190" |
| Notes | Observation | "Volume dried up" |
| Notes | Interpretation | "I think sellers are defending 205" |
| Notes | Plan | "Invalid above 206" |

**Left unknown:** Confirmation, Trendlines / channels, Previous day / week levels, Higher timeframe bias, Session behavior, News / events, Entry zone. You gave a trigger (a close below 200) but no entry price, so I did not state one.

**Left out as private:** an account identifier, a broker name, an account balance, a risk percentage and position size, an email address, and an API key. They are not in the note or in this reply. Say so if you want sizing kept in a private local note. Account identifiers, balances and keys never go in a note.

Leaving details out is not a guarantee that nothing identifying remains. Check prices, names, links and screenshots yourself before you share this anywhere.

**Optional commands to run yourself** (these record your planned numbers; the status stays `idea`):

```bash
msn pnl 2026-03-12-DEMO-1H --direction short --stop 206 --target 190
```

Nothing was saved. To save it, tell me the exact path.
