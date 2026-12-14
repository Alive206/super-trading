-- +goose Up
ALTER TABLE trade_agent_run
    ADD COLUMN requested_model VARCHAR(100);

-- +goose Down
ALTER TABLE trade_agent_run
    DROP COLUMN IF EXISTS requested_model;
