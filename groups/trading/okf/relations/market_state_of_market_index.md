---
type: Relation
title: market_state_of_market_index
description: The state is read from the benchmark index only.
okf_x_tier: group
okf_x_domain: MarketState
okf_x_range: MarketIndex
okf_x_cardinality: MANY_TO_ONE
okf_x_label: reads
okf_x_inverse: is read by
---

[MarketState](/concepts/MarketState.md) **reads** [MarketIndex](/concepts/MarketIndex.md) · inverse: *is read by* · MANY_TO_ONE
