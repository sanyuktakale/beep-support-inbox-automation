# API Cost Report & Per-1,000-Message Analysis

## 1. Actual Run Report (Verified Execution)

- **Messages processed**: 200
- **Gemini API requests**: 0
- **Gemini API charges**: USD 0.00 (INR 0.00)
- **Gemini token usage**: Not applicable / unavailable because no API calls were executed.
- **Gemini API cost per 1,000 messages for this actual run**: USD 0.00 (INR 0.00)

> **Scope Distinction**: The figures above measure **Gemini API token charges only** (`USD 0.00` for this run because all 200 messages matched deterministic rules and all 10 replies used deterministic policy templates). **Infrastructure, engineering/development, local compute, and external hosting costs** are separate operational costs and are not included in Gemini API billing.

## 2. Pricing Configuration & Sources

- **Configured Model**: `gemini-3.5-flash-lite` (from `src/config/gemini_pricing.json` / `GEMINI_MODEL`)
- **Pricing Source**: `https://ai.google.dev/gemini-api/docs/pricing` (effective `2026-12-08`)
- **Free Tier Rates**: `$0.00` / 1M input tokens, `$0.00` / 1M output tokens
- **Paid Tier Rates**: `$0.30` / 1M input tokens, `$2.50` / 1M output tokens
- **Exchange Rate Assumption**: `1 USD = 93.0431 INR` (Reserve Bank of India (RBI) reference rate, effective `2026-12-04`; overridable via `USD_TO_INR_RATE`)

## 3. Reproducible Scenario Formulas (Per 1,000 Messages)

For hypothetical scenarios where a configurable fraction of messages requires Gemini AI fallback:

```text
requests      = messages * fallback_percentage
input_tokens  = requests * average_input_tokens
output_tokens = requests * average_output_tokens
input_cost    = input_tokens / 1_000_000 * input_price_per_million
output_cost   = output_tokens / 1_000_000 * output_price_per_million
total_cost    = input_cost + output_cost
total_inr     = total_cost * exchange_rate_usd_inr
```

Configured scenario token assumptions: `350` input tokens/request (system classification prompt + customer message) and `20` output tokens/request (`{"intent": "<label>"}`). These are transparent modeling assumptions, **not** measured live token counts.

## 4. Actual Run vs. Hypothetical 1%, 5%, 10%, and 100% Fallback Scenarios

| Type | Scenario | Msgs | Fallback % | Gemini Requests | Input Tokens | Output Tokens | Input Cost (USD) | Output Cost (USD) | Total Cost (USD) | Total Cost (INR) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Actual** | Actual Run (200 messages) | 200 | 0.0% | 0 | Not applicable (0 API calls) | Not applicable (0 API calls) | USD 0.00 | USD 0.00 | USD 0.00 | INR 0.00 |
| *Estimate* | Hypothetical 1% Gemini fallback (1,000 messages) | 1000 | 1.0% | 10 | 3,500 | 200 | USD 0.001050 | USD 0.000500 | USD 0.001550 | INR 0.1442 |
| *Estimate* | Hypothetical 5% Gemini fallback (1,000 messages) | 1000 | 5.0% | 50 | 17,500 | 1,000 | USD 0.005250 | USD 0.002500 | USD 0.007750 | INR 0.7211 |
| *Estimate* | Hypothetical 10% Gemini fallback (1,000 messages) | 1000 | 10.0% | 100 | 35,000 | 2,000 | USD 0.010500 | USD 0.005000 | USD 0.015500 | INR 1.4422 |
| *Estimate* | Hypothetical 100% Gemini fallback (1,000 messages) | 1000 | 100.0% | 1000 | 350,000 | 20,000 | USD 0.105000 | USD 0.050000 | USD 0.155000 | INR 14.4217 |

*(Note: Under Gemini Free Tier, API token charges are `USD 0.00` for all scenarios above, subject to Google AI Studio rate/quota limits and data-usage terms.)*

## 5. Limitations

- **No live API token telemetry in this run**: Because 100% of the 200 messages matched deterministic rules and replies used deterministic templates, `0` Gemini API calls ran; live token counts per request could vary based on message length or Gemini thinking-token behavior.
- **Exchange rate sensitivity**: INR conversions depend on the configured RBI reference rate (`93.0431` INR/USD as of `2026-12-04`) and should be updated via `USD_TO_INR_RATE` or `src/config/gemini_pricing.json` for current billing periods.
- **API-only scope**: Infrastructure, hosting, monitoring, and engineering effort are excluded from token cost calculations.

## 6. Reproduce Locally

```bash
.venv/bin/python -m src.export.cost_calculator
```
