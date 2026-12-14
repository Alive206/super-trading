-- +goose Up
ALTER TABLE account_llm_config_user
    ADD COLUMN IF NOT EXISTS api_protocol VARCHAR(32) NOT NULL DEFAULT 'openai-responses';

-- +goose Down
ALTER TABLE account_llm_config_user DROP COLUMN IF EXISTS api_protocol;
