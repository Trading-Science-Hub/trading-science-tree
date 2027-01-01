# Regime-filtered trend — revision 1

- **Strategy:** `regime_trend` · family `regime` · rebalance `W`
- **Hypothesis:** Trend-following pays in calm regimes and loses in stressed ones; skip the stressed.
- **Mechanism:** Trend signals are noise when volatility spikes; a causal regime model can tell which.
- **Reference:** Faber (2007), A Quantitative Approach to Tactical Asset Allocation, J. Wealth Mgmt; Hamilton (1989), Econometrica 57(2), for regime switching.
- **Card:** `vendor/awesome-claude-trading/strategies/multi-asset/trend-filter-asset-allocation.md`
- **Defaults (V1):** `{"stress_threshold": 0.5, "trend_feature": "ma_200_gap"}`
- **Sweep (V2), fixed before any run:** `{"stress_threshold": [0.5, 0.7], "trend_feature": ["ma_50_gap", "ma_200_gap"]}`
- **Features:** `ma_50_gap`, `ma_200_gap`

## Pre-registered criteria

Written before any stage ran. SHA-256 `1bc7b21b820ac9d9480e16903eaea75bdcb1c4674fe5811c5158c5867377bb51` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "d5303aee565790cf",
  "strategy_id": "regime_trend"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=272 | — |
| V1 | pass | sharpe=0.623, max_drawdown=-0.209, calmar=0.728, trades=272 | — |
| V2 | pass | sharpe=0.737, stability=0.73 | — |
| V3 | pass | sharpe=0.737, bootstrap_p05_sharpe=0.628 | — |
| V4 | pass | oos_sharpe=1.49 | — |
| V5 | pass | sharpe=0.737, deflated_sharpe=0.99, pbo=0.0317 | — |
| V6 | pass | sharpe=0.737, max_drawdown=-0.132, calmar=1.35, trades=97 | — |

**Outcome: validated.**
