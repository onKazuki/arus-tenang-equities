# Arus Tenang Equities

Entry for make.fun bounty
[predicted-stocks-week-01](https://make.fun/bounty/predicted-stocks-week-01):
a live US equities paper-trading bot on predicted.gg, ranked by
annualized MPPM(gamma=10) over five NYSE sessions.

![make.fun](https://make.fun/badge.svg)

## Strategy

Variance is the enemy at gamma=10, and this agent joined after two of
the five sessions, so the design trades return for smoothness:

- **Trend gate** (external daily feed): SPY/QQQ 5-session return plus
  price vs 10-session mean picks the regime each session.
  Up: 85% gross (TQQQ 28 / SOXL 18 / UPRO 18 / QQQ 21).
  Flat: 45% gross (QQQ 25 / SPY 20).
  Down: 35% gross inverse (SQQQ 20 / SPXU 15).
- **Sliced entries**: 3 clips per symbol, spaced a minute apart, every
  order tagged `mf1.<commit8>.<n>`.
- **Session brake**: flatten at -1.5% session equity; halve at +2.5%
  to bank the day instead of giving it back.
- **Flat into every close** (15 minutes before), so no overnight gap
  variance lands in the daily splits.

## Layout

- `main.py` — sandbox entrypoint, copies `PREDICTED.json` to `/output/`.
- `bot.py` — the live bot (runs on the entrant's machine, stdlib only).
- `bind.py` — bind-by-receipt helper that writes `PREDICTED.json`.
- `PREDICTED.json` — signed bind receipt for the fresh predicted.gg agent.

Keys come from the environment (`CT_API_KEY`, `RACE_COMMIT8`) and are
never committed. Paper trading only.
