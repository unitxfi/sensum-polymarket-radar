# Sensum Polymarket Radar

[![MCP Registry](https://img.shields.io/badge/MCP_Registry-org.sensumai%2Fsensum-2563eb)](https://registry.modelcontextprotocol.io/v0/servers?search=sensumai)
[![x402scan](https://img.shields.io/badge/x402scan-6%2F6_Base_Mainnet_USDC-0ea5e9)](https://www.x402scan.com/server/0f55c4f6-173c-4ecd-a913-e46adb2895c8)
[![8004scan BSC](https://img.shields.io/badge/ERC--8004_BSC-%23422689-f59e0b)](https://www.8004scan.io/agents/bsc/422689)
[![8004scan X Layer](https://img.shields.io/badge/ERC--8004_X_Layer-%2316481-111827)](https://www.8004scan.io/agents/xlayer/16481)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e)](./LICENSE)

**Zero-dependency Python radar for Polymarket markets & multi-leg Combos**, powered by [Sensum (Xiaogan)](https://sensumai.org) L0/L1/L2 reality verification and cross-market GDI physical-field coupling.

Most prediction-market bots only scrape Twitter sentiment and orderbooks — leaving them blind to two massive edges:
1. **Rumor spikes vs. Primary L0 reality**: Detecting when social rumors spike a market without L0 primary filings or external market tape confirmation (`NOISE_SPIKE_FADE_CHECK` vs. `STEALTH_FLOW_FRONT_RUN_ALERT`).
2. **Polymarket Combos conditional correlation**: When multi-leg Combos are priced near naive independence $P(A) \cdot P(B)$ despite strong physical supply-chain or macro coupling $P(A \cap B) = P(A) \cdot P(B \mid A)$, or when hidden crowding conflicts silently wreck a parlay.

---

## Architecture

```text
Polymarket Gamma API (Live Active Markets)
        │  filter out sports/esports; focus on Crypto, Compute/AI, Macro, Finance, Geopolitics
        ▼
Stage 1: Sensum Fast Sentinel Pulse (`prediction_market_pulse` — MCP or $0.002 x402)
        │  24h L0/L1/L2 primary-source hits + external asset GDI stress & divergence
        ▼  (escalate only flagged markets)
Stage 2: Sensum Deep Edge & Combo Auditor (`prediction_market_edge` — MCP or $0.02 x402)
        ├── Single Market: L0 provenance + debunked check + GDI tape calibration band
        └── 2–5 Leg Combo: GDI 1–3 hop graph coupling -> Gaussian Copula Joint Prob
                           vs. Naive Independent Parlay + Pre-Trade Risk Gate
        ▼
Append-Only Paper Ledger (`paper_ledger.jsonl`) + Optional Discord / Slack Webhook
```

---

## Quickstart (1-Command Instant Run — Zero `pip install`)

Run directly without even cloning:

```bash
# Node.js (npx) — instant 1-line execution
npx -y github:unitxfi/sensum-polymarket-radar --limit 6

# Python (uvx / pipx) — instant 1-line execution
uvx --from git+https://github.com/unitxfi/sensum-polymarket-radar sensum-radar --limit 6
```

Or clone and run with pure Python 3.10+ stdlib:

```bash
git clone https://github.com/unitxfi/sensum-polymarket-radar.git
cd sensum-polymarket-radar

# 1. Scan live non-sports Polymarket markets + auto-escalate flagged markets + live 2-leg Combo audit
python3 radar.py --limit 8 --deep-limit 3

# 2. Audit an AI supply-chain 2-leg Combo (NVDA + TSMC)
python3 radar.py --combo-file examples/ai_supply_chain_combo.json

# 3. Audit a Geopolitics & Energy 2-leg Combo (Shipping + Brent Crude)
python3 radar.py --combo-file examples/geopolitics_energy_combo.json

# 4. Run continuously every 5 minutes in paper-tracking mode with optional Discord/Slack alerts
python3 radar.py --watch 300 --webhook-url "$RADAR_WEBHOOK_URL"

# 5. Inspect live Base Mainnet x402 v2 HTTP 402 payment challenges ($0.002 / $0.02 USDC)
python3 radar.py --x402-preview
```

---

## Real Live Output Example

```text
[03:48:16 UTC] Fetching active non-sports Polymarket markets...
Found 6 active financial/macro/crypto/geopolitical markets. Running Sensum Pulse...

LIGHT      YES     24H ASSET  ALERT TYPE                     QUESTION
--------------------------------------------------------------------------------------------------------------
GREEN   97.5%  +0.4% SPY    CALM_NO_EDGE                   Will the Fed increase interest rates by 25 bps ...
YELLOW  42.5%  -1.1% BTC    DIVERGENCE_WATCH               Will Bitcoin dip to $40,000 by December 31, 2026
GREEN    8.4%  +0.2% GLD    CALM_NO_EDGE                   Russia military action against an EU country ...
YELLOW   3.0%  -1.1% BTC    DIVERGENCE_WATCH               Will Satoshi move any Bitcoin in 2026?
GREEN    8.5%  +1.4% USO    CALM_NO_EDGE                   US announces end of Iranian blockade by December
YELLOW  20.3%  +0.0% BTC    DIVERGENCE_WATCH               Will Bitcoin dip to $35,000 by December 31, 2026

Escalating top 2 flagged market(s) to Deep L0 + GDI Edge Verification...
  -> [L0_CONFIRMED_TREND] Will Bitcoin dip to $40,000 by December 31, 2026? | Market=42.55% | Sensum Band=35.35%-43.35% (-320 bps, conf=0.68)

==============================================================================
POLYMARKET COMBO GDI AUDIT | Verdict: CROWDING_OR_RISK_GATE_BLOCK
==============================================================================
  Leg 1 [YES @ 40.00%] (NVDA | GDI=REGIME_SHIFT_CONFIRMED | light=RED) -> Will NVIDIA beat Q4 datacenter revenue guidance?
  Leg 2 [YES @ 40.00%] (TSM  | GDI=BASELINE_CALM          | light=GREEN) -> Will TSMC CoWoS packaging revenue grow above 25% YoY?
------------------------------------------------------------------------------
  Naive Independent Prob : 0.1600 (6.25x quoted)
  GDI Calibrated Joint   : 0.2499 (4.0x fair)
  Combo Correlation Edge : +899 bps (EV Ratio: 1.562x)
  Pair (NVDA <-> TSM): rho=+0.560 | hops=1 | paths=3 (gdi_1hop_direct_edge)
  Pre-Trade Risk Gate    : BLOCK (scale=1.0)
==============================================================================
```

---

## Direct Protocol Integration (MCP & x402 Base Mainnet)

### Option A: Streamable HTTP MCP (Claude Code / Cursor / OpenClaw / LangChain)
```bash
claude mcp add --transport http sensum https://sensumai.org/mcp
```
Tools exposed: `prediction_market_pulse`, `prediction_market_edge`, `sensum_shock_verify`, `verify_catalyst`, `evaluate_trade_risk`, `query_sec_xbrl_history`, and more.

### Option B: Pay-Per-Call HTTP via x402 v2 (Base Mainnet USDC `eip155:8453`)
No API key or account signup required — discover all 6 endpoints via `https://sensumai.org/openapi.json` or [x402scan](https://www.x402scan.com/server/0f55c4f6-173c-4ecd-a913-e46adb2895c8):

| Endpoint | Method | Price (Base USDC) | Use Case |
|---|---:|---:|---|
| `/api/v1/x402/prediction-pulse` | `GET` | **$0.002** | High-frequency sentinel polling across active markets |
| `/api/v1/x402/prediction-edge` | `POST` | **$0.02** | Deep single-market L0+GDI check & 2–5 leg Combo correlation audit |
| `/api/v1/x402/shock-verify` | `GET` | **$0.01** | Narrative vs. live market GDI divergence |
| `/api/v1/x402/verify-catalyst` | `GET` | **$0.02** | L0/L1/L2 breaking rumor provenance & 2-hop spillover |
| `/api/v1/x402/sec-xbrl` | `GET` | **$0.02** | Zero-lookahead Point-in-Time SEC EDGAR XBRL history |
| `/api/v1/x402/evaluate-trade-risk` | `POST` | **$0.03** | Multi-leg pre-trade risk & supply-chain crowding gate |

---

## Safety & Disclaimer

- **Strictly read-only**: This tool never places orders, signs transactions, moves funds, or asks for private keys or exchange credentials.
- **Research telemetry only**: Outputs are deterministic L0 provenance checks, graph correlations, and statistical risk indicators — **not investment advice, trading recommendations, or guaranteed outcomes**.
