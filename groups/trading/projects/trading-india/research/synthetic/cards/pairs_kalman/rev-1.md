# Pairs trading with a Kalman hedge — revision 1

- **Strategy:** `pairs_kalman` · family `relative_value` · rebalance `D` · **requires F&O (research only)**
- **Hypothesis:** Prices of close substitutes in one sector mean-revert relative to each other.
- **Mechanism:** Common fundamentals tie the pair; temporary divergence is liquidity, not news.
- **Reference:** Gatev, Goetzmann & Rouwenhorst (2006), Pairs Trading, RFS 19(3).
- **Card:** `vendor/awesome-claude-trading/strategies/equities/pairs-trading.md`
- **Defaults (V1):** `{"entry_z": 2.0, "exit_z": 0.5, "max_pairs": 5}`
- **Sweep (V2), fixed before any run:** `{"entry_z": [1.5, 2.0, 2.5], "exit_z": [0.0, 0.5]}`
- **Features:** `ret_1d`

## Pre-registered criteria

Written before any stage ran. SHA-256 `d025f8555cf42a2293a75a205ff72aa4de7ed3933c0aeb1244b661322c6a5803` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "f8cb83ee74226bba",
  "strategy_id": "pairs_kalman"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=946 | — |
| V1 | fail | sharpe=-2.77, max_drawdown=-0.23, calmar=-0.0888, trades=946 | Sharpe -2.77 < 0.4 |

**Outcome: retired.**
