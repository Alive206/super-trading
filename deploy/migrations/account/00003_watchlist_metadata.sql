-- +goose Up
ALTER TABLE account_watchlist ADD COLUMN reason VARCHAR(128) NOT NULL DEFAULT '';
ALTER TABLE account_watchlist ADD COLUMN position BIGINT NOT NULL DEFAULT 0;
WITH ranked AS (
    SELECT user_id, symbol, row_number() OVER (PARTITION BY user_id ORDER BY created_at, symbol) AS pos
    FROM account_watchlist
)
UPDATE account_watchlist AS w SET position = ranked.pos
FROM ranked WHERE w.user_id = ranked.user_id AND w.symbol = ranked.symbol;

-- +goose Down
ALTER TABLE account_watchlist DROP COLUMN position;
ALTER TABLE account_watchlist DROP COLUMN reason;
