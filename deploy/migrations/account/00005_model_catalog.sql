-- +goose Up
ALTER TABLE account_llm_config_user
    ADD COLUMN display_name VARCHAR(100) NOT NULL DEFAULT '自定义',
    ADD COLUMN model_catalog JSONB NOT NULL DEFAULT '[]'::jsonb;

-- +goose Down
ALTER TABLE account_llm_config_user
    DROP COLUMN IF EXISTS model_catalog,
    DROP COLUMN IF EXISTS display_name;
