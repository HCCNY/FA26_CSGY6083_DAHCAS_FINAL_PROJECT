-- Demo of the payment extras: history table, function, stored procedure.
-- Run in MySQL Workbench / phpMyAdmin as root, on database da2410hc4288as23663.
-- Run one numbered block at a time and screenshot each result.
-- This changes data (step 3 pays $100 on booking 1030). To restore the dummy
-- data afterwards:  python -m app.database.init_db --reset

-- 1. The history table already holds one INSERT row per dummy payment
--    (the triggers fire while seed.sql loads).
SELECT ACTION AS action, COUNT(*) AS rows_logged
FROM   ADH_TRANSACTION_HISTORY
GROUP  BY ACTION;

-- 2. The function: what each booking costs (1001 should be 1270.00).
SELECT BOOKING_ID                          AS booking_id,
       ADH_BOOKING_TOTAL_DUE(BOOKING_ID)   AS total_due
FROM   ADH_BOOKING
WHERE  BOOKING_ID IN (1001, 1005, 1030);

-- 3. The stored procedure: pay $100 on booking 1030 and read the new balance.
CALL ADH_MAKE_PAYMENT(1030, 100.00, 'PayPal', @new_balance);
SELECT @new_balance AS new_balance;   -- 6993.00 - 100.00 = 6893.00

-- 4. The trigger recorded that payment automatically.
SELECT HISTORY_ID, ACTION, CHANGED_AT, CHANGED_BY, TRANSACTION_ID,
       BOOKING_ID, PAYMENT_AMOUNT, PAYMENT_METHOD
FROM   ADH_TRANSACTION_HISTORY
ORDER  BY HISTORY_ID DESC
LIMIT  3;

-- 5. The procedure refuses an overpayment. Expect an error:
--    "Payment is more than the balance due" (nothing is saved).
CALL ADH_MAKE_PAYMENT(1030, 999999.00, 'PayPal', @new_balance);

-- 6. History also records edits. Change the payment from step 3, then look:
--    the UPDATE row shows the payment as it was before the change.
UPDATE ADH_TRANSACTION
SET    PAYMENT_METHOD = 'Credit Card'
WHERE  TRANSACTION_ID = (SELECT MAX(TRANSACTION_ID) FROM (SELECT TRANSACTION_ID FROM ADH_TRANSACTION) AS t);

SELECT HISTORY_ID, ACTION, TRANSACTION_ID, PAYMENT_AMOUNT, PAYMENT_METHOD
FROM   ADH_TRANSACTION_HISTORY
ORDER  BY HISTORY_ID DESC
LIMIT  3;
