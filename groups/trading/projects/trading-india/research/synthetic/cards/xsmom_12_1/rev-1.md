# Cross-sectional momentum (12-1) — revision 1

- **Strategy:** `xsmom_12_1` · family `momentum` · rebalance `M`
- **Hypothesis:** Past-year winners, skipping the latest month, outperform past-year losers.
- **Mechanism:** Under-reaction to firm news; the skip month avoids the short-term reversal.
- **Reference:** Jegadeesh & Titman (1993), Returns to Buying Winners and Selling Losers, JF 48(1).
- **Card:** `vendor/awesome-claude-trading/strategies/equities/cross-sectional-momentum.md`
- **Defaults (V1):** `{"top_frac": 0.3}`
- **Sweep (V2), fixed before any run:** `{"top_frac": [0.2, 0.3, 0.4]}`
- **Features:** `mom_12_1`

## Pre-registered criteria

Written before any stage ran. SHA-256 `bb5765fe79d9da07d49fe6eae7124b92b33e28f9cfd90819ff7e3ecc84dea2ee` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "1eb151e96d964dcd",
  "strategy_id": "xsmom_12_1"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=82 | — |
| V1 | pass | sharpe=0.818, max_drawdown=-0.294, calmar=0.735, trades=82 | — |
| V2 | pass | sharpe=0.946, stability=0.864 | — |
| V3 | pass | sharpe=0.946, bootstrap_p05_sharpe=0.662 | — |
| V4 | pass | oos_sharpe=1.32 | — |
| V5 | fail | sharpe=0.946, deflated_sharpe=0.128, pbo=0.675 | deflated Sharpe 0.13 < 0.5 over 22 trials (luck line); PBO 0.67 > 0.5 |

**Outcome: retired.**
