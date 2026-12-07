-- Adds ADH_PASSWORD_RESET: the one-time links behind "Forgot password?". Only a SHA-256
-- hash of each token is stored; the token itself exists only in the email.
-- For a database built before this table existed. A fresh `init_db --reset`
-- already has it. IF NOT EXISTS makes running this twice harmless.
-- Run: python -m app.database.migrate

CREATE TABLE IF NOT EXISTS ADH_PASSWORD_RESET (
    RESET_ID   INT          NOT NULL AUTO_INCREMENT COMMENT 'Reset request ID',
    USER_ID    INT          NOT NULL COMMENT 'Login whose password can be reset',
    TOKEN_HASH CHAR(64)     COLLATE utf8mb4_bin NOT NULL COMMENT 'SHA-256 of the emailed token (the token itself is never stored)',
    CREATED_AT DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'When the link was made',
    EXPIRES_AT DATETIME     NOT NULL COMMENT 'The link stops working at this time',
    USED_AT    DATETIME              COMMENT 'When the link was used (empty until then)',
    CONSTRAINT ADH_PASSWORD_RESET_PK PRIMARY KEY (RESET_ID),
    CONSTRAINT ADH_PASSWORD_RESET_TOKEN_UK UNIQUE (TOKEN_HASH),
    CONSTRAINT ADH_PASSWORD_RESET_USER_FK FOREIGN KEY (USER_ID)
        REFERENCES ADH_USER_ACCOUNT (USER_ID) ON DELETE CASCADE,
    CONSTRAINT C_PASSWORD_RESET_TOKEN CHECK (CHAR_LENGTH(TOKEN_HASH) = 64),
    CONSTRAINT C_PASSWORD_RESET_EXPIRY CHECK (EXPIRES_AT > CREATED_AT),
    INDEX ADH_PASSWORD_RESET_USER_IX (USER_ID)
) COMMENT = 'A one-time, short-lived link that lets a customer set a new password';
