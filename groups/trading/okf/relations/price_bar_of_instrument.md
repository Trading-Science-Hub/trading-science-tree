---
type: Relation
title: price_bar_of_instrument
description: Every session bar belongs to exactly one instrument.
okf_x_tier: group
okf_x_domain: PriceBar
okf_x_range: Instrument
okf_x_cardinality: MANY_TO_ONE
okf_x_label: prices
okf_x_inverse: is priced by
---

[PriceBar](/concepts/PriceBar.md) **prices** [Instrument](/concepts/Instrument.md) · inverse: *is priced by* · MANY_TO_ONE
