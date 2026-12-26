---
type: Relation
title: market_mover_of_instrument
description: Optional — list rows resolve by ticker; rows without a recognisable ticker keep
  the company name only.
okf_x_tier: group
okf_x_domain: MarketMover
okf_x_range: Instrument
okf_x_cardinality: MANY_TO_ONE
okf_x_label: ranks
okf_x_inverse: is ranked by
---

[MarketMover](/concepts/MarketMover.md) **ranks** [Instrument](/concepts/Instrument.md) · inverse: *is ranked by* · MANY_TO_ONE
