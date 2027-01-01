---
type: Relation
title: position_in_broker_account
description: Every position snapshot belongs to one account.
okf_x_tier: group
okf_x_domain: Position
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is open in
okf_x_inverse: has open
---

[Position](/concepts/Position.md) **is open in** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *has open* · MANY_TO_ONE
