-- +goose Up
-- 智能体会话与运行记录。表前缀 trade_agent_，库 super_trading。
-- LangGraph 的 checkpoint 表（checkpoints、checkpoint_blobs、checkpoint_writes、
-- checkpoint_migrations）由 langgraph-checkpoint-postgres 自行创建，不在本迁移中。

CREATE TABLE trade_agent_conversation (
    id          BIGSERIAL    PRIMARY KEY,
    user_id     BIGINT       NOT NULL,
    title       VARCHAR(100) NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX trade_agent_conversation_user_idx ON trade_agent_conversation (user_id, updated_at DESC);

CREATE TABLE trade_agent_message (
    id          BIGSERIAL    PRIMARY KEY,
    conversation_id BIGINT   NOT NULL REFERENCES trade_agent_conversation (id) ON DELETE CASCADE,
    role        VARCHAR(16)  NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT         NOT NULL,
    run_id      BIGINT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX trade_agent_message_conversation_idx ON trade_agent_message (conversation_id, id);

-- 一次运行（一次提问）。(user_id, client_request_id) 唯一，保证幂等。
-- 同一会话同时只允许一个 running，由部分唯一索引保证（超出则返回 409）。
CREATE TABLE trade_agent_run (
    id                BIGSERIAL    PRIMARY KEY,
    user_id           BIGINT       NOT NULL,
    conversation_id   BIGINT       NOT NULL REFERENCES trade_agent_conversation (id) ON DELETE CASCADE,
    client_request_id VARCHAR(64)  NOT NULL,
    question          TEXT         NOT NULL,
    symbols           VARCHAR(16)[] NOT NULL DEFAULT '{}',
    status            VARCHAR(16)  NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'interrupted')),
    model             VARCHAR(100),
    direction         VARCHAR(8)   CHECK (direction IN ('up', 'down', 'neutral')),
    confidence        VARCHAR(8)   CHECK (confidence IN ('high', 'medium', 'low')),
    result            JSONB,
    error             TEXT,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at       TIMESTAMPTZ,
    UNIQUE (user_id, client_request_id)
);
CREATE UNIQUE INDEX trade_agent_run_one_active_per_conversation
    ON trade_agent_run (conversation_id) WHERE status IN ('queued', 'running');
CREATE INDEX trade_agent_run_user_idx ON trade_agent_run (user_id, created_at DESC);

ALTER TABLE trade_agent_message
    ADD CONSTRAINT trade_agent_message_run_fk FOREIGN KEY (run_id) REFERENCES trade_agent_run (id) ON DELETE SET NULL;

-- 事件流。seq 按 run 递增，是 SSE 的 id，Last-Event-ID 据此续传。
CREATE TABLE trade_agent_run_event (
    run_id      BIGINT       NOT NULL REFERENCES trade_agent_run (id) ON DELETE CASCADE,
    seq         INT          NOT NULL,
    event_type  VARCHAR(32)  NOT NULL,
    payload     JSONB        NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, seq)
);

-- +goose Down
DROP TABLE IF EXISTS trade_agent_run_event;
ALTER TABLE IF EXISTS trade_agent_message DROP CONSTRAINT IF EXISTS trade_agent_message_run_fk;
DROP TABLE IF EXISTS trade_agent_run;
DROP TABLE IF EXISTS trade_agent_message;
DROP TABLE IF EXISTS trade_agent_conversation;
