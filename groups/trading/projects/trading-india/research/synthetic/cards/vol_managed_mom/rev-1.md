# Volatility-managed momentum — revision 1

- **Strategy:** `vol_managed_mom` · family `momentum` · rebalance `M`
- **Hypothesis:** Scaling momentum down when its own volatility is high removes most momentum crashes.
- **Mechanism:** Momentum's risk is predictable and its crashes cluster in high-volatility states.
- **Reference:** Barroso & Santa-Clara (2015), Momentum Has Its Moments, JFE 116(1).
- **Card:** `vendor/awesome-claude-trading/strategies/multi-asset/volatility-targeting.md`
- **Defaults (V1):** `{"target_vol": 0.15, "top_frac": 0.3}`
- **Sweep (V2), fixed before any run:** `{"target_vol": [0.1, 0.15, 0.2]}`
- **Features:** `mom_12_1`, `ret_1d`

## Pre-registered criteria

Written before any stage ran. SHA-256 `533259a1d4d8fd2b6baae2ec030d1c1c911e6d102cefd3b9a543023618e4b0f6` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "e2261b1b08417bd4",
  "strategy_id": "vol_managed_mom"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=94 | — |
| V1 | pass | sharpe=0.755, max_drawdown=-0.248, calmar=0.725, trades=94 | — |
| V2 | pass | sharpe=0.755, stability=0.86 | — |
| V3 | pass | sharpe=0.755, bootstrap_p05_sharpe=0.616 | — |
| V4 | pass | oos_sharpe=0.879 | — |
| V5 | fail | sharpe=0.755, deflated_sharpe=0.0621, pbo=0.73 | deflated Sharpe 0.06 < 0.5 over 18 trials (luck line); PBO 0.73 > 0.5 |

**Outcome: retired.**
