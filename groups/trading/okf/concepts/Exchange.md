---
type: Concept
title: Exchange
description: A regulated venue that lists instruments and publishes the official session prices.
okf_x_tier: group
okf_x_parent: Organization
okf_x_abstract: false
okf_x_identity: exchange_code
---

# Properties

| Property | Datatype | Role |
|---|---|---|
| `country_code` | string | [geo_country](/roles/geo_country.md) |
| `exchange_code` | string | [natural_key](/roles/natural_key.md) |
| `mic` | string | [status_enum](/roles/status_enum.md) |
| `timezone` | string | [status_enum](/roles/status_enum.md) |

# Relations

* [instrument_listed_on_exchange](/relations/instrument_listed_on_exchange.md) — Instrument is listed on Exchange
* [price_bar_on_exchange](/relations/price_bar_on_exchange.md) — PriceBar is quoted on Exchange

# Lineage

Exchange → Organization → Party
