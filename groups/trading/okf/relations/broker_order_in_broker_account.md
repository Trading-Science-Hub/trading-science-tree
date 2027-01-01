---
type: Relation
title: broker_order_in_broker_account
description: Every order belongs to one account.
okf_x_tier: group
okf_x_domain: BrokerOrder
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is placed in
okf_x_inverse: has order
---

[BrokerOrder](/concepts/BrokerOrder.md) **is placed in** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *has order* · MANY_TO_ONE
