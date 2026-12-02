"""A momentum-rotation bot for make.fun's 24-hour tokenized-stock race.

The universe is four xStocks (NVDAX, QQQX, SPYX, TSLAX) on one-minute
bars. The bot is long only and trades slowly on purpose: a full round
trip costs roughly 30-42 bps in fees, slippage and price impact, so it
only follows moves far larger than its costs.

Strategy:

- Every 30 bars, rank the four symbols by their trailing 240-bar
  (four-hour) return. The target is the top two whose return is above
  +0.35%.
- A position is built in three tranches (40% / 30% / 30% of its target
  size) on consecutive checks while the symbol stays in the target,
  and each position targets 49% of equity (the race caps a position at
  50%). Building in tranches keeps the bot active - the race only
  ranks bots that filled at least 20 orders - without paying extra
  impact, because impact is convex in size.
- A position is sold in two halves on consecutive checks once its
  symbol leaves the target or its four-hour return falls to zero; if
  the symbol comes back into the target in between, the exit is
  cancelled and the remaining half is held.
- Harvest: once a position is up 1.2% from the close at which it was
  entered, a quarter of it is sold once; if the symbol is still in the
  target at the next check, that quarter is bought back.
- Probe: if the bot has somehow not traded at all by bar 1250, it buys
  a 4% position in the current momentum leader and sells it on the
  next bar, so a freakishly quiet window cannot leave it with no
  filled trade at all.

The bot is a pure function of the bars it is sent: no clock, no
environment, no randomness, so both graded runs agree byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

LOOKBACK = 240
CHECK_EVERY = 30
ENTER_RETURN = 0.0035
EXIT_RETURN = 0.0
TOP_N = 2
TARGET_FRACTION = 0.49
ENTRY_FRACS = (0.4, 0.3, 0.3)
HARVEST_AT_NUM = 1012  # +1.2% over the entry reference close, in thousandths
HARVEST_FRAC = 4       # sell one quarter
MAX_SLIPPAGE_BPS = 300
PROBE_BAR = 1250
PROBE_FRACTION = 0.04

_closes = {}       # symbol -> list of closes (raw ints), one per batch
_plans = {}        # symbol -> {"target": int quote units, "stage": int}
_exit_stage = {}   # symbol -> 0 after the first half is sold
_entry_ref = {}    # symbol -> close (raw) when its entry began
_harvested = {}    # symbol -> "sold" (rebuy pending) or "done"
_orders_sent = 0
_probe_stage = 0   # 0 = none, 1 = probe bought (sell next batch), 2 = done


def _returns(symbol):
    hist = _closes[symbol]
    if len(hist) <= LOOKBACK:
        return None
    return hist[-1] / hist[-1 - LOOKBACK] - 1.0


def _buy(state, symbol, notional, cash_left):
    """Append-sized buy: returns (order, spent) or (None, 0)."""
    global _orders_sent
    notional = min(notional, cash_left, state.weight_room(symbol))
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    if notional < min_notional:
        return None, 0
    _orders_sent += 1
    return {
        "side": "buy",
        "symbol": symbol,
        "notional_quote_units": int(notional),
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }, int(notional)


def _sell(symbol, qty):
    global _orders_sent
    _orders_sent += 1
    return {
        "side": "sell",
        "symbol": symbol,
        "qty": int(qty),
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def on_batch(state, batch):
    global _probe_stage
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    for symbol in symbols:
        close = state.close(symbol)
        if close is not None:
            _closes.setdefault(symbol, []).append(close)
    if state.warming_up:
        return []
    if any(len(_closes.get(s, ())) <= LOOKBACK for s in symbols):
        return []

    held = {}
    for symbol in symbols:
        pos = state.positions.get(symbol)
        if pos is not None and pos.qty > 0:
            held[symbol] = pos.qty

    # Probe exit comes before everything: it is sold on the next batch.
    if _probe_stage == 1:
        _probe_stage = 2
        if held:
            symbol = next(iter(held))
            return [_sell(symbol, held[symbol])]
        return []

    if state.seq % CHECK_EVERY != 0:
        # Late probe: never traded at all in a very quiet window.
        if _orders_sent == 0 and _probe_stage == 0 and not held:
            scored = state.seq - state.warmup_bars
            if scored >= PROBE_BAR:
                rets = {s: _returns(s) for s in symbols}
                leader = max(symbols, key=lambda s: rets[s])
                order, _ = _buy(state, leader, int(state.cash * PROBE_FRACTION), state.cash)
                if order is not None:
                    _probe_stage = 1
                    return [order]
        return []

    rets = {s: _returns(s) for s in symbols}
    ranked = sorted(symbols, key=lambda s: -rets[s])
    target = [s for s in ranked if rets[s] > ENTER_RETURN][:TOP_N]

    orders = []
    cash_left = state.cash

    # Exits: a held symbol that left the target, or whose momentum died,
    # is sold in two halves on consecutive checks.
    for symbol in symbols:
        if symbol in held:
            if symbol not in target or rets[symbol] < EXIT_RETURN:
                stage = _exit_stage.get(symbol, 0)
                qty = held[symbol] // 2 if stage == 0 else held[symbol]
                if qty <= 0:
                    qty = held[symbol]  # a dust remainder leaves whole, never as a zero-qty order
                orders.append(_sell(symbol, qty))
                _exit_stage[symbol] = stage + 1
                _plans.pop(symbol, None)
                if stage >= 1:
                    _entry_ref.pop(symbol, None)
                    _harvested.pop(symbol, None)
            else:
                _exit_stage.pop(symbol, None)
    if orders:
        return orders

    # Harvest rebuy: a harvested quarter goes back on while the symbol
    # is still in the target.
    for symbol in symbols:
        if _harvested.get(symbol) == "sold" and symbol in target and symbol in held:
            want = _entry_ref[symbol]["target"] // HARVEST_FRAC
            room = state.weight_room(symbol)
            order, spent = _buy(state, symbol, min(want, room), cash_left)
            if order is not None:
                orders.append(order)
                cash_left -= spent
            _harvested[symbol] = "done"

    # Harvest: sell a quarter of a position up 1.2% from its entry close.
    for symbol in target:
        if symbol in held and symbol in _entry_ref and _harvested.get(symbol) is None:
            ref = _entry_ref[symbol]["close"]
            if _closes[symbol][-1] * 1000 >= ref * HARVEST_AT_NUM:
                qty = held[symbol] // HARVEST_FRAC
                if qty > 0 and state.value(symbol, qty) >= int(state.hello["fees"]["min_notional_quote_units"]):
                    orders.append(_sell(symbol, qty))
                    _harvested[symbol] = "sold"

    # Entries: build each new target position in tranches.
    for symbol in target:
        plan = _plans.get(symbol)
        if plan is not None and plan["stage"] < len(ENTRY_FRACS):
            want = int(plan["target"] * ENTRY_FRACS[plan["stage"]])
            order, spent = _buy(state, symbol, want, cash_left)
            if order is not None:
                orders.append(order)
                cash_left -= spent
            plan["stage"] += 1
        elif symbol not in held and plan is None:
            target_usd = int(state.equity * TARGET_FRACTION)
            want = int(target_usd * ENTRY_FRACS[0])
            order, spent = _buy(state, symbol, want, cash_left)
            if order is not None:
                orders.append(order)
                cash_left -= spent
                _plans[symbol] = {"target": target_usd, "stage": 1}
                _entry_ref[symbol] = {"close": _closes[symbol][-1], "target": target_usd}
                _exit_stage.pop(symbol, None)  # a fresh position exits in halves again, as designed

    return orders


makefun_bars.run(on_batch)
