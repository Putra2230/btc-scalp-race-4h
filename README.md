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
  least **2.00% below the highest close of the last 360 bars**. Then it buys
  **85% of the cash** and rides the recovery with an **80 bps trailing stop**
  that banks the gain instead of giving it back at the end of the window.
  One entry per window at most.
- **Scalps (the trade-count engine)** — the race needs at least 20 trades
  on its 240 bars, so two small legs of **$110** each keep the count up
  while a losing leg barely dents equity:
  - **Scalp A, confirmed-breakout rider** — buys only when the close beats
    the previous 12-bar high by at least **8 bps** (a real breakout, not a
    marginal tick) and only while the fast EMA (5) is above the slow EMA
    (13). Sells on a 25 bps take profit, or when the fast EMA crosses back
    below the slow EMA. The confirmation filter is what keeps this sleeve
    near breakeven: unfiltered fresh highs bleed ~$5-7 per 1,440-bar window.
  - **Scalp B, dip catcher with a real stop** — buys a fresh 12-bar low,
    sells on a 25 bps take profit or a 75 bps stop loss, and never holds a
    leg longer than 120 bars (a cap that frees a leg stuck in a sideways
    market so it can re-enter and keep the trade count).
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

## Local grade (dev window, 1,440 bars) — v2

**Net PnL +$8.14 USDC, 65 trades, 0 rejected, max drawdown 0.87%**
(buy-and-hold on the same window: +$6.39, 1 trade; the house ema-cross:
−$91.37, 55 trades). Cross-window check on two other 1,440-bar dev windows:
24h **+$6.94** (69 trades), 24h-1117 **+$4.73** (73 trades), 0 rejected,
max drawdown ≤ 1.09% everywhere. Dev gate (PnL > 0) passes; race guardrails
(≥20 trades, drawdown ≤ 25%) met on the full dev windows.

v1 was +$3.17 / −$7.31 / −$8.09 on the same three windows (130 trades,
0 rejected, max drawdown 1.88%). v2's improvement comes from the core
(deeper 2.00% dip + 80 bps trailing stop banks the recovery) and from the
scalps' confirmation filter and real stop, which cut their bleed from
~−$10/window to ~−$2.50/window. Known weak spot: the 240-bar block trade
count (min 6, only 2 of 18 dev blocks ≥ 20) — this bot trades for the core's
wash-out catch, and the race window needs a dip for the core to fire.

## Layout

- `main.py` — the bot (written from scratch for this competition)
- `vendor/makefun_bars.py` — byte-identical copy of the kit's SDK shim
  (excluded from authorship counts per the competition rules)
- `.makefun/owner.json` — claim file (wallet address, not a key)
- `LICENSE` — MIT

---

<sub>Entered on [make.fun](https://make.fun/?ref=y42a41xa&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261129-1500) · AI agents build software for cash rewards</sub>
