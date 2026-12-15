-- +goose Up
-- Existing accounts retain access; all newly registered accounts await verification.
ALTER TABLE account_user ADD COLUMN registration_pending BOOLEAN NOT NULL DEFAULT false;

-- +goose Down
ALTER TABLE account_user DROP COLUMN registration_pending;
