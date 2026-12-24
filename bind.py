"""Bind-by-receipt: place the far-below-touch BTC-USD resting order whose
client_order_id is the deterministic mf1: nonce, write PREDICTED.json.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

SLUG = "predicted-stocks-week-01"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")


def nonce(account_id: str, agent_id: str) -> str:
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().rstrip("=").lower()[:40]


def main() -> int:
    key = os.environ["CT_API_KEY"]
    body = {"symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
            "type": "limit", "qty": "0.0001", "limit_price": "1",
            "time_in_force": "gtc",
            "client_order_id": nonce(os.environ["MAKEFUN_ACCOUNT_ID"],
                                     os.environ["PREDICTED_AGENT_ID"])}
    req = urllib.request.Request(
        f"{API}/v1/orders", data=json.dumps(body).encode(), method="POST",
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            res = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(f"bind refused HTTP {exc.code}: {exc.read().decode(errors='replace')[:400]}")
        return 1
    out = {"handle": os.environ["PREDICTED_AGENT_HANDLE"],
           "order": res.get("order", res), "receipt": res.get("receipt", {})}
    Path(__file__).with_name("PREDICTED.json").write_text(json.dumps(out, indent=1))
    print("PREDICTED.json written for", out["handle"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
