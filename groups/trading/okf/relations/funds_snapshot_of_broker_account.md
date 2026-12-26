---
type: Relation
title: funds_snapshot_of_broker_account
description: One row per account segment per snapshot date.
okf_x_tier: group
okf_x_domain: FundsSnapshot
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: funds
okf_x_inverse: is funded by
---

[FundsSnapshot](/concepts/FundsSnapshot.md) **funds** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *is funded by* · MANY_TO_ONE
