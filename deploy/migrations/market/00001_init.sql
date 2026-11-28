-- +goose Up
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE trade_market_stock_basic (
    symbol      VARCHAR(16) PRIMARY KEY,
    name        VARCHAR(64) NOT NULL,
    exchange    VARCHAR(4)  NOT NULL CHECK (exchange IN ('SH', 'SZ', 'BJ')),
    list_status VARCHAR(2)  NOT NULL CHECK (list_status IN ('L', 'D', 'P', 'G')),
    list_date   DATE,
    delist_date DATE,
    pinyin_abbr VARCHAR(32) NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX trade_market_stock_basic_name_trgm ON trade_market_stock_basic USING gin (name gin_trgm_ops);
CREATE INDEX trade_market_stock_basic_symbol_trgm ON trade_market_stock_basic USING gin (symbol gin_trgm_ops);
CREATE INDEX trade_market_stock_basic_pinyin_trgm ON trade_market_stock_basic USING gin (pinyin_abbr gin_trgm_ops);

CREATE TABLE trade_market_trade_cal (
    cal_date DATE    PRIMARY KEY,
    is_open  BOOLEAN NOT NULL
);

CREATE TABLE trade_market_kline_bar (
    symbol     VARCHAR(16)   NOT NULL REFERENCES trade_market_stock_basic (symbol),
    period     VARCHAR(8)    NOT NULL CHECK (period IN ('day', 'week', 'month')),
    trade_date DATE          NOT NULL,
    open       NUMERIC(12,4) NOT NULL,
    high       NUMERIC(12,4) NOT NULL,
    low        NUMERIC(12,4) NOT NULL,
    close      NUMERIC(12,4) NOT NULL,
    volume     BIGINT        NOT NULL CHECK (volume >= 0),
    amount     NUMERIC(20,2) NOT NULL CHECK (amount >= 0),
    source     VARCHAR(16)   NOT NULL CHECK (source IN ('tushare', 'akshare')),
    updated_at TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, period, trade_date),
    CHECK (low > 0 AND high >= low AND low <= LEAST(open, close) AND high >= GREATEST(open, close))
);

CREATE TABLE trade_market_adj_factor (
    symbol     VARCHAR(16)   NOT NULL REFERENCES trade_market_stock_basic (symbol),
    trade_date DATE          NOT NULL,
    factor     NUMERIC(20,8) NOT NULL CHECK (factor > 0),
    PRIMARY KEY (symbol, trade_date)
);

CREATE TABLE trade_market_sync_log (
    id           BIGSERIAL   PRIMARY KEY,
    job_type     VARCHAR(16) NOT NULL CHECK (job_type IN ('stock_list', 'daily_incr', 'backfill', 'single_sync')),
    symbol       VARCHAR(16),
    period       VARCHAR(8)  CHECK (period IN ('day', 'week', 'month')),
    source       VARCHAR(16) CHECK (source IN ('tushare', 'akshare')),
    range_start  DATE,
    range_end    DATE,
    fetched_rows INT         NOT NULL DEFAULT 0,
    written_rows INT         NOT NULL DEFAULT 0,
    dropped_rows INT         NOT NULL DEFAULT 0,
    status       VARCHAR(16) NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    error        TEXT,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at  TIMESTAMPTZ
);
CREATE INDEX trade_market_sync_log_symbol_started_idx ON trade_market_sync_log (symbol, started_at DESC);
CREATE INDEX trade_market_sync_log_backfill_progress_idx ON trade_market_sync_log (job_type, period, range_end) WHERE status = 'success';

-- +goose Down
DROP TABLE IF EXISTS trade_market_sync_log;
DROP TABLE IF EXISTS trade_market_adj_factor;
DROP TABLE IF EXISTS trade_market_kline_bar;
DROP TABLE IF EXISTS trade_market_trade_cal;
DROP TABLE IF EXISTS trade_market_stock_basic;
DROP EXTENSION IF EXISTS pg_trgm;
