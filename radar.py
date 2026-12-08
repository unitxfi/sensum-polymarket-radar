#!/usr/bin/env python3
"""sensum-polymarket-radar — Live Polymarket + Sensum L0/GDI Scanner & Combo Correlation Auditor.

Zero external dependencies (pure Python 3.10+ stdlib).
Connects live Polymarket Gamma API markets to Sensum (https://sensumai.org/mcp) to:
  1. Filter out sports/esports props and focus on Crypto, Compute/AI, Macro, Finance & Geopolitics.
  2. Run fast sentinel checks (`prediction_market_pulse`) for rumor spikes & GDI stealth flows.
  3. Escalate flagged markets to deep L0/L1/L2 provenance + GDI tape verification (`prediction_market_edge`).
  4. Audit 2-5 leg Polymarket Combos for hidden GDI conditional correlation vs naive parlay pricing.
  5. Log timestamped signals into a local append-only paper ledger (`paper_ledger.jsonl`).

Disclaimer: Read-only research & risk telemetry tool. Never executes trades or requests private keys.
Not investment advice.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_MCP_URL = "https://sensumai.org/mcp?ch=polymarket-radar"
DEFAULT_X402_BASE = "https://sensumai.org/api/v1/x402"
POLYMARKET_GAMMA_URL = "https://gamma-api.polymarket.com/markets"

SPORTS_EXCLUDE = (
    "nfl", "nba", "nhl", "mlb", "ufc", "fifa", "premier league", "champions league",
    "super bowl", "world cup", "tennis", "esports", "cs2", "dota", "valorant", "vs.",
    "cowboys", "seahawks", "lakers", "celtics", "yankees", "arsenal", "barcelona",
    "match", "playoffs", "mvp", "touchdown", "rebounds", "goals scored",
)


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict[str, str], Any]:
    req_headers = {
        "User-Agent": "sensum-polymarket-radar/1.0 (+https://github.com/unitxfi/sensum-polymarket-radar)",
        "Accept": "application/json, text/event-stream",
    }
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, hdrs, _parse_mcp_or_json(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in exc.headers.items()}
        try:
            body = json.loads(raw)
        except Exception:
            body = {"raw": raw[:400]}
        return exc.code, hdrs, body


def _parse_mcp_or_json(raw: str) -> Any:
    raw = raw.strip()
    if not raw:
        return {}
    if raw.startswith("event:") or "\ndata:" in raw:
        for line in raw.splitlines():
            if line.startswith("data:"):
                chunk = line[5:].strip()
                if chunk:
                    try:
                        return json.loads(chunk)
                    except Exception:
                        pass
    return json.loads(raw)


def call_sensum_mcp(
    mcp_url: str,
    tool_name: str,
    arguments: dict[str, Any],
    api_key: str | None = None,
) -> dict[str, Any]:
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    rpc = {
        "jsonrpc": "2.0",
        "id": int(time.time() * 1000) % 1_000_000,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    }
    status, _, body = _http_json(mcp_url, method="POST", payload=rpc, headers=headers, timeout=30.0)
    if status != 200 or not isinstance(body, dict):
        return {"ok": False, "error": f"HTTP {status}: {body}"}
    if "error" in body:
        return {"ok": False, "error": body["error"]}
    result = body.get("result") or {}
    if isinstance(result.get("structuredContent"), dict):
        return result["structuredContent"]
    content = result.get("content") or []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                return json.loads(item["text"])
            except Exception:
                return {"ok": True, "text": item["text"]}
    return {"ok": False, "error": "Empty MCP response"}


def fetch_polymarket_markets(limit: int = 40, min_volume_24h: float = 15_000.0) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode(
        {
            "active": "true",
            "closed": "false",
            "order": "volume24hr",
            "ascending": "false",
            "limit": str(max(limit, 30)),
        }
    )
    status, _, body = _http_json(f"{POLYMARKET_GAMMA_URL}?{qs}", timeout=15.0)
    if status != 200 or not isinstance(body, list):
        raise RuntimeError(f"Polymarket Gamma API returned HTTP {status}")

    filtered: list[dict[str, Any]] = []
    for m in body:
        q = str(m.get("question") or "").strip()
        if not q:
            continue
        q_low = q.lower()
        if any(tok in q_low for tok in SPORTS_EXCLUDE):
            continue
        vol24 = float(m.get("volume24hr") or 0.0)
        if vol24 < min_volume_24h:
            continue
        prices_raw = m.get("outcomePrices")
        if isinstance(prices_raw, str):
            try:
                prices_raw = json.loads(prices_raw)
            except Exception:
                prices_raw = []
        if not isinstance(prices_raw, list) or not prices_raw:
            continue
        try:
            yes_p = float(prices_raw[0])
        except Exception:
            continue
        if yes_p <= 0.02 or yes_p >= 0.98:
            # Skip already-resolved / near-certain markets
            continue
        chg = float(m.get("oneDayPriceChange") or 0.0)
        filtered.append(
            {
                "slug": str(m.get("slug") or ""),
                "question": q,
                "yes_price": round(yes_p, 4),
                "price_change_24h": round(chg, 4),
                "volume_24h_usd": round(vol24, 2),
                "liquidity_usd": round(float(m.get("liquidityNum") or 0.0), 2),
            }
        )
        if len(filtered) >= limit:
            break
    return filtered


def append_paper_ledger(ledger_path: Path, record: dict[str, Any]) -> None:
    record_with_ts = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        **record,
    }
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record_with_ts, ensure_ascii=False) + "\n")


def send_webhook(webhook_url: str, text: str) -> None:
    if not webhook_url:
        return
    try:
        # Compatible with Discord (`content`) and generic Slack/webhook (`text`)
        _http_json(webhook_url, method="POST", payload={"content": text, "text": text}, timeout=10.0)
    except Exception as exc:
        print(f"[warn] webhook delivery failed: {exc}", file=sys.stderr)


def run_combo_audit(
    mcp_url: str,
    legs: list[dict[str, Any]],
    *,
    combo_quoted_price: float | None = None,
    api_key: str | None = None,
    ledger_path: Path | None = None,
    webhook_url: str = "",
) -> dict[str, Any]:
    args: dict[str, Any] = {"legs": legs}
    if combo_quoted_price is not None:
        args["combo_quoted_price"] = combo_quoted_price
    res = call_sensum_mcp(mcp_url, "prediction_market_edge", args, api_key=api_key)
    if not res.get("ok"):
        print(f"[error] Combo audit failed: {res.get('error')}")
        return res

    pa = res.get("pricing_audit") or {}
    gate = res.get("trade_risk_gate") or {}
    print("\n" + "=" * 78)
    print(f"POLYMARKET COMBO GDI AUDIT | Verdict: {res.get('combo_verdict')}")
    print("=" * 78)
    for lg in res.get("legs") or []:
        print(
            f"  Leg {lg['index'] + 1} [{lg['side']} @ {lg['market_price']:.2%}] "
            f"({lg['primary_asset']} | GDI={lg['gdi_verdict']} | light={lg['risk_light']}) "
            f"-> {lg['question'][:68]}"
        )
    print("-" * 78)
    print(
        f"  Naive Independent Prob : {pa.get('naive_independent_prob', 0):.4f} "
        f"({pa.get('quoted_payout_multiplier', 0)}x quoted)"
    )
    print(
        f"  GDI Calibrated Joint   : {pa.get('gdi_calibrated_joint_prob', 0):.4f} "
        f"({pa.get('fair_payout_multiplier', 0)}x fair)"
    )
    print(
        f"  Combo Correlation Edge : {pa.get('combo_correlation_edge_bps', 0):+d} bps "
        f"(EV Ratio: {pa.get('fair_to_quoted_ev_ratio', 0):.3f}x)"
    )
    for pair in res.get("pairwise_gdi_correlations") or []:
        print(
            f"  Pair ({pair['asset_i']} <-> {pair['asset_j']}): "
            f"rho={pair['estimated_gdi_correlation']:+.3f} | "
            f"hops={pair['shortest_graph_hops']} | paths={pair['hidden_path_count']} "
            f"({pair['coupling_source']})"
        )
    print(
        f"  Pre-Trade Risk Gate    : {gate.get('decision')} "
        f"(scale={gate.get('position_scale_factor')})"
    )
    print("=" * 78)

    if ledger_path is not None:
        append_paper_ledger(
            ledger_path,
            {
                "kind": "COMBO_AUDIT",
                "combo_verdict": res.get("combo_verdict"),
                "pricing_audit": pa,
                "trade_risk_gate": gate,
                "legs": legs,
            },
        )
    if webhook_url and abs(int(pa.get("combo_correlation_edge_bps") or 0)) >= 350:
        msg = (
            f"[Sensum Combo Radar] {res.get('combo_verdict')} | "
            f"Naive={pa.get('naive_independent_prob'):.3f} vs GDI={pa.get('gdi_calibrated_joint_prob'):.3f} "
            f"({pa.get('combo_correlation_edge_bps'):+d} bps, Gate={gate.get('decision')})"
        )
        send_webhook(webhook_url, msg)
    return res


def run_market_scan(
    mcp_url: str,
    *,
    limit: int = 10,
    deep_limit: int = 3,
    auto_combos: bool = True,
    api_key: str | None = None,
    ledger_path: Path | None = None,
    webhook_url: str = "",
) -> None:
    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}] Fetching active non-sports Polymarket markets...")
    markets = fetch_polymarket_markets(limit=limit)
    if not markets:
        print("No active non-sports markets matched filters.")
        return

    print(f"Found {len(markets)} active financial/macro/crypto/geopolitical markets. Running Sensum Pulse...\n")
    print(f"{'LIGHT':<7} {'YES':>6} {'24H':>7} {'ASSET':<6} {'ALERT TYPE':<30} {'QUESTION'}")
    print("-" * 110)

    escalated: list[tuple[dict[str, Any], dict[str, Any]]] = []
    pulse_hits: list[tuple[dict[str, Any], dict[str, Any]]] = []

    for m in markets:
        pulse = call_sensum_mcp(
            mcp_url,
            "prediction_market_pulse",
            {
                "question": m["question"],
                "slug": m["slug"],
                "yes_price": m["yes_price"],
                "price_change_24h": m["price_change_24h"],
            },
            api_key=api_key,
        )
        light = str(pulse.get("pulse_light") or "ERR")
        asset = str(pulse.get("primary_asset") or "-")
        alert = str(pulse.get("alert_type") or pulse.get("error") or "-")[:29]
        print(
            f"{light:<7} {m['yes_price']:>5.1%} {m['price_change_24h']:>+6.1%} "
            f"{asset:<6} {alert:<30} {m['question'][:48]}"
        )
        pulse_hits.append((m, pulse))
        if pulse.get("escalate_to_deep_edge"):
            escalated.append((m, pulse))

    if escalated:
        print(f"\nEscalating top {min(deep_limit, len(escalated))} flagged market(s) to Deep L0 + GDI Edge Verification...")
        for m, _ in escalated[:deep_limit]:
            edge = call_sensum_mcp(
                mcp_url,
                "prediction_market_edge",
                {
                    "legs": [
                        {
                            "question": m["question"],
                            "slug": m["slug"],
                            "side": "YES",
                            "market_price": m["yes_price"],
                            "price_change_24h": m["price_change_24h"],
                        }
                    ]
                },
                api_key=api_key,
            )
            if not edge.get("ok"):
                continue
            band = edge.get("calibrated_prob_band") or {}
            bps = int(edge.get("mispricing_bps") or 0)
            regime = edge.get("edge_regime")
            print(
                f"  -> [{regime}] {m['question'][:60]} | Market={m['yes_price']:.2%} | "
                f"Sensum Band={band.get('low', 0):.2%}-{band.get('high', 0):.2%} "
                f"({bps:+d} bps, conf={edge.get('confidence')})"
            )
            if ledger_path is not None and abs(bps) >= 300:
                append_paper_ledger(
                    ledger_path,
                    {
                        "kind": "SINGLE_EDGE",
                        "slug": m["slug"],
                        "question": m["question"],
                        "market_price": m["yes_price"],
                        "edge_regime": regime,
                        "mispricing_bps": bps,
                        "calibrated_prob_band": band,
                        "confidence": edge.get("confidence"),
                    },
                )
            if webhook_url and abs(bps) >= 500:
                send_webhook(
                    webhook_url,
                    f"[Sensum Prediction Radar] {regime} ({bps:+d} bps) | {m['question']} | YES={m['yes_price']:.1%}",
                )

    # Auto-build a live 2-leg Combo from the first 2 distinct markets in the same or coupled verticals
    if auto_combos and len(pulse_hits) >= 2:
        chosen: list[dict[str, Any]] = []
        seen_q: set[str] = set()
        for m, p in pulse_hits:
            if m["question"] in seen_q:
                continue
            if p.get("vertical") not in ("SPORTS_LOW_EDGE", None):
                seen_q.add(m["question"])
                chosen.append(
                    {
                        "question": m["question"],
                        "slug": m["slug"],
                        "side": "YES",
                        "market_price": m["yes_price"],
                    }
                )
            if len(chosen) == 2:
                break
        if len(chosen) == 2:
            run_combo_audit(
                mcp_url,
                chosen,
                api_key=api_key,
                ledger_path=ledger_path,
                webhook_url=webhook_url,
            )


def show_x402_preview() -> None:
    print("Inspecting live Base Mainnet x402 v2 payment challenges from https://sensumai.org ...\n")
    for method, path in (("GET", "/prediction-pulse"), ("POST", "/prediction-edge")):
        status, hdrs, body = _http_json(f"{DEFAULT_X402_BASE}{path}", method=method, timeout=15.0)
        accept = (body.get("accepts") or [{}])[0] if isinstance(body, dict) else {}
        print(
            f"  {method:<4} {DEFAULT_X402_BASE}{path} -> HTTP {status} | "
            f"network={accept.get('network')} | amount={accept.get('amount')} USDC atomic | "
            f"header_present={'payment-required' in hdrs}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Polymarket + Sensum L0/GDI Live Radar & Combo Correlation Auditor (Paper Mode)."
    )
    parser.add_argument("--mode", choices=["paper"], default="paper", help="Read-only paper tracking mode.")
    parser.add_argument("--mcp-url", default=os.environ.get("SENSUM_MCP_URL", DEFAULT_MCP_URL))
    parser.add_argument("--api-key", default=os.environ.get("SENSUM_API_KEY", ""), help="Optional Sensum Bearer API key.")
    parser.add_argument("--limit", type=int, default=8, help="Number of active non-sports Polymarket markets to scan.")
    parser.add_argument("--deep-limit", type=int, default=3, help="Max flagged markets to escalate to deep edge check.")
    parser.add_argument("--combo-file", type=str, default="", help="Path to a JSON combo preset file to audit.")
    parser.add_argument("--no-auto-combo", action="store_true", help="Disable automatic 2-leg live combo pairing.")
    parser.add_argument("--ledger", type=str, default="paper_ledger.jsonl", help="Append-only JSONL paper ledger path.")
    parser.add_argument("--webhook-url", default=os.environ.get("RADAR_WEBHOOK_URL", ""), help="Optional Discord/Slack webhook.")
    parser.add_argument("--watch", type=int, default=0, help="Poll interval in seconds (0 = run once).")
    parser.add_argument("--x402-preview", action="store_true", help="Inspect live x402 HTTP 402 payment challenges and exit.")
    args = parser.parse_args()

    if args.x402_preview:
        show_x402_preview()
        return 0

    ledger_path = Path(args.ledger) if args.ledger else None
    api_key = args.api_key.strip() or None

    if args.combo_file:
        cfg = json.loads(Path(args.combo_file).read_text(encoding="utf-8"))
        run_combo_audit(
            args.mcp_url,
            cfg["legs"],
            combo_quoted_price=cfg.get("combo_quoted_price"),
            api_key=api_key,
            ledger_path=ledger_path,
            webhook_url=args.webhook_url,
        )
        return 0

    while True:
        try:
            run_market_scan(
                args.mcp_url,
                limit=args.limit,
                deep_limit=args.deep_limit,
                auto_combos=not args.no_auto_combo,
                api_key=api_key,
                ledger_path=ledger_path,
                webhook_url=args.webhook_url,
            )
        except Exception as exc:
            print(f"[error] Scan cycle failed: {exc}", file=sys.stderr)
        if args.watch <= 0:
            break
        print(f"\nSleeping {args.watch}s before next scan cycle (Ctrl+C to stop)...")
        time.sleep(args.watch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
