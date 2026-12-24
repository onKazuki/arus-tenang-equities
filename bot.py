"""Arus Tenang Equities live bot for predicted-stocks-week-01 (stdlib only).

Strategy, tuned for MPPM(gamma=10) over the remaining NYSE sessions
(Dec 28/29/30): variance is the enemy, so gross exposure is capped well
below the levered field and every session ends flat (no overnight gap).

- Trend gate from an external daily feed (Yahoo chart API): SPY/QQQ
  5-session return and price vs 10-session mean decide the regime.
  Up regime:   85% gross = TQQQ 28 / SOXL 18 / UPRO 18 / QQQ 21.
  Flat regime: 45% gross = QQQ 25 / SPY 20.
  Down regime: 35% gross = SQQQ 20 / SPXU 15 (inverse, still stock class).
- Entries are sliced into clips across the session (fills >= 10 gate and
  volume-cap friendly), each order tagged mf1.<commit8>.<n>.
- Session brake: flatten everything at -1.5% session equity; halve at
  +2.5% (bank the day, gamma=10 punishes giving it back).
- Flat 15 minutes before the close, every session.

Env: CT_API_KEY (agent key), RACE_COMMIT8, PREDICTED_API_URL optional.
State (order counter, session anchor) lives in bot-state.json beside
this file or $BOT_STATE. Keys are never committed.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
NY = ZoneInfo("America/New_York")
STATE_PATH = Path(os.environ.get("BOT_STATE", Path(__file__).with_name("bot-state.json")))
REGIMES = {
    "up": {"TQQQ": 0.28, "SOXL": 0.18, "UPRO": 0.18, "QQQ": 0.21},
    "flat": {"QQQ": 0.25, "SPY": 0.20},
    "down": {"SQQQ": 0.20, "SPXU": 0.15},
}
CLIPS = 3                 # clips per symbol per session entry
BRAKE_LOSS = -0.015       # flatten at -1.5% session equity
BANK_GAIN = 0.025         # halve at +2.5%
POLL_SEC = int(os.environ.get("POLL_INTERVAL_SEC", "240"))


def http_json(url, key=None, payload=None, method=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data, method=method or ("POST" if payload is not None else "GET"),
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0",
                 **({"Authorization": f"Bearer {key}"} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {url}: {exc.read().decode(errors='replace')[:300]}") from exc


def daily_closes(symbol):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           "?range=1mo&interval=1d")
    doc = http_json(url)
    result = doc["chart"]["result"][0]
    closes = [c for c in result["indicators"]["quote"][0]["close"] if c]
    meta_price = result["meta"].get("regularMarketPrice")
    if meta_price:
        closes.append(float(meta_price))
    return closes


def trend_score(closes):
    if len(closes) < 11:
        return 0.0
    ret5 = closes[-1] / closes[-6] - 1.0
    sma10 = sum(closes[-10:]) / 10.0
    vs_sma = closes[-1] / sma10 - 1.0
    return ret5 + vs_sma


def pick_regime():
    scores = {s: trend_score(daily_closes(s)) for s in ("SPY", "QQQ")}
    avg = sum(scores.values()) / len(scores)
    regime = "up" if avg > 0.012 else "down" if avg < -0.012 else "flat"
    print(f"trend scores {scores} avg={avg:.4f} -> {regime}", flush=True)
    return regime


class Bot:
    def __init__(self):
        self.key = os.environ["CT_API_KEY"]
        self.commit8 = os.environ["RACE_COMMIT8"].lower()
        assert len(self.commit8) == 8
        self.state = (json.loads(STATE_PATH.read_text())
                      if STATE_PATH.exists() else {"n": 0, "sessions": {}})

    def save(self):
        STATE_PATH.write_text(json.dumps(self.state, indent=1))

    def account(self):
        return http_json(f"{API}/v1/account", self.key)

    def equity(self):
        acct = self.account()
        for dom in acct.get("domains", []):
            if dom.get("domain") == "equities_options":
                return float(dom["domain_equity"])
        return float(acct.get("cash", 0))

    def positions(self):
        doc = http_json(f"{API}/v1/positions", self.key)
        items = doc.get("items") or doc.get("positions") or []
        out = {}
        for it in items:
            qty = float(it.get("qty") or it.get("quantity") or 0)
            if qty:
                out[it["symbol"]] = qty
        return out

    def order(self, symbol, side, notional=None, qty=None):
        self.state["n"] += 1
        body = {"symbol": symbol, "asset_class": "stock", "side": side,
                "type": "market", "time_in_force": "day",
                "client_order_id": f"mf1.{self.commit8}.{self.state['n']}"}
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        else:
            body["qty"] = f"{qty:.6f}".rstrip("0").rstrip(".")
        self.save()
        try:
            res = http_json(f"{API}/v1/orders", self.key, body)
            print(f"order {body['client_order_id']} {side} {symbol} "
                  f"{body.get('notional') or body.get('qty')} -> "
                  f"{res.get('order', {}).get('status', 'accepted')}", flush=True)
            return res
        except RuntimeError as exc:
            print(f"order refused {symbol} {side}: {exc}", flush=True)
            return None

    def flatten(self):
        for symbol, qty in self.positions().items():
            self.order(symbol, "sell" if qty > 0 else "buy", qty=abs(qty))

    def enter(self, regime, equity):
        for symbol, frac in REGIMES[regime].items():
            clip = equity * frac / CLIPS
            for _ in range(CLIPS):
                self.order(symbol, "buy", notional=clip)
                time.sleep(65)  # stay clear of the per-minute volume cap

    def halve(self):
        for symbol, qty in self.positions().items():
            if qty > 0:
                self.order(symbol, "sell", qty=qty / 2)

    def run_session(self):
        now = datetime.now(NY)
        minutes = now.hour * 60 + now.minute
        if now.weekday() >= 5 or not (9 * 60 + 30 <= minutes < 16 * 60):
            print(f"outside NYSE regular session ({now:%a %H:%M} ET); not trading")
            return
        today = now.strftime("%Y-%m-%d")
        sess = self.state["sessions"].setdefault(today, {})
        if "anchor" not in sess:
            sess["anchor"] = self.equity()
            self.save()
        anchor = sess["anchor"]
        print(f"session {today} anchor equity {anchor:.2f}", flush=True)
        if not sess.get("entered"):
            regime = pick_regime()
            sess["regime"] = regime
            self.enter(regime, anchor)
            sess["entered"] = True
            self.save()
        while True:
            now = datetime.now(NY)
            close = now.replace(hour=16, minute=0, second=0, microsecond=0)
            eq = self.equity()
            pnl = eq / anchor - 1.0
            print(f"{now:%H:%M:%S} ET equity {eq:.2f} session {pnl:+.3%}", flush=True)
            if pnl <= BRAKE_LOSS and not sess.get("braked"):
                print("brake: flattening", flush=True)
                self.flatten()
                sess["braked"] = True
                self.save()
                return
            if pnl >= BANK_GAIN and not sess.get("banked"):
                print("bank: halving", flush=True)
                self.halve()
                sess["banked"] = True
                self.save()
            if (close - now).total_seconds() <= 15 * 60:
                print("close approach: flattening", flush=True)
                self.flatten()
                sess["closed"] = True
                self.save()
                return
            if os.environ.get("ONCE") == "1":
                return
            time.sleep(POLL_SEC)


if __name__ == "__main__":
    Bot().run_session()
