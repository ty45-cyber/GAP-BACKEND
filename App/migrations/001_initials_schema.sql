CREATE TABLE IF NOT EXISTS agents (
    id              VARCHAR(36)     PRIMARY KEY,
    name            VARCHAR(200)    NOT NULL,
    owner_did       VARCHAR(500)    NOT NULL,
    hedera_account_id VARCHAR(100)  NULL,
    hcs_topic_id    VARCHAR(100)    NULL,
    hts_badge_token_id VARCHAR(100) NULL,
    hts_badge_serial INT            NULL,
    status          ENUM('active','suspended','revoked','pending') NOT NULL DEFAULT 'pending',
    certification_level ENUM('standard','institutional','regulatory') NOT NULL DEFAULT 'standard',
    policy_ruleset  TEXT            NULL,
    violation_count INT             NOT NULL DEFAULT 0,
    created_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at      DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    last_seen_at    DATETIME(6)     NULL,
    INDEX idx_owner_did (owner_did(100)),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS intent_logs (
    id                      VARCHAR(36)     PRIMARY KEY,
    agent_id                VARCHAR(36)     NOT NULL,
    intent_hash             VARCHAR(64)     NOT NULL UNIQUE,
    action_type             VARCHAR(100)    NOT NULL,
    reasoning_summary       TEXT            NOT NULL,
    payload_schema          TEXT            NOT NULL,
    value_usd               DOUBLE          NULL,
    target_protocol         VARCHAR(200)    NULL,
    risk_level              ENUM('low','medium','high','critical') NOT NULL DEFAULT 'low',
    status                  ENUM('pending','submitted','confirmed','rejected','violation') NOT NULL DEFAULT 'pending',
    hcs_sequence_number     BIGINT          NULL,
    hcs_consensus_timestamp VARCHAR(50)     NULL,
    violation_reason        TEXT            NULL,
    created_at              DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_intent_agent FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE,
    INDEX idx_agent_id (agent_id),
    INDEX idx_intent_hash (intent_hash),
    INDEX idx_risk_level (risk_level),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS compliance_badges (
    id                  VARCHAR(36)     PRIMARY KEY,
    agent_id            VARCHAR(36)     NOT NULL,
    token_id            VARCHAR(100)    NOT NULL,
    serial_number       INT             NOT NULL,
    status              ENUM('valid','suspended','revoked','expired') NOT NULL DEFAULT 'valid',
    certification_level VARCHAR(50)     NOT NULL,
    issuer_did          VARCHAR(500)    NOT NULL,
    metadata_cid        VARCHAR(500)    NULL,
    suspended_reason    TEXT            NULL,
    issued_at           DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    expires_at          DATETIME(6)     NULL,
    last_updated_at     DATETIME(6)     NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    CONSTRAINT fk_badge_agent FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE,
    INDEX idx_agent_id (agent_id),
    INDEX idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;