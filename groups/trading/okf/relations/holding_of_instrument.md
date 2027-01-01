---
type: Relation
title: holding_of_instrument
description: Optional — only holdings inside the desk's universe resolve to an Instrument;
  the rest keep their trading symbol.
okf_x_tier: group
okf_x_domain: Holding
okf_x_range: Instrument
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is a holding of
okf_x_inverse: is held as
---

[Holding](/concepts/Holding.md) **is a holding of** [Instrument](/concepts/Instrument.md) · inverse: *is held as* · MANY_TO_ONE
