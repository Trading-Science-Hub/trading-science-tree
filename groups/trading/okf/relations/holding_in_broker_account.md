---
type: Relation
title: holding_in_broker_account
description: Every holding snapshot belongs to one account.
okf_x_tier: group
okf_x_domain: Holding
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is held in
okf_x_inverse: holds
---

[Holding](/concepts/Holding.md) **is held in** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *holds* · MANY_TO_ONE
