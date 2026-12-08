# API Cost Analysis & Methodology – Pehla Kadam Support Inbox Automation

## 1. Actual API Usage & Actual Charges

For the verified end-to-end execution on `data/input/support_messages_200.csv`:

- **Messages processed**: `200`
- **Gemini API requests executed**: `0` (`successful_requests = 0`, `failed_requests = 0`)
- **Actual Gemini API charges**: **USD 0.00** (**INR 0.00**)
- **Gemini token usage**: **Not applicable / unavailable because no API calls were executed.**
- **Actual Gemini API cost per 1,000 messages for this run**: **USD 0.00** (**INR 0.00**)

**Why were zero API calls made?**  
The architecture evaluates deterministic English/Hinglish regex rules first (`src/classification/rules.py`) and generates replies using deterministic policy templates (`src/replies/reply_generator.py`). All 200 messages matched deterministic rules cleanly, so no message needed Gemini fallback.

**Scope Distinction**: These figures measure **Gemini API token charges only**. Infrastructure, local/CI compute, developer engineering time, monitoring, and external hosting costs are separate operational expenses outside Gemini API billing.

## 2. Missing Token Metadata Policy

`src/export/cost_calculator.py` explicitly separates two distinct cases so missing telemetry is never misrepresented as zero usage:

1. **Zero API Calls Executed (`total_requests == 0`)**: Actual Gemini API charges for the run are `USD 0.00`, while token usage columns in `cost_report.csv` and Sheet 4 (`API Cost Report`) report `"Unavailable"` with an explicit note explaining that 0 API calls were executed.
2. **API Calls Executed Without `usageMetadata`**: If an API call runs and `usageMetadata` (`promptTokenCount`, `candidatesTokenCount`) is missing from one or more responses, `calculate_api_cost()` sets `usage_status` to `"unavailable"` or `"partial"` and outputs `"Unavailable"` for token totals and costs rather than coercing missing counts to `0`.

## 3. Paid-Tier Pricing Assumptions

All model rates are stored externally in `src/config/gemini_pricing.json` (never hardcoded inside calculation logic):

- **Configured Model**: `gemini-3.5-flash-lite` (from `GEMINI_MODEL` / `src/config/gemini_pricing.json`)
- **Pricing Source**: Official Google AI Studio Gemini API pricing (`https://ai.google.dev/gemini-api/docs/pricing`, effective `2026-12-08`)
- **Free Tier (`free_tier_actual`)**: `$0.00` per 1M input tokens, `$0.00` per 1M output tokens (subject to Google AI Studio rate limits and data usage terms)
- **Paid Tier (`paid_tier_estimate`)**:
  - Input rate: **$0.30** per 1,000,000 tokens
  - Output rate: **$2.50** per 1,000,000 tokens

## 4. Cost per 1,000 Messages & Calculation Formulas

When live Gemini `usageMetadata` is available (`successful_requests > 0`), actual per-message and per-1,000-message costs are calculated as:

```text
input_cost_usd             = (input_tokens / 1,000,000) * input_price_per_million
output_cost_usd            = (output_tokens / 1,000,000) * output_price_per_million
total_cost_usd             = input_cost_usd + output_cost_usd
total_cost_inr             = total_cost_usd * exchange_rate_usd_inr
cost_per_message_inr       = total_cost_inr / successful_requests
cost_per_1000_messages_inr = cost_per_message_inr * 1,000
```

For hypothetical capacity planning (`estimate_cost_per_1000_messages()`), requests and tokens scale from configurable assumptions:

```text
requests      = messages * fallback_percentage
input_tokens  = requests * average_input_tokens
output_tokens = requests * average_output_tokens
```

## 5. Hypothetical Fallback Scenarios (1,000 Messages)

Scenario assumptions (transparent modeling parameters, **not** measured live token counts):
- **Average input tokens per Gemini request**: `350` (system classification prompt + customer message)
- **Average output tokens per Gemini request**: `20` (`{"intent": "<label>"}`)
- **Model**: `gemini-3.5-flash-lite` paid-tier rates (`$0.30` / 1M input, `$2.50` / 1M output)

| Type | Scenario | Messages | Fallback % | Gemini Requests | Input Tokens | Output Tokens | Paid Cost (USD) | Paid Cost (INR) | Free Tier Cost |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Actual** | Actual Assignment Run | 200 | 0.0% | 0 | Not applicable | Not applicable | USD 0.00 | INR 0.00 | USD 0.00 |
| *Estimate* | 1% Gemini fallback | 1,000 | 1.0% | 10 | 3,500 | 200 | USD 0.001550 | INR 0.1442 | USD 0.00 |
| *Estimate* | 5% Gemini fallback | 1,000 | 5.0% | 50 | 17,500 | 1,000 | USD 0.007750 | INR 0.7211 | USD 0.00 |
| *Estimate* | 10% Gemini fallback | 1,000 | 10.0% | 100 | 35,000 | 2,000 | USD 0.015500 | INR 1.4422 | USD 0.00 |
| *Estimate* | 100% Gemini fallback | 1,000 | 100.0% | 1,000 | 350,000 | 20,000 | USD 0.155000 | INR 14.4217 | USD 0.00 |

Generated machine-readable files: `data/output/cost_scenarios.csv`, `data/output/cost_report.csv`, and `data/output/cost_analysis.md`.

## 6. INR Conversion

- **Configured Exchange Rate**: `1 USD = 93.0431 INR`
- **Source**: Reserve Bank of India (RBI) reference rate (effective `2026-12-04`)
- **Runtime Override**: Set `USD_TO_INR_RATE` in `.env` or the shell environment to recalculate INR totals without editing source code.

## 7. Limitations

1. **No Live Token Telemetry**: Because 0 live Gemini API calls executed during the 200-message run, actual per-request prompt and thinking/output token counts could differ slightly on unseen traffic.
2. **FX Rate Drift**: Static reference rates in `src/config/gemini_pricing.json` reflect `2026-12-04` and should be updated via `USD_TO_INR_RATE` for future billing periods.
3. **API-Only Scope**: Cost reports reflect Gemini token billing only and exclude hosting, developer time, or infrastructure overhead.
