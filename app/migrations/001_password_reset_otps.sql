-- Password-reset OTPs are separate from registration OTPs.
-- Apply only to an explicitly selected non-production database.

CREATE TABLE IF NOT EXISTS password_reset_otps (
    id BIGSERIAL PRIMARY KEY,
    mobile VARCHAR(15) NOT NULL,
    code_hash VARCHAR(64) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0
        CHECK (failed_attempts >= 0),
    consumed_at TIMESTAMP NULL
);

CREATE INDEX IF NOT EXISTS idx_password_reset_otps_mobile_latest
    ON password_reset_otps (mobile, id DESC);
