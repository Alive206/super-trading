-- +goose Up
ALTER TABLE account_user ADD COLUMN email VARCHAR(254);
ALTER TABLE account_user ADD COLUMN email_version BIGINT NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX account_user_email_unique ON account_user (lower(email)) WHERE email IS NOT NULL;
CREATE TABLE account_email_verification (
    user_id BIGINT PRIMARY KEY REFERENCES account_user(id) ON DELETE CASCADE,
    email VARCHAR(254) NOT NULL,
    token_hash BYTEA NOT NULL UNIQUE,
    token_cipher BYTEA NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ,
    attempts INT NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- +goose Down
DROP TABLE account_email_verification;
DROP INDEX account_user_email_unique;
ALTER TABLE account_user DROP COLUMN email, DROP COLUMN email_version;
