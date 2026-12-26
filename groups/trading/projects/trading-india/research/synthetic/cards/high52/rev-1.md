# 52-week-high momentum — revision 1

- **Strategy:** `high52` · family `momentum` · rebalance `M`
- **Hypothesis:** Stocks closest to their 52-week high keep drifting up.
- **Mechanism:** Anchoring: traders treat the 52-week high as a ceiling and under-react to good news.
- **Reference:** George & Hwang (2004), The 52-Week High and Momentum Investing, JF 59(5).
- **Card:** `vendor/awesome-claude-trading/strategies/equities/52-week-high.md`
- **Defaults (V1):** `{"top_frac": 0.3}`
- **Sweep (V2), fixed before any run:** `{"top_frac": [0.2, 0.3, 0.4]}`
- **Features:** `dist_52w_high`

## Pre-registered criteria

Written before any stage ran. SHA-256 `43ef695bb067f744251312aff5d089bc7f8cb364055d76d015cef01e7f823dc4` is in the ledger; a changed criterion is a new revision, never an edit.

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
  "spec_hash": "9acd8eb3ea704604",
  "strategy_id": "high52"
}
```

## Results

_Appended by the loop, stage by stage._
| stage | verdict | key numbers | reasons |
|---|---|---|---|
| R | pass |  | — |
| B | pass | trades=90 | — |
| V1 | pass | sharpe=0.805, max_drawdown=-0.278, calmar=0.754, trades=90 | — |
| V2 | pass | sharpe=1.04, stability=0.772 | — |
| V3 | pass | sharpe=1.04, bootstrap_p05_sharpe=0.793 | — |
| V4 | pass | oos_sharpe=1.46 | — |
| V5 | fail | sharpe=1.04, deflated_sharpe=0.109, pbo=0.238 | deflated Sharpe 0.11 < 0.5 over 13 trials (luck line) |

**Outcome: retired.**
