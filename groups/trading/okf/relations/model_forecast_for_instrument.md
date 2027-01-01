---
type: Relation
title: model_forecast_for_instrument
description: A forecast is one model's probability for one instrument and session.
okf_x_tier: group
okf_x_domain: ModelForecast
okf_x_range: Instrument
okf_x_cardinality: MANY_TO_ONE
okf_x_label: forecasts
okf_x_inverse: is forecast by
---

[ModelForecast](/concepts/ModelForecast.md) **forecasts** [Instrument](/concepts/Instrument.md) · inverse: *is forecast by* · MANY_TO_ONE
