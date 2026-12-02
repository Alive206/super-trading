-- +goose Up
ALTER TABLE trade_market_kline_bar DROP CONSTRAINT trade_market_kline_bar_source_check;
ALTER TABLE trade_market_kline_bar ADD CONSTRAINT trade_market_kline_bar_source_check
  CHECK (source IN ('tushare', 'akshare', 'tencent'));

CREATE TABLE trade_market_bar_cache (
    symbol VARCHAR(16) NOT NULL REFERENCES trade_market_stock_basic(symbol),
    period VARCHAR(8) NOT NULL CHECK (period IN ('day', 'week', 'month')),
    range_start DATE NOT NULL,
    range_end DATE NOT NULL,
    history_start DATE NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, period, range_start, range_end),
    CHECK (range_start <= range_end)
);

-- +goose Down
DROP TABLE trade_market_bar_cache;
-- Keep the expanded provenance constraint: cached Tencent rows must remain valid.
