# Short-term reversal — revision 1

- **Strategy:** `st_reversal` · family `mean_reversion` · rebalance `W`
- **Hypothesis:** Last week's biggest losers outperform next week.
- **Mechanism:** Liquidity provision: losers are sold by demanders of immediacy and bounce back.
- **Reference:** Jegadeesh (1990), Evidence of Predictable Behavior of Security Returns, JF 45(3); Lehmann (1990), Fads, Martingales, and Market Efficiency, QJE 105(1).
- **Card:** `vendor/awesome-claude-trading/strategies/equities/short-term-reversal.md`
- **Defaults (V1):** `{"bottom_frac": 0.2, "lookback": "ret_5d"}`
- **Sweep (V2), fixed before any run:** `{"bottom_frac": [0.1, 0.2, 0.3], "lookback": ["ret_5d", "ret_21d"]}`
- **Features:** `ret_5d`, `ret_21d`

## Pre-registered criteria

Written before any stage ran. SHA-256 `88a61ceeb1d1a9fba01b78cdc9ff4d802bdecad757e8df9cc9bd8d7f6a692761` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "9a930cb5bf1d61d9",
  "strategy_id": "st_reversal"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=458 | — |
| V1 | fail | sharpe=-0.928, max_drawdown=-0.805, calmar=-0.16, trades=458 | Sharpe -0.93 < 0.4; max drawdown -80.5% worse than -35%; turnover 78.5x/yr > 30.0 |

**Outcome: retired.**
