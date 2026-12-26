# Lead: <title>

- **id:** <yyyy-mm-dd>-<slug>
- **status:** lead            <!-- lead → ready-to-build → ready-to-verify → in-loop | parked | retired -->
- **found by:** scout | designer
- **source:** <card id in awesome-claude-trading, or paper with link>
- **evidence tier:** A | B | C | D   <!-- A: replicated out of sample; B: one careful study; C: practitioner; D: reasoning only -->
- **family:** momentum | mean_reversion | defensive | regime | relative_value | machine_learning | other

## Mechanism
Who is on the other side of the trade, and why they keep paying. One paragraph.

## Why it may survive here
NSE cash equity, long-only, daily bars, ~0.22% delivery round trip (config/costs_nse_equity.yaml).

## Falsification
The result that would retire it (written now, before any run).

## Card  <!-- analyst fills this before anything runs -->
- hypothesis:
- rationale:
- reference:
- rebalance: D | W | M
- params:
- param_grid:      <!-- ≤ 9 points -->
- features:        <!-- columns of fct_feature_store_daily -->
- requires_fno: false

## Log
- <date> <role>: <what happened>
