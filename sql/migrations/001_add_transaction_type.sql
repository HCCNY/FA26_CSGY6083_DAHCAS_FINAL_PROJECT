-- Adds TRANSACTION_TYPE to ADH_TRANSACTION so a refund can be recorded as its own
-- row: PAYMENT_AMOUNT stays 0 or more, and TRANSACTION_TYPE says whether the money
-- came in (PAYMENT) or went back to the customer (REFUND).
-- For a database built before this column existed. A fresh `init_db --reset`
-- already has it. Existing rows become PAYMENT.
-- Run: python -m app.database.migrate

ALTER TABLE ADH_TRANSACTION
    ADD COLUMN TRANSACTION_TYPE VARCHAR(10) COLLATE utf8mb4_bin NOT NULL DEFAULT 'PAYMENT'
        COMMENT 'PAYMENT (money in) or REFUND (money back to the customer)',
    ADD CONSTRAINT C_TRANSACTION_TYPE CHECK (TRANSACTION_TYPE IN ('PAYMENT', 'REFUND'));
