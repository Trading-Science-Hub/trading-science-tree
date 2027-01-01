---
type: Relation
title: trade_fills_broker_order
description: A fill belongs to one order; an order can have several fills.
okf_x_tier: group
okf_x_domain: Trade
okf_x_range: BrokerOrder
okf_x_cardinality: MANY_TO_ONE
okf_x_label: fills
okf_x_inverse: is filled by
---

[Trade](/concepts/Trade.md) **fills** [BrokerOrder](/concepts/BrokerOrder.md) · inverse: *is filled by* · MANY_TO_ONE
