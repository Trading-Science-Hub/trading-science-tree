-- One row per instrument per session: adjusted prices and returns, with sector.
-- Stored in key order, so two builds of the same rows lay them out alike and a float
-- aggregate over them (Recce's profile_diff, ADR-0016) agrees to the last digit.
select
    a.bar_id, a.instrument_id, a.trade_date, i.sector, a.data_mode, a.currency_code,
    a.open_price, a.high_price, a.low_price, a.close_price, a.adj_close_price,
    a.adj_open_price, a.adj_high_price, a.adj_low_price, a.volume,
    a.ret_1d, a.log_ret_1d, a.overnight_ret, a.intraday_ret
from {{ ref('int_bars__adjusted_returns') }} a
left join {{ ref('instruments') }} i using (instrument_id)
order by a.instrument_id, a.trade_date
