---
type: Role
title: unit_price
description: Price or level of one unit. Non-additive — never summed across rows. Qualified
  by a sibling currency_code. Passes staging unrounded.
okf_x_tier: group
okf_x_datatype: decimal
okf_x_review: distribution
---

# Used by

* `BrokerOrder.average_price`
* `BrokerOrder.price`
* `CompanyFundamentals.eps`
* `GttTrigger.last_price`
* `Holding.average_price`
* `Holding.last_price`
* `IndexLevel.close`
* `MarketMover.last_price`
* `PriceBar.adj_close`
* `PriceBar.close`
* `Trade.average_price`
