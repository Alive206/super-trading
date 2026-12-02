-- +goose Up
CREATE TABLE trade_agent_strategy_draft (
    id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL,
    client_request_id VARCHAR(64) NOT NULL, prompt TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'queued', result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(user_id, client_request_id)
);
CREATE TABLE trade_agent_strategy_draft_event (
    draft_id BIGINT NOT NULL REFERENCES trade_agent_strategy_draft(id) ON DELETE CASCADE,
    seq INT NOT NULL, payload JSONB NOT NULL, PRIMARY KEY(draft_id, seq)
);
CREATE TABLE trade_agent_strategy (
    id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL,
    client_request_id VARCHAR(64) NOT NULL,
    name VARCHAR(100) NOT NULL, version INT NOT NULL DEFAULT 1,
    status VARCHAR(16) NOT NULL CHECK(status IN ('draft','enabled','paused','archived')),
    schedule_time VARCHAR(5) NOT NULL DEFAULT '16:00',
    trading_days_only BOOLEAN NOT NULL DEFAULT true,
    email_enabled BOOLEAN NOT NULL DEFAULT false,
    notify_mode VARCHAR(16) NOT NULL DEFAULT 'always' CHECK(notify_mode IN ('always','triggered')),
    next_run_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(user_id, client_request_id)
);
CREATE INDEX trade_agent_strategy_due ON trade_agent_strategy(next_run_at) WHERE status='enabled';
CREATE TABLE trade_agent_strategy_revision (
    strategy_id BIGINT NOT NULL REFERENCES trade_agent_strategy(id), version INT NOT NULL,
    prompt TEXT NOT NULL, definition JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(strategy_id, version)
);
CREATE TABLE trade_agent_strategy_execution (
    id BIGSERIAL PRIMARY KEY, strategy_id BIGINT NOT NULL REFERENCES trade_agent_strategy(id),
    version INT NOT NULL, user_id BIGINT NOT NULL, slot VARCHAR(80) NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL, status VARCHAR(24) NOT NULL DEFAULT 'queued',
    settings JSONB NOT NULL,
    run_id BIGINT REFERENCES trade_agent_run(id) ON DELETE SET NULL,
    result JSONB, error TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), finished_at TIMESTAMPTZ,
    UNIQUE(strategy_id, slot), FOREIGN KEY(strategy_id, version)
        REFERENCES trade_agent_strategy_revision(strategy_id, version)
);
CREATE UNIQUE INDEX trade_agent_strategy_active ON trade_agent_strategy_execution(strategy_id)
    WHERE status IN ('queued','running');
CREATE TABLE trade_agent_notification (
    id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL,
    execution_id BIGINT NOT NULL UNIQUE REFERENCES trade_agent_strategy_execution(id),
    strategy_id BIGINT NOT NULL, title VARCHAR(150) NOT NULL, summary TEXT NOT NULL,
    read_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX trade_agent_notification_user ON trade_agent_notification(user_id,id DESC);
CREATE TABLE trade_agent_delivery (
    id BIGSERIAL PRIMARY KEY, execution_id BIGINT NOT NULL UNIQUE REFERENCES trade_agent_strategy_execution(id),
    user_id BIGINT NOT NULL, contact_version BIGINT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending', attempts INT NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    error TEXT
);
-- +goose Down
DROP TABLE trade_agent_delivery, trade_agent_notification, trade_agent_strategy_execution;
DROP TABLE trade_agent_strategy_revision, trade_agent_strategy;
DROP TABLE trade_agent_strategy_draft_event, trade_agent_strategy_draft;
