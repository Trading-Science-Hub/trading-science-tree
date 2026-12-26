---
type: Relation
title: index_level_of_market_index
description: Every index level belongs to exactly one index.
okf_x_tier: group
okf_x_domain: IndexLevel
okf_x_range: MarketIndex
okf_x_cardinality: MANY_TO_ONE
okf_x_label: levels
okf_x_inverse: is levelled by
---

[IndexLevel](/concepts/IndexLevel.md) **levels** [MarketIndex](/concepts/MarketIndex.md) · inverse: *is levelled by* · MANY_TO_ONE
