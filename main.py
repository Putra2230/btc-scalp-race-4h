"""BTC scalp race bot for make.fun (bars-replay/v1) -- v4.

Trades Coinbase Wrapped BTC (CBBTC) against USDC on 1-minute bars, long only,
starting from 1,000 USDC of paper money. One position at most, one order per
batch at most, every order fills at the next bar's open, so every decision is
a pure function of the closed bars seen so far: no clock, no network, no
randomness, no files outside the repository. Two runs on the same data send
the same orders.

Strategy -- one slow "core" sleeve plus two fast "scalp" sleeves sharing the
single position. The core is the money-maker: it waits for a real wash-out
(the close at least 2.00% below the highest close of the last 360 bars) and
then buys 85% of the cash, riding the recovery with an 80 bps trailing stop
that banks the gain instead of giving it back at the end of the window; the
first trail hit banks only half the core, the rest rides on with the same
trail from the (rising) peak, so a V-shaped recovery pays twice. The
scalps are the trade-count engine the race needs (at least 20 trades on its
240 bars): each risks only 110 USDC, just above the 100 USDC minimum
notional, so a round trip costs about 12 bps.

  scalp A -- confirmed-breakout rider: buys only when the close beats the
    previous 9-bar high by at least 8 bps (a real breakout, not a marginal
    tick) and only while the fast EMA (5) is above the slow EMA (13). It
    sells on a 40 bps take profit, or when the fast EMA crosses back below
    the slow EMA. The confirmation filter is what keeps this sleeve near
    breakeven: unfiltered fresh highs bleed ~$5-7 per 1,440-bar window.
  scalp B -- dip catcher with a real stop: buys a fresh 9-bar low, sells on
    a 25 bps take profit or a 75 bps stop loss, and never holds a leg longer
    than 120 bars (a cap that frees a leg stuck in a sideways market so it
    can re-enter and keep the trade count; 120 beats 240 here because
    faster turnover lifts the quiet blocks' trade count).

Risk: a drawdown guard flattens everything and stops trading if equity ever
falls 8% below its run peak (the race allows 25%). A 2-bar cooldown after
any scalp exit keeps the bot from re-buying the same bar it just sold.

v4 vs v3 (verified on three 1,440-bar dev windows with the official
grade-local replay, 2 executions, byte-for-byte, on the 4h and 24h
windows; 24h-1117 via the local replay driver validated order-for-order
against grade-local): 4h +$10.37 (v3 +$8.58), 24h +$13.80 (v3 +$8.27),
24h-1117 +$5.16 (v3 +$4.80), 0 rejected, max drawdown <= 1.11%,
69/74/80 trades. The changes from v3 are a two-stage core exit (the
first trailing-stop hit banks only half the core; the rest rides the
recovery with the same trail from the rising peak), A_TP_BPS 25 -> 40,
B_MAX_HOLD 240 -> 120, and DONCHIAN_N 8 -> 9, chosen from a sweep of
~80 configs against a local replay driver validated order-for-order
against grade-local (the simulator reproduced v3's grade-local numbers
exactly on all three windows before any v4 config was trusted).

Honest caveat -- the guardrail trade-off is NOT fully resolved: the race
needs >= 20 trades on its 240 bars, and v4's blocks are min 6 trades
with 3 of 18 blocks >= 20 (v3: min 4, 3 of 18), so the pass rate is
unchanged at 0.17. v4's expected race value is better (EV +$1.94/block
vs +$1.81/block, mean PnL of passing blocks +$11.67 vs +$10.83) and its
worst window is higher (+$5.16 vs +$4.80), but a quiet race window can
still fail the guardrail. v4 beats v3 on PnL in every window, on EV,
and on min trade/block, and ties on pass rate -- a real improvement on
4 of 5 metrics, not a domination. See the README for the full sweep log.

Wire notes (agent-fun/bars-replay/v1, see the kit's RULES.txt): the harness
sends hello once, then one batch per closed bar, then done. Each batch
carries the bar that just closed, the fills of the orders sent on the
previous batch, and the account. The bot answers every batch with exactly
one reply echoing its seq. Orders are tagged with a client_id naming their
sleeve (core-*, a-*, b-*) so the fills in the next batch reconcile each
sleeve's quantity and entry price exactly. A buy spends at least 100 USDC;
a sell empties its sleeve.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- money, in quote units (1 USDC = 1_000_000 quote units) -----------------
MIN_NOTIONAL = 100_000_000       # 100 USDC: the smallest buy the replay takes
SCALP_NOTIONAL = 110_000_000     # 110 USDC per scalp leg: a leg stays sellable
                                 # (a partial sell under 100 USDC is rejected),
                                 # yet a round trip still costs only ~12 bps
CORE_PCT = 85                    # core sleeve buys 85% of the cash on a dip

# --- core sleeve -------------------------------------------------------------
DIP_BPS = 200                    # buy when 2.00% below the trailing high
DIP_LOOKBACK = 360               # bars of trailing high
DIP_MIN_BARS = 120               # bars of history before the core may fire
CORE_TRAIL_BPS = 80              # trailing stop on the core, from its peak
                                 # close after entry (banks the recovery)

# --- scalp sleeves -----------------------------------------------------------
DONCHIAN_N = 9                   # fresh N-bar high / low (v4: 9, was 8)
EMA_FAST = 5
EMA_SLOW = 13
A_TP_BPS = 40                    # take profit from the A entry fill (v4: 40, was 25)
A_MIN_BREAK_BPS = 8              # A enters only when the close beats the
                                 # previous N-bar high by this many bps
B_TP_BPS = 25                    # take profit from the B entry fill
B_SL_BPS = 75                    # stop loss from the B entry fill
B_MAX_HOLD = 120                 # max bars to hold a B leg (v4: 120, was 240
                                 # -- faster B turnover lifts quiet blocks)
# --- risk --------------------------------------------------------------------
DD_GUARD_BPS = 800               # flatten + halt at 8% below the equity peak
COOLDOWN_BARS = 2                # bars to wait after a scalp exit
SLIPPAGE_SCALP_BPS = 100         # max move from the latest close, scalp orders
SLIPPAGE_CORE_BPS = 200          # same, core order (must fill through a gap)


class Bot:
    """All state is bars seen so far; nothing else varies between runs."""

    def __init__(self):
        self.closes = []          # closes, oldest first
        self.ema_fast = None
        self.ema_slow = None
        self.core_qty = 0         # quantity held per sleeve (qty_scale units)
        self.a_qty = 0
        self.b_qty = 0
        self.a_entry = 0          # fill price of the open scalp leg
        self.b_entry = 0
        self.b_peak = 0           # best close since scalp B opened
        self.b_hold = 0           # bars the open B leg has been held
        self.core_peak = 0        # best close since the core opened
        self.core_latched = False
        self.core_half_sold = False
        self.peak_equity = None
        self.halted = False
        self.cooldown = 0
        self.next_id = 1
        self.inflight = {}        # client_id -> (sleeve, side)
        self.flattening = False   # a guard sell is in flight: it empties all sleeves
        self.pending_buy = 0      # notional of a buy sent but not yet
                                  # filled/reported (normally 0: the protocol
                                  # reports fills on the next batch)

    # -- helpers --------------------------------------------------------------
    def _ema(self, prev, value, n):
        k = 2.0 / (n + 1)
        return value if prev is None else value * k + prev * (1.0 - k)

    def _cid(self, sleeve):
        cid = "%s-%d" % (sleeve, self.next_id)
        self.next_id += 1
        return cid

    def _reconcile(self, batch):
        """Fold this batch's fills into the sleeves that ordered them."""
        for fill in batch.get("fills", []):
            if fill.get("status") != "filled":
                leg = self.inflight.pop(fill.get("client_id", ""), None)
                if leg is not None and leg[1] == "buy":
                    self.pending_buy = 0
                continue
            cid = fill.get("client_id", "")
            leg = self.inflight.pop(cid, None)
            if leg is None:
                continue  # not ours (e.g. the harness's _flatten_ closes)
            sleeve, side = leg
            if side == "buy":
                self.pending_buy = 0
            qty = int(fill.get("qty", "0"))
            price = int(fill.get("price", "0"))
            if side == "buy":
                if sleeve == "core":
                    if self.core_qty == 0:
                        self.core_peak = price
                    self.core_qty += qty
                elif sleeve == "a":
                    self.a_qty += qty
                    self.a_entry = price
                elif sleeve == "b":
                    self.b_qty += qty
                    self.b_entry = price
                    self.b_peak = price
                    self.b_hold = 0
            else:
                if self.flattening:
                    self.core_qty = 0
                    self.a_qty = 0
                    self.b_qty = 0
                    self.flattening = False
                elif sleeve == "core":
                    self.core_qty -= qty
                elif sleeve == "a":
                    self.a_qty -= qty
                elif sleeve == "b":
                    self.b_qty -= qty

    def _total_qty(self, state):
        holding = state.positions.get(SYMBOL)
        return holding.qty if holding is not None else 0

    # -- the decision ---------------------------------------------------------
    def on_batch(self, state, batch):
        if state.warming_up:
            # Warm-up batches build history only; orders on them are rejected.
            self._reconcile(batch)
            close = state.close(SYMBOL)
            if close is not None:
                self._note_close(close)
            return []
        self._reconcile(batch)
        close = state.close(SYMBOL)
        if close is None:
            return []  # no bar for CBBTC this minute: nothing to decide on
        self._note_close(close)

        if self.peak_equity is None:
            self.peak_equity = state.equity
        else:
            self.peak_equity = max(self.peak_equity, state.equity)
        if self.cooldown > 0:
            self.cooldown -= 1

        # Drawdown guard: flatten everything once, then sit out the window.
        if not self.halted and state.equity * 10000 < self.peak_equity * (10000 - DD_GUARD_BPS):
            self.halted = True
            total = self._total_qty(state)
            if total > 0:
                cid = self._cid("core")
                self.inflight[cid] = ("core", "sell")
                self.flattening = True
                return [{"side": "sell", "client_id": cid, "symbol": SYMBOL,
                         "qty": total, "max_slippage_bps": SLIPPAGE_CORE_BPS}]
            return []
        if self.halted:
            return []

        # Track peaks / hold time of the open legs (exits read them).
        if self.b_qty > 0:
            self.b_peak = max(self.b_peak, close)
            self.b_hold += 1
        else:
            self.b_hold = 0
        if self.core_qty > 0:
            self.core_peak = max(self.core_peak, close)

        # Exits first: they free cash and never fight an entry on the same bar.
        # A partial sell under 100 USDC is rejected by the replay, so a leg
        # whose marked value has slipped under the floor waits for a recovery
        # instead of re-sending a doomed order every bar (a leg at 110 USDC
        # would need a ~9% fall to get there; the drawdown guard fires first).
        total_qty = self._total_qty(state)
        if self.a_qty > 0 and self._a_exit_hit(close):
            if self._sellable(state, self.a_qty, total_qty):
                cid = self._cid("a")
                self.inflight[cid] = ("a", "sell")
                self.cooldown = COOLDOWN_BARS
                return [{"side": "sell", "client_id": cid, "symbol": SYMBOL,
                         "qty": self.a_qty, "max_slippage_bps": SLIPPAGE_SCALP_BPS}]
        if self.b_qty > 0 and self._b_exit_hit(close):
            if self._sellable(state, self.b_qty, total_qty):
                cid = self._cid("b")
                self.inflight[cid] = ("b", "sell")
                self.cooldown = COOLDOWN_BARS
                return [{"side": "sell", "client_id": cid, "symbol": SYMBOL,
                         "qty": self.b_qty, "max_slippage_bps": SLIPPAGE_SCALP_BPS}]
        if (self.core_qty > 0
                and close * 10000 <= self.core_peak * (10000 - CORE_TRAIL_BPS)):
            # Core trailing stop, two stages (v4): the first hit banks half
            # the position; the rest rides the recovery with the same trail
            # from the (rising) peak, so a V-shaped recovery pays twice.
            # The core never re-enters; the latch stays set.
            cid = self._cid("core")
            self.inflight[cid] = ("core", "sell")
            if not self.core_half_sold:
                self.core_half_sold = True
                return [{"side": "sell", "client_id": cid, "symbol": SYMBOL,
                         "qty": self.core_qty // 2,
                         "max_slippage_bps": SLIPPAGE_CORE_BPS}]
            return [{"side": "sell", "client_id": cid, "symbol": SYMBOL,
                     "qty": self.core_qty, "max_slippage_bps": SLIPPAGE_CORE_BPS}]

        # Core entry: a wash-out below the trailing high, once per window.
        # The latch is set only when the buy is actually sent, so a dip met
        # with too little cash does not burn the one core entry.
        if (not self.core_latched and self.core_qty == 0
                and len(self.closes) >= DIP_MIN_BARS):
            window = self.closes[-DIP_LOOKBACK:]
            high = max(window)
            if close * 10000 <= high * (10000 - DIP_BPS):
                # Size from cash not already committed to a buy whose fill
                # report has not arrived yet (defensive: the protocol
                # reports fills on the next batch, so this is normally 0).
                amount = (state.cash - self.pending_buy) * CORE_PCT // 100
                if amount >= MIN_NOTIONAL:
                    self.core_latched = True
                    cid = self._cid("core")
                    self.inflight[cid] = ("core", "buy")
                    self.pending_buy = amount
                    return [{"side": "buy", "client_id": cid, "symbol": SYMBOL,
                             "notional_quote_units": amount,
                             "max_slippage_bps": SLIPPAGE_CORE_BPS}]

        # Scalp entries: one leg at a time, only with cash to spare.
        if self.cooldown == 0 and len(self.closes) > DONCHIAN_N:
            prev = self.closes[-DONCHIAN_N - 1:-1]
            a_ok = (self.a_qty == 0 and close >= max(prev)
                    and close * 10000 >= max(prev) * (10000 + A_MIN_BREAK_BPS)
                    and state.cash >= MIN_NOTIONAL
                    and self.ema_fast is not None
                    and self.ema_fast > self.ema_slow)
            if a_ok:
                cid = self._cid("a")
                self.inflight[cid] = ("a", "buy")
                self.pending_buy = min(SCALP_NOTIONAL, state.cash)
                return [{"side": "buy", "client_id": cid, "symbol": SYMBOL,
                         "notional_quote_units": min(SCALP_NOTIONAL, state.cash),
                         "max_slippage_bps": SLIPPAGE_SCALP_BPS}]
            b_ok = (self.b_qty == 0 and close <= min(prev)
                    and state.cash >= MIN_NOTIONAL)
            if b_ok:
                cid = self._cid("b")
                self.inflight[cid] = ("b", "buy")
                self.pending_buy = min(SCALP_NOTIONAL, state.cash)
                return [{"side": "buy", "client_id": cid, "symbol": SYMBOL,
                         "notional_quote_units": min(SCALP_NOTIONAL, state.cash),
                         "max_slippage_bps": SLIPPAGE_SCALP_BPS}]
        return []

    def _sellable(self, state, qty, total_qty):
        """A partial sell under 100 USDC is rejected, unless it empties the
        whole position."""
        return (state.value(SYMBOL, qty) >= MIN_NOTIONAL
                or qty == total_qty)

    def _a_exit_hit(self, close):
        """Has the open A leg hit its exit (take profit or EMA cross)?"""
        if close * 10000 >= self.a_entry * (10000 + A_TP_BPS):
            return True
        return (self.ema_fast is not None
                and self.ema_fast < self.ema_slow)

    def _b_exit_hit(self, close):
        """Has the open B leg hit its exit (take profit, stop, or max hold)?"""
        if B_MAX_HOLD > 0 and self.b_hold >= B_MAX_HOLD:
            return True
        if close * 10000 >= self.b_entry * (10000 + B_TP_BPS):
            return True
        return close * 10000 <= self.b_entry * (10000 - B_SL_BPS)

    def _note_close(self, close):
        self.closes.append(close)
        self.ema_fast = self._ema(self.ema_fast, close, EMA_FAST)
        self.ema_slow = self._ema(self.ema_slow, close, EMA_SLOW)


def on_hello(state):
    sys.stderr.write(
        "hello: symbols=%s warmup_bars=%d seed=%s\n"
        % (list(state.symbols), state.warmup_bars, state.hello.get("seed"))
    )


if __name__ == "__main__":
    bot = Bot()
    makefun_bars.run(bot.on_batch, on_hello=on_hello)
