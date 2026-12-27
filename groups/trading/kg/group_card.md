## trading — group index

**Projects (1):** `trading-india`
**Ontology classes in scope:** Organization, Product, Event, Currency, Location, Agreement, Order, Subscription
**Group classes (30):** BacktestTrial, BrokerAccount, BrokerOrder, CompanyFundamentals, Exchange, FundamentalMetric, FundsSnapshot, GttTrigger, Holding, IndexLevel, Instrument, MarketDataDocument, MarketFeature, MarketIndex, MarketMover, MarketRegime, MarketState, ModelForecast, MutualFundOrder, MutualFundSip, NewsItem, Position, PriceBar, Signal, Strategy, StrategyCard, StrategyRevision, Trade, TradingSession, ValidationStage

Each project is one market with its own warehouse, calendar and cost schedule; they share this ontology and the group rules. **Do not read a sister project's files from another project.** Cross-market questions belong to a `<group>-rollup` project that attaches sister warehouses READ_ONLY.
