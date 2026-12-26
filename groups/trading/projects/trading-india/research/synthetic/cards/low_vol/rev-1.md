# Low-volatility anomaly — revision 1

- **Strategy:** `low_vol` · family `defensive` · rebalance `M`
- **Hypothesis:** The least volatile stocks earn higher risk-adjusted returns than the most volatile.
- **Mechanism:** Leverage-constrained investors overpay for high-beta, lottery-like stocks.
- **Reference:** Ang, Hodrick, Xing & Zhang (2006), JF 61(1); Frazzini & Pedersen (2014), Betting Against Beta, JFE 111(1).
- **Card:** `vendor/awesome-claude-trading/strategies/equities/low-volatility.md`
- **Defaults (V1):** `{"frac": 0.3}`
- **Sweep (V2), fixed before any run:** `{"frac": [0.2, 0.3, 0.4]}`
- **Features:** `vol_63`

## Pre-registered criteria

Written before any stage ran. SHA-256 `eccedd6b982c576d3fdcbb3510d597e65458b21a764deab5eadf26a4e528d42d` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "8b22773761c6c131",
  "strategy_id": "low_vol"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=94 | — |
| V1 | fail | sharpe=-0.14, max_drawdown=-0.277, calmar=0.112, trades=94 | Sharpe -0.14 < 0.4 |

**Outcome: retired.**
