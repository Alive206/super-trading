-- +goose Up
-- iam_ 前缀表只由 iam 读写。
-- user_id 指向 account_user.id，属于跨前缀引用，按 AGENTS.md 不建外键，只保存值。

CREATE TABLE iam_role (
    code        VARCHAR(32)  PRIMARY KEY,
    description VARCHAR(128) NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE iam_user_role (
    user_id    BIGINT      NOT NULL,
    role_code  VARCHAR(32) NOT NULL REFERENCES iam_role (code) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, role_code)
);

CREATE INDEX iam_user_role_role_code_idx ON iam_user_role (role_code);

INSERT INTO iam_role (code, description) VALUES
    ('user', '普通用户'),
    ('admin', '管理员');

-- +goose Down
DROP TABLE IF EXISTS iam_user_role;
DROP TABLE IF EXISTS iam_role;
