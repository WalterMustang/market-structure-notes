# Field roles by template

Where each kind of statement belongs. **Observation** = what the chart or market did. **Interpretation** = the user's reading, label or bias. **Plan** = the user's paper-trade intent (entry, stop, target, invalidation). **Notes** = the catch-all field.

The role is the field's *home*, not a licence to fill it. Place a user statement in a field whose role matches the statement's kind, using the user's own words. If the statement does not fit any field of its kind, put it in `Notes` as a labelled line (`Observed:`, `Interpretation (user's):`, `Plan (paper, not executed):`, `Unsorted (please classify):`). If the user said nothing for a field, write `unknown`.

Do not label something for the user: if they described a dip but never called it a spring, leave `Springs / Upthrusts` as `unknown` and keep the description under observation.

The minimal template's fields are the bare bullet under each heading (there are no labels), so its field name is the heading.

This table is checked against `templates/*.md` by `tests/test_market_note_skill.py`; if a template changes, update it.

## wyckoff

| Section | Field | Role |
|---|---|---|
| Market Phase | Phase | Interpretation |
| Market Phase | Characteristics observed | Observation |
| Structure & Price Action | Key swing points | Observation |
| Structure & Price Action | Volume behavior | Observation |
| Structure & Price Action | Effort vs Result | Interpretation |
| Key Levels | Support / Resistance | Observation |
| Key Levels | Springs / Upthrusts | Interpretation |
| Key Levels | Sign of Strength / Weakness | Interpretation |
| Bias & Plan | Current bias | Interpretation |
| Bias & Plan | Invalidation level | Plan |
| Bias & Plan | Notes | Notes (catch-all) |

## price-action

| Section | Field | Role |
|---|---|---|
| Candlestick Context | Pattern | Observation |
| Candlestick Context | Location | Observation |
| Candlestick Context | Confirmation | Observation |
| Key Levels | Horizontal levels | Observation |
| Key Levels | Trendlines / channels | Observation |
| Key Levels | Previous day / week levels | Observation |
| Market Context | Higher timeframe bias | Interpretation |
| Market Context | Session behavior | Observation |
| Market Context | News / events | Observation |
| Trade Idea | Setup | Plan |
| Trade Idea | Entry zone | Plan |
| Trade Idea | Stop / Target | Plan |
| Trade Idea | Notes | Notes (catch-all) |

## minimal

| Section | Field | Role |
|---|---|---|
| Observation | Observation | Observation |
| Levels | Levels | Observation |
| Bias | Bias | Interpretation |
| Notes | Notes | Notes (catch-all) |

## smc

| Section | Field | Role |
|---|---|---|
| Structure | Type | Interpretation |
| Structure | Direction | Interpretation |
| Structure | Break of Structure level | Observation |
| Order Blocks & FVGs | Bullish OB | Interpretation |
| Order Blocks & FVGs | Bearish OB | Interpretation |
| Order Blocks & FVGs | Fair Value Gap | Interpretation |
| Liquidity | Equal highs / lows | Observation |
| Liquidity | Liquidity pool above / below | Interpretation |
| Liquidity | Swept liquidity | Interpretation |
| Bias & Invalidation | Bias | Interpretation |
| Bias & Invalidation | Invalidation | Plan |
| Bias & Invalidation | Notes | Notes (catch-all) |

## macro

| Section | Field | Role |
|---|---|---|
| Higher Timeframe Context | Weekly / Monthly bias | Interpretation |
| Higher Timeframe Context | Key levels from HTF | Observation |
| Correlation & Drivers | DXY / Rates / Equities | Observation |
| Correlation & Drivers | Sector flows | Observation |
| Correlation & Drivers | Narrative drivers | Interpretation |
| Positioning | COT / OI extremes | Observation |
| Positioning | Funding / Basis | Observation |
| Bias & Invalidation | Current bias | Interpretation |
| Bias & Invalidation | Invalidation level | Plan |
| Bias & Invalidation | Notes | Notes (catch-all) |

## session

| Section | Field | Role |
|---|---|---|
| Session Behavior | Asia range | Observation |
| Session Behavior | London open reaction | Observation |
| Session Behavior | NY open reaction | Observation |
| Session Behavior | Session close | Observation |
| Key Times | High / Low of session | Observation |
| Key Times | Volume spikes | Observation |
| Bias & Plan | Overnight bias vs session | Interpretation |
| Bias & Plan | Invalidation | Plan |
| Bias & Plan | Notes | Notes (catch-all) |

## volume-profile

| Section | Field | Role |
|---|---|---|
| Profile Shape | Type | Interpretation |
| Profile Shape | Value Area High | Observation |
| Profile Shape | Value Area Low | Observation |
| Profile Shape | Point of Control | Observation |
| Key Nodes | High Volume Nodes | Observation |
| Key Nodes | Low Volume Nodes | Observation |
| Key Nodes | Naked POCs | Observation |
| Bias & Plan | Acceptance / Rejection zones | Interpretation |
| Bias & Plan | Invalidation | Plan |
| Bias & Plan | Notes | Notes (catch-all) |
