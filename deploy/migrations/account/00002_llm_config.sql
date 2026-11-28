-- +goose Up
-- 模型配置：系统默认（单行，id 固定为 1）与用户自定义（每用户一行）。
-- api_key_cipher 保存 AES-256-GCM 密文，密钥由环境变量 ST_CONFIG_SECRET 提供，不入库。
-- 所有字段可为空：用户配置留空时回退到系统默认。
CREATE TABLE account_llm_config_system (
    id                 SMALLINT    PRIMARY KEY CHECK (id = 1),
    base_url           VARCHAR(255),
    api_key_cipher     BYTEA,
    api_key_last4      VARCHAR(4),
    model_main        VARCHAR(100),
    model_fast        VARCHAR(100),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE account_llm_config_user (
    user_id            BIGINT      PRIMARY KEY REFERENCES account_user (id) ON DELETE CASCADE,
    base_url           VARCHAR(255),
    api_key_cipher     BYTEA,
    api_key_last4      VARCHAR(4),
    model_main        VARCHAR(100),
    model_fast        VARCHAR(100),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 只有管理员可写系统默认。role 列在 account_user 上新增。
ALTER TABLE account_user ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'user'
    CHECK (role IN ('user', 'admin'));

-- +goose Down
ALTER TABLE account_user DROP COLUMN IF EXISTS role;
DROP TABLE IF EXISTS account_llm_config_user;
DROP TABLE IF EXISTS account_llm_config_system;
