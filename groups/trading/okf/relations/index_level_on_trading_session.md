---
type: Relation
title: index_level_on_trading_session
description: A session exists because the benchmark printed a level that day.
okf_x_tier: group
okf_x_domain: IndexLevel
okf_x_range: TradingSession
okf_x_cardinality: MANY_TO_ONE
okf_x_label: is printed in
okf_x_inverse: prints
---

[IndexLevel](/concepts/IndexLevel.md) **is printed in** [TradingSession](/concepts/TradingSession.md) · inverse: *prints* · MANY_TO_ONE
