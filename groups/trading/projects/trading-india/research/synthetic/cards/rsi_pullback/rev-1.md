# RSI pullback in an uptrend — revision 1

- **Strategy:** `rsi_pullback` · family `mean_reversion` · rebalance `D`
- **Hypothesis:** Oversold names above their 200-session average recover within days.
- **Mechanism:** Short-term overreaction inside a longer trend; the trend filter avoids falling knives.
- **Reference:** Connors & Alvarez (2008), Short Term Trading Strategies That Work (practitioner).
- **Card:** none (desk-originated)
- **Defaults (V1):** `{"entry_rsi": 30, "exit_rsi": 55, "max_positions": 10}`
- **Sweep (V2), fixed before any run:** `{"entry_rsi": [25, 30, 35], "exit_rsi": [50, 55, 60]}`
- **Features:** `rsi_14`, `ma_200_gap`

## Pre-registered criteria

Written before any stage ran. SHA-256 `aa938ef50c450be346a92843c901ff034f65ee579719e240f1ffe1f6ccbafc8c` is in the ledger; a changed criterion is a new revision, never an edit.

```json
{
  "criteria": {
    "holdout_fraction": 0.2,
    "min_trades": 12,
    "optimization": {
      "min_improvement": 0.1,
      "min_neighbourhood_stability": 0.5
    },
    "pass_bar": {
      "max_annual_turnover": 30.0,
      "max_drawdown": 0.35,
      "min_sharpe": 0.4
    },
    "rf_annual": 0.065,
    "robustness": {
      "blocks": 4,
      "cost_multiplier": 2.0,
      "min_block_consistency": 0.5,
      "min_bootstrap_p05_sharpe": -0.5,
      "min_stressed_sharpe": 0.1
    },
    "selection_bias": {
      "max_pbo": 0.5,
      "min_deflated_sharpe": 0.5,
      "pbo_blocks": 10,
      "warn_deflated_sharpe": 0.9
    },
    "walk_forward": {
      "warn_below_efficiency": 0.3
    }
  },
  "development": [
    "2016-01-01",
    "2024-10-14"
  ],
  "holdout": [
    "2024-10-15",
    "2026-12-24"
  ],
  "revision": 1,
  "spec_hash": "98a9bb4bdce635f6",
  "strategy_id": "rsi_pullback"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=518 | — |
| V1 | fail | sharpe=-1.27, max_drawdown=-0.173, calmar=-0.0618, trades=518 | Sharpe -1.27 < 0.4 |

**Outcome: retired.**
