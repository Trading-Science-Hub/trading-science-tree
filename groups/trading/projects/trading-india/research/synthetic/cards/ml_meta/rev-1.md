# Meta-labelled trend with a model ensemble — revision 1

- **Strategy:** `ml_meta` · family `machine_learning` · rebalance `W`
- **Hypothesis:** A classifier can tell which trend signals will hit their profit-take first.
- **Mechanism:** Primary signal from a documented anomaly; the model only sizes it (no feature mining).
- **Reference:** López de Prado (2018), Advances in Financial Machine Learning, ch. 3 and 7.
- **Card:** none (desk-originated)
- **Defaults (V1):** `{"threshold": 0.55, "top_frac": 0.5}`
- **Sweep (V2), fixed before any run:** `{"threshold": [0.5, 0.55, 0.6], "top_frac": [0.5]}`
- **Features:** `ret_5d`, `ret_21d`, `ret_63d`, `mom_12_1`, `vol_21`, `vol_63`, `parkinson_vol_21`, `rsi_14`, `bb_z_20`, `ppo_12_26`, `dist_52w_high`, `volume_z_21`, `beta_60`, `rel_strength_63`, `ma_50_gap`, `ma_200_gap`

## Pre-registered criteria

Written before any stage ran. SHA-256 `05c31408c93ffdde74906ec83f1dad1e9a56db9950415bcdcba360f23278afd2` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "05609c86cbccbda5",
  "strategy_id": "ml_meta"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=290 | — |
| V1 | fail | sharpe=0.204, max_drawdown=-0.339, calmar=0.264, trades=290 | Sharpe 0.20 < 0.4; turnover 36.9x/yr > 30.0 |

**Outcome: retired.**
