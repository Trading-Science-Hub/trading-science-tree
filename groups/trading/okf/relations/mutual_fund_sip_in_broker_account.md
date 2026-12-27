---
type: Relation
title: mutual_fund_sip_in_broker_account
description: Every SIP belongs to one account.
okf_x_tier: group
okf_x_domain: MutualFundSip
okf_x_range: BrokerAccount
okf_x_cardinality: MANY_TO_ONE
okf_x_label: runs in
okf_x_inverse: has SIP
---

[MutualFundSip](/concepts/MutualFundSip.md) **runs in** [BrokerAccount](/concepts/BrokerAccount.md) · inverse: *has SIP* · MANY_TO_ONE
