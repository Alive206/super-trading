-- +goose Up
CREATE TABLE account_user (
    id            BIGSERIAL    PRIMARY KEY,
    username      VARCHAR(32)  NOT NULL UNIQUE,
    password_hash VARCHAR(100) NOT NULL,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE account_watchlist (
    user_id    BIGINT      NOT NULL REFERENCES account_user (id) ON DELETE CASCADE,
    symbol     VARCHAR(16) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, symbol)
);

-- +goose Down
DROP TABLE IF EXISTS account_watchlist;
DROP TABLE IF EXISTS account_user;
