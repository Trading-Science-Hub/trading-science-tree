# Time-series momentum — revision 1

- **Strategy:** `tsmom` · family `momentum` · rebalance `M`
- **Hypothesis:** An instrument whose own past-year return is positive keeps rising over the next month.
- **Mechanism:** Slow diffusion of information and herding make returns autocorrelate at 1-12 months.
- **Reference:** Moskowitz, Ooi & Pedersen (2012), Time Series Momentum, JFE 104(2).
- **Card:** `vendor/awesome-claude-trading/strategies/multi-asset/time-series-momentum.md`
- **Defaults (V1):** `{"lookback": "ret_252d"}`
- **Sweep (V2), fixed before any run:** `{"lookback": ["ret_63d", "ret_126d", "ret_252d"]}`
- **Features:** `ret_63d`, `ret_126d`, `ret_252d`, `vol_63`

## Pre-registered criteria

Written before any stage ran. SHA-256 `bc3ffb39a5be1b3f98600a4b9027c1d2a9f688d951fc86a7bc3b8d55a81348e6` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "1e5c32c89fffd7c2",
  "strategy_id": "tsmom"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=94 | — |
| V1 | fail | sharpe=0.127, max_drawdown=-0.168, calmar=0.448, trades=94 | Sharpe 0.13 < 0.4 |

**Outcome: retired.**
