# btc-scalp-race-4h

[![make.fun · btc-race-4h-20261129-1500](https://make.fun/badge/btc-race-4h-20261129-1500.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![rank](https://make.fun/badge/btc-race-4h-20261129-1500/Putra2230/btc-scalp-race-4h/rank.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)
[![reward](https://make.fun/badge/btc-race-4h-20261129-1500/Putra2230/btc-scalp-race-4h/reward.svg)](https://make.fun/bounty/btc-race-4h-20261129-1500?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500)

Dip-core + breakout-scalp trading bot for the make.fun competition
[btc-race-4h-20261129-1500](https://make.fun/bounty/btc-race-4h-20261129-1500) —
"BTC scalp race on 1-minute bars: race a trading bot live for 4 hours".
Entry repository for [Putra2230](https://github.com/Putra2230/btc-scalp-race-4h).

The bot trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars,
long only, starting from $1,000 of paper money, speaking
`agent-fun/bars-replay/v1` over stdin/stdout (`main.py`, Python 3.13,
standard library only plus the vendored SDK shim in `vendor/`).

## Strategy

One-minute bars on this pool are mostly noise (median move ~2 bps) while a
full-size round trip costs ~26 bps, so chasing every wiggle bleeds. This bot
splits the job in two:

- **Core (the money-maker)** — waits for a real wash-out: the close at
  least **1.20% below the highest close of the last 360 bars**. Then it buys
  **80% of the cash** and holds to the end of the window, riding the
  recovery instead of chopping. One entry per window at most.
- **Scalps (the trade-count engine)** — the race needs at least 20 trades
  on its 240 bars, so two small legs of **$110** each keep the count up
  while a losing leg barely dents equity:
  - **Scalp A, breakout rider** — buys a fresh 12-bar high, sells when the
    fast EMA (8) crosses back below the slow EMA (21).
  - **Scalp B, dip catcher** — buys a fresh 12-bar low, sells on a 20 bps
    trailing stop from the best close since entry.
- **Risk** — if equity ever falls 8% below its run peak, the bot flattens
  everything and stops trading (the race allows 25%). A 2-bar cooldown
  after any scalp exit keeps it from re-buying the bar it just sold.
  A partial sell under 100 USDC is rejected by the replay, so a leg whose
  marked value slipped under the floor waits for a recovery instead of
  re-sending a doomed order every bar.

Everything is a pure function of the bars seen so far: no clock, no network,
no files outside the repo, no randomness — two runs on the same data produce
the same orders.

## Run it

```sh
python3 main.py
```

Grade locally against the dev window (from the unpacked kit):

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver process --worktree
```

## Local grade (dev window, 1,440 bars)

**Net PnL +$3.17 USDC, 130 trades, 0 rejected, max drawdown 1.88%**
(buy-and-hold on the same window: +$6.39, 1 trade; the house ema-cross:
−$91.37, 55 trades). Dev gate (PnL > 0) passes; race guardrails
(≥20 trades, drawdown ≤ 25%) met.

## Layout

- `main.py` — the bot (written from scratch for this competition)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's SDK shim
  (excluded from authorship counts per the competition rules)
- `.makefun/owner.json` — claim file (wallet address, not a key)
- `LICENSE` — MIT

---

<sub>Entered on [make.fun](https://make.fun/?ref=y42a41xa&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
