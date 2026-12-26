---
type: Relation
title: backtest_trial_of_strategy_revision
description: Every ledger trial belongs to one revision; the revision's outcome is read from
  its trials.
okf_x_tier: group
okf_x_domain: BacktestTrial
okf_x_range: StrategyRevision
okf_x_cardinality: MANY_TO_ONE
okf_x_label: tests
okf_x_inverse: is tested by
---

[BacktestTrial](/concepts/BacktestTrial.md) **tests** [StrategyRevision](/concepts/StrategyRevision.md) · inverse: *is tested by* · MANY_TO_ONE
