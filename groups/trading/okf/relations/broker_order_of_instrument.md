---
type: Relation
title: broker_order_of_instrument
description: Optional, as for Holding - only orders inside the desk's universe resolve to
  an Instrument.
okf_x_tier: group
okf_x_domain: BrokerOrder
okf_x_range: Instrument
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is an order for
okf_x_inverse: is ordered as
---

[BrokerOrder](/concepts/BrokerOrder.md) **is an order for** [Instrument](/concepts/Instrument.md) · inverse: *is ordered as* · MANY_TO_ONE
