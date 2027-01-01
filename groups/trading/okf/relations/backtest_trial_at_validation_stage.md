---
type: Relation
title: backtest_trial_at_validation_stage
description: Every trial runs one stage of the pipeline.
okf_x_tier: group
okf_x_domain: BacktestTrial
okf_x_range: ValidationStage
okf_x_cardinality: MANY_TO_ONE
okf_x_label: runs at
okf_x_inverse: runs
---

[BacktestTrial](/concepts/BacktestTrial.md) **runs at** [ValidationStage](/concepts/ValidationStage.md) · inverse: *runs* · MANY_TO_ONE
