---
type: Concept
title: MutualFundSip
description: One systematic investment plan on one snapshot date - fund, status, frequency,
  instalment amount and progress.
okf_x_tier: group
okf_x_parent: Subscription
okf_x_abstract: false
okf_x_identity: sip_key
---

# Properties

| Property | Datatype | Role |
|---|---|---|
| `account_ref` | string | [foreign_key](/roles/foreign_key.md) |
| `frequency` | string | [status_enum](/roles/status_enum.md) |
| `fund` | string | [free_text](/roles/free_text.md) |
| `instalment_amount` | decimal | [money_amount](/roles/money_amount.md) |
| `sip_id` | string | [natural_key](/roles/natural_key.md) |
| `sip_key` | string | [surrogate_key](/roles/surrogate_key.md) |
| `snapshot_date` | date | [event_time](/roles/event_time.md) |
| `status` | string | [status_enum](/roles/status_enum.md) |

# Relations

* [mutual_fund_sip_in_broker_account](/relations/mutual_fund_sip_in_broker_account.md) — MutualFundSip runs in BrokerAccount

# Lineage

MutualFundSip → Subscription → Agreement
