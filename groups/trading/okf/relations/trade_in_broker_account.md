---
type: Relation
title: trade_in_broker_account
description: Every fill belongs to one account.
okf_x_tier: group
okf_x_domain: Trade
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is filled in
okf_x_inverse: has fill
---

[Trade](/concepts/Trade.md) **is filled in** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *has fill* · MANY_TO_ONE
