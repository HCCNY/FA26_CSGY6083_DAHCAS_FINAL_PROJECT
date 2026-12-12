-- Cruise Trip Booking schema for MySQL 8 / MariaDB 10.4+ (XAMPP).
--
-- Load with the setup script: python -m app.database.init_db  (--reset to rebuild)
-- Tables are created parents first so every FOREIGN KEY target already exists.
-- Triggers for rules that span two tables are at the end of the file.
--
-- docs/database.md describes every table, column and rule, what deleting a row
-- does (ON DELETE CASCADE / RESTRICT), and how this schema changed from the
-- original Oracle design.


-- ---------------------------------------------------------------------------
-- Groups and customers
-- ---------------------------------------------------------------------------

CREATE TABLE ADH_GROUP (
    GROUP_ID INT NOT NULL AUTO_INCREMENT COMMENT 'Group ID',
    CONSTRAINT ADH_GROUP_PK PRIMARY KEY (GROUP_ID)
) COMMENT = 'A travel party; bookings are made per group';

CREATE TABLE ADH_CUSTOMER (
    CUSTOMER_ID INT          NOT NULL AUTO_INCREMENT COMMENT 'Passenger ID',
    F_NAME      VARCHAR(30)  NOT NULL COMMENT 'Customer first name',
    L_NAME      VARCHAR(30)  NOT NULL COMMENT 'Customer last name',
    DOB         DATE         NOT NULL COMMENT 'Customer date of birth',
    STREET      VARCHAR(100) NOT NULL COMMENT 'Street address',
    CITY        VARCHAR(30)  NOT NULL COMMENT 'Address city',
    STATE       VARCHAR(2)   COLLATE utf8mb4_bin COMMENT 'Address state (2-letter code, optional)',
    ZIPCODE     VARCHAR(5)            COMMENT 'Zipcode (5 digits, optional)',
    COUNTRY     VARCHAR(30)  NOT NULL COMMENT 'Address country',
    GENDER      VARCHAR(1)   COLLATE utf8mb4_bin COMMENT 'Gender: M, F or X (optional)',
    NATIONALITY VARCHAR(30)  NOT NULL COMMENT 'Customer nationality',
    EMAIL       VARCHAR(50)  NOT NULL COMMENT 'Customer email',
    PHONE       VARCHAR(20)  NOT NULL COMMENT 'Customer phone number',
    GROUP_ID    INT          NOT NULL COMMENT 'Group ID',
    CONSTRAINT ADH_CUSTOMER_PK PRIMARY KEY (CUSTOMER_ID),
    CONSTRAINT ADH_CUSTOMER_GROUP_FK FOREIGN KEY (GROUP_ID)
        REFERENCES ADH_GROUP (GROUP_ID) ON DELETE RESTRICT,
    CONSTRAINT C_CUSTOMER_F_NAME CHECK (TRIM(F_NAME) <> ''),
    CONSTRAINT C_CUSTOMER_L_NAME CHECK (TRIM(L_NAME) <> ''),
    CONSTRAINT C_CUSTOMER_DOB CHECK (DOB >= '1900-01-01'),
    CONSTRAINT C_CUSTOMER_STATE CHECK (STATE REGEXP '^[A-Z]{2}$'),
    CONSTRAINT C_CUSTOMER_ZIP CHECK (ZIPCODE REGEXP '^[0-9]{5}$'),
    CONSTRAINT C_CUSTOMER_GENDER CHECK (GENDER IN ('M', 'F', 'X')),
    CONSTRAINT C_CUSTOMER_EMAIL CHECK (EMAIL REGEXP '^[^@ ]+@[^@ ]+[.][^@ ]+$'),
    CONSTRAINT C_CUSTOMER_PHONE CHECK (PHONE REGEXP '^[+]?[0-9][0-9 ().-]{6,19}$')
) COMMENT = 'A passenger; every customer belongs to one group';


CREATE TABLE ADH_USER_ACCOUNT (
    USER_ID       INT          NOT NULL AUTO_INCREMENT COMMENT 'User account ID',
    USERNAME      VARCHAR(30)  NOT NULL COMMENT 'Login name',
    PASSWORD_HASH VARCHAR(255) NOT NULL COMMENT 'Password hash (bcrypt or argon2), never the plain password',
    ROLE          VARCHAR(10)  COLLATE utf8mb4_bin NOT NULL DEFAULT 'CUSTOMER' COMMENT 'CUSTOMER or ADMIN',
    CUSTOMER_ID   INT                   COMMENT 'Customer this login belongs to (required for CUSTOMER)',
    CREATED_AT    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'When the account was created',
    LAST_LOGIN_AT DATETIME              COMMENT 'Most recent successful login',
    CONSTRAINT ADH_USER_ACCOUNT_PK PRIMARY KEY (USER_ID),
    CONSTRAINT ADH_USER_ACCOUNT_USERNAME_UK UNIQUE (USERNAME),
    CONSTRAINT ADH_USER_ACCOUNT_CUSTOMER_UK UNIQUE (CUSTOMER_ID),
    CONSTRAINT ADH_USER_ACCOUNT_CUSTOMER_FK FOREIGN KEY (CUSTOMER_ID)
        REFERENCES ADH_CUSTOMER (CUSTOMER_ID) ON DELETE CASCADE,
    CONSTRAINT C_USER_USERNAME CHECK (USERNAME REGEXP '^[A-Za-z0-9_.-]{3,30}$'),
    CONSTRAINT C_USER_PASSWORD_HASH CHECK (CHAR_LENGTH(PASSWORD_HASH) >= 60),
    CONSTRAINT C_USER_ROLE CHECK (ROLE IN ('CUSTOMER', 'ADMIN')),
    CONSTRAINT C_USER_CUSTOMER CHECK (ROLE = 'ADMIN' OR CUSTOMER_ID IS NOT NULL)
) COMMENT = 'A login for the demo app: a customer, or an admin with no customer record';

CREATE TABLE ADH_PASSWORD_RESET (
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


-- ---------------------------------------------------------------------------
-- Ships and what is on them
-- ---------------------------------------------------------------------------

CREATE TABLE ADH_CRUISE_SHIP (
    SHIP_ID      INT         NOT NULL AUTO_INCREMENT COMMENT 'Cruise ship id',
    SHIP_NAME    VARCHAR(30) NOT NULL COMMENT 'Cruise ship name',
    NO_OF_FLOORS SMALLINT    NOT NULL COMMENT 'Number of floors in cruise ship',
    CONSTRAINT ADH_CRUISE_SHIP_PK PRIMARY KEY (SHIP_ID),
    CONSTRAINT C_CRUISE_SHIP_NAME CHECK (TRIM(SHIP_NAME) <> ''),
    CONSTRAINT C_CRUISE_SHIP_NO_FLOORS CHECK (NO_OF_FLOORS BETWEEN 1 AND 99)
) COMMENT = 'A cruise ship';

CREATE TABLE ADH_CRUISE_SHIP_PART (
    CS_PART_ID   INT          NOT NULL AUTO_INCREMENT COMMENT 'Part ID',
    CS_PART_NAME VARCHAR(30)  NOT NULL COMMENT 'Cruise ship part name',
    DESCRIPTION  VARCHAR(100) NOT NULL COMMENT 'Cruise ship part description',
    CONSTRAINT ADH_CRUISE_SHIP_PART_PK PRIMARY KEY (CS_PART_ID),
    CONSTRAINT C_CS_PART_NAME CHECK (TRIM(CS_PART_NAME) <> '')
) COMMENT = 'A section of a ship (e.g. forward, mid, aft) that staterooms are in';

CREATE TABLE ADH_STATEROOM_TYPE (
    SR_TYPE_ID   INT         NOT NULL AUTO_INCREMENT COMMENT 'Stateroom type ID',
    SR_TYPE_NAME VARCHAR(30) NOT NULL COMMENT 'Stateroom type name',
    `SIZE`       SMALLINT    NOT NULL COMMENT 'Stateroom size',
    NO_BEDS      SMALLINT    NOT NULL COMMENT 'Bed count',
    NO_BATHROOMS SMALLINT    NOT NULL COMMENT 'Bathroom count',
    BALCONY      SMALLINT    NOT NULL COMMENT 'Balcony count',
    CONSTRAINT ADH_STATEROOM_TYPE_PK PRIMARY KEY (SR_TYPE_ID),
    CONSTRAINT ADH_STATEROOM_TYPE_NAME_UK UNIQUE (SR_TYPE_NAME),
    CONSTRAINT C_SR_TYPE_NAME CHECK (TRIM(SR_TYPE_NAME) <> ''),
    CONSTRAINT C_SR_TYPE_SIZE CHECK (`SIZE` > 0),
    CONSTRAINT C_SR_TYPE_BEDS CHECK (NO_BEDS BETWEEN 1 AND 99),
    CONSTRAINT C_SR_TYPE_BATHROOMS CHECK (NO_BATHROOMS BETWEEN 1 AND 99),
    CONSTRAINT C_SR_TYPE_BALCONY CHECK (BALCONY BETWEEN 0 AND 99)
) COMMENT = 'A kind of stateroom; size and amenities shared by every room of that kind';

CREATE TABLE ADH_STATEROOM (
    STATEROOM_ID INT NOT NULL AUTO_INCREMENT COMMENT 'Stateroom ID',
    SR_TYPE_ID   INT NOT NULL COMMENT 'Stateroom type ID',
    CS_PART_ID   INT NOT NULL COMMENT 'Cruise ship part id',
    SHIP_ID      INT NOT NULL COMMENT 'Cruise ship id',
    CONSTRAINT ADH_STATEROOM_PK PRIMARY KEY (STATEROOM_ID),
    CONSTRAINT ADH_STATEROOM_TYPE_FK FOREIGN KEY (SR_TYPE_ID)
        REFERENCES ADH_STATEROOM_TYPE (SR_TYPE_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_STATEROOM_CS_PART_FK FOREIGN KEY (CS_PART_ID)
        REFERENCES ADH_CRUISE_SHIP_PART (CS_PART_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_STATEROOM_CS_FK FOREIGN KEY (SHIP_ID)
        REFERENCES ADH_CRUISE_SHIP (SHIP_ID) ON DELETE CASCADE
) COMMENT = 'A bookable room on a ship';

CREATE TABLE ADH_ACTIVITY (
    ACTIVITY_ID   INT         NOT NULL AUTO_INCREMENT COMMENT 'Activity ID',
    ACTIVITY_NAME VARCHAR(30) NOT NULL COMMENT 'Activity name',
    CONSTRAINT ADH_ACTIVITY_PK PRIMARY KEY (ACTIVITY_ID),
    CONSTRAINT ADH_ACTIVITY_NAME_UK UNIQUE (ACTIVITY_NAME),
    CONSTRAINT C_ACTIVITY_NAME CHECK (TRIM(ACTIVITY_NAME) <> '')
) COMMENT = 'A kind of onboard activity (e.g. pool, casino, theater)';

CREATE TABLE ADH_SHIP_ACTIVITY (
    FLOOR       SMALLINT NOT NULL COMMENT 'Floor number',
    NO_UNITS    SMALLINT NOT NULL COMMENT 'Units count',
    SHIP_ID     INT      NOT NULL COMMENT 'Cruise ship ID',
    ACTIVITY_ID INT      NOT NULL COMMENT 'Activity ID',
    CONSTRAINT ADH_SHIP_ACTIVITY_PK PRIMARY KEY (SHIP_ID, ACTIVITY_ID, FLOOR),
    CONSTRAINT ADH_SHIP_ACTIVITY_CS_FK FOREIGN KEY (SHIP_ID)
        REFERENCES ADH_CRUISE_SHIP (SHIP_ID) ON DELETE CASCADE,
    CONSTRAINT ADH_SHIP_ACTIVITY_FK FOREIGN KEY (ACTIVITY_ID)
        REFERENCES ADH_ACTIVITY (ACTIVITY_ID) ON DELETE RESTRICT,
    CONSTRAINT C_SHIP_ACTIVITY_FLOOR CHECK (FLOOR BETWEEN 1 AND 99),
    CONSTRAINT C_SHIP_ACTIVITY_UNITS CHECK (NO_UNITS BETWEEN 1 AND 99)
) COMMENT = 'Which activities a ship has, on which floor, and how many';

CREATE TABLE ADH_RESTAURANT (
    RESTAURANT_ID   INT         NOT NULL AUTO_INCREMENT COMMENT 'Restaurant ID',
    RESTAURANT_NAME VARCHAR(30) NOT NULL COMMENT 'Restaurant name',
    MEAL_TYPE       VARCHAR(30) NOT NULL COMMENT 'Meal type',
    OPEN_TIME       TIME        NOT NULL COMMENT 'Opening time',
    CLOSING_TIME    TIME        NOT NULL COMMENT 'Closing time',
    FLOOR           SMALLINT    NOT NULL COMMENT 'Restaurant floor',
    SHIP_ID         INT         NOT NULL COMMENT 'Cruise ship id',
    CONSTRAINT ADH_RESTAURANT_PK PRIMARY KEY (RESTAURANT_ID),
    CONSTRAINT ADH_RESTAURANT_CS_FK FOREIGN KEY (SHIP_ID)
        REFERENCES ADH_CRUISE_SHIP (SHIP_ID) ON DELETE CASCADE,
    CONSTRAINT C_RESTAURANT_NAME CHECK (TRIM(RESTAURANT_NAME) <> ''),
    CONSTRAINT C_RESTAURANT_MEAL_TYPE CHECK (TRIM(MEAL_TYPE) <> ''),
    CONSTRAINT C_RESTAURANT_HOURS CHECK (OPEN_TIME <> CLOSING_TIME),
    CONSTRAINT C_RESTAURANT_FLOOR CHECK (FLOOR BETWEEN 1 AND 99)
) COMMENT = 'A restaurant on a ship';


-- ---------------------------------------------------------------------------
-- Ports and trips
-- ---------------------------------------------------------------------------

CREATE TABLE ADH_PORT (
    PORT_ID          INT          NOT NULL AUTO_INCREMENT COMMENT 'Port id',
    PORT_NAME        VARCHAR(100) NOT NULL COMMENT 'Port name',
    STREET           VARCHAR(150) NOT NULL COMMENT 'Port street address',
    CITY             VARCHAR(100) NOT NULL COMMENT 'City',
    STATE            VARCHAR(2)   COLLATE utf8mb4_bin COMMENT 'Port state address (2-letter code, optional)',
    ZIPCODE          VARCHAR(5)            COMMENT 'Numeric zipcode (5 digits, optional)',
    COUNTRY          VARCHAR(30)  NOT NULL COMMENT 'Port country',
    NEAREST_AIRPORT  VARCHAR(50)  NOT NULL COMMENT 'Name of nearest airport',
    PARKING_CAPACITY SMALLINT              COMMENT 'Parking capacity (optional)',
    CONSTRAINT ADH_PORT_PK PRIMARY KEY (PORT_ID),
    CONSTRAINT C_PORT_NAME CHECK (TRIM(PORT_NAME) <> ''),
    CONSTRAINT C_PORT_STATE CHECK (STATE REGEXP '^[A-Z]{2}$'),
    CONSTRAINT C_PORT_ZIP CHECK (ZIPCODE REGEXP '^[0-9]{5}$'),
    CONSTRAINT C_PORT_PARKING CHECK (PARKING_CAPACITY BETWEEN 0 AND 999)
) COMMENT = 'A port where trips stop';

CREATE TABLE ADH_TRIP (
    TRIP_ID    INT  NOT NULL AUTO_INCREMENT COMMENT 'Trip ID',
    START_DATE DATE NOT NULL COMMENT 'Start date',
    END_DATE   DATE NOT NULL COMMENT 'End date',
    SHIP_ID    INT  NOT NULL COMMENT 'Cruise ship id',
    CONSTRAINT ADH_TRIP_PK PRIMARY KEY (TRIP_ID),
    CONSTRAINT ADH_TRIP_CS_FK FOREIGN KEY (SHIP_ID)
        REFERENCES ADH_CRUISE_SHIP (SHIP_ID) ON DELETE RESTRICT,
    CONSTRAINT C_TRIP_DATES CHECK (END_DATE > START_DATE)
) COMMENT = 'A cruise: one ship sailing between two dates';

CREATE TABLE ADH_PORT_STOP (
    STOP_NO     SMALLINT NOT NULL COMMENT 'Order of stop in trip',
    PSTART_DATE DATETIME NOT NULL COMMENT 'Arrival at the port (date and time)',
    PEND_DATE   DATETIME NOT NULL COMMENT 'Departure from the port (date and time)',
    TRIP_ID     INT      NOT NULL COMMENT 'trip id',
    PORT_ID     INT      NOT NULL COMMENT 'port id',
    CONSTRAINT ADH_PORT_STOP_PK PRIMARY KEY (STOP_NO, TRIP_ID),
    CONSTRAINT ADH_PORT_STOP_TRIP_FK FOREIGN KEY (TRIP_ID)
        REFERENCES ADH_TRIP (TRIP_ID) ON DELETE CASCADE,
    CONSTRAINT ADH_PORT_STOP_PORT_FK FOREIGN KEY (PORT_ID)
        REFERENCES ADH_PORT (PORT_ID) ON DELETE RESTRICT,
    CONSTRAINT C_PORT_STOP_NO CHECK (STOP_NO >= 1),
    CONSTRAINT C_PORT_STOP_DATES CHECK (PEND_DATE >= PSTART_DATE)
) COMMENT = 'One stop on a trip itinerary, in order';

CREATE TABLE ADH_TRIP_ROOM_PRICE (
    TRIP_ID         INT          NOT NULL COMMENT 'Trip ID',
    SR_TYPE_ID      INT          NOT NULL COMMENT 'Stateroom type ID',
    PRICE_PER_NIGHT DECIMAL(8,2) NOT NULL COMMENT 'Nightly price of this kind of room on this trip',
    CONSTRAINT ADH_TRIP_ROOM_PRICE_PK PRIMARY KEY (TRIP_ID, SR_TYPE_ID),
    CONSTRAINT ADH_TRIP_ROOM_PRICE_TRIP_FK FOREIGN KEY (TRIP_ID)
        REFERENCES ADH_TRIP (TRIP_ID) ON DELETE CASCADE,
    CONSTRAINT ADH_TRIP_ROOM_PRICE_TYPE_FK FOREIGN KEY (SR_TYPE_ID)
        REFERENCES ADH_STATEROOM_TYPE (SR_TYPE_ID) ON DELETE RESTRICT,
    CONSTRAINT C_TRIP_ROOM_PRICE CHECK (PRICE_PER_NIGHT > 0)
) COMMENT = 'Nightly price of each kind of room on a trip, set by an admin when the trip is made available; a booking copies it';


-- ---------------------------------------------------------------------------
-- Bookings, packages and payments
-- ---------------------------------------------------------------------------

CREATE TABLE ADH_PACKAGE (
    PACKAGE_ID   INT           NOT NULL AUTO_INCREMENT COMMENT 'Package ID',
    PACKAGE_NAME VARCHAR(30)   NOT NULL COMMENT 'Package name',
    RATE         DECIMAL(10,2) NOT NULL COMMENT 'Package rate',
    RATE_TYPE    VARCHAR(1)    COLLATE utf8mb4_bin NOT NULL COMMENT 'Rate type if per night (N) or trip (T)',
    CONSTRAINT ADH_PACKAGE_PK PRIMARY KEY (PACKAGE_ID),
    CONSTRAINT ADH_PACKAGE_NAME_UK UNIQUE (PACKAGE_NAME),
    CONSTRAINT C_PACKAGE_NAME CHECK (TRIM(PACKAGE_NAME) <> ''),
    CONSTRAINT C_PACKAGE_RATE CHECK (RATE >= 0),
    CONSTRAINT CH_INH_PACKAGE CHECK (RATE_TYPE IN ('N', 'T'))
) COMMENT = 'An add-on package (e.g. drinks, Wi-Fi) charged per night or per trip';

CREATE TABLE ADH_BOOKING (
    BOOKING_ID                INT          NOT NULL AUTO_INCREMENT COMMENT 'Invoice ID',
    INVOICE_DATE              DATE         NOT NULL COMMENT 'Invoice date',
    STATEROOM_PRICE_PER_NIGHT DECIMAL(8,2) NOT NULL COMMENT 'Stateroom price per night',
    GROUP_ID                  INT          NOT NULL COMMENT 'Group ID',
    TRIP_ID                   INT          NOT NULL COMMENT 'Trip ID',
    STATEROOM_ID              INT          NOT NULL COMMENT 'Stateroom ID',
    CONSTRAINT ADH_BOOKING_PK PRIMARY KEY (BOOKING_ID),
    CONSTRAINT ADH_BOOKING_GROUP_FK FOREIGN KEY (GROUP_ID)
        REFERENCES ADH_GROUP (GROUP_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_BOOKING_TRIP_FK FOREIGN KEY (TRIP_ID)
        REFERENCES ADH_TRIP (TRIP_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_BOOKING_STATEROOM_FK FOREIGN KEY (STATEROOM_ID)
        REFERENCES ADH_STATEROOM (STATEROOM_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_BOOKING_TRIP_STATEROOM_UK UNIQUE (TRIP_ID, STATEROOM_ID),
    CONSTRAINT C_BOOKING_PRICE CHECK (STATEROOM_PRICE_PER_NIGHT > 0)
) COMMENT = 'A group''s reservation of a stateroom on a trip; also the invoice';

CREATE TABLE ADH_PACKAGE_BOOKED (
    BOOKING_ID  INT NOT NULL COMMENT 'Booking id',
    CUSTOMER_ID INT NOT NULL COMMENT 'Customer ID',
    PACKAGE_ID  INT NOT NULL COMMENT 'Package ID',
    CONSTRAINT ADH_PACKAGE_BOOKED_PK PRIMARY KEY (BOOKING_ID, CUSTOMER_ID, PACKAGE_ID),
    CONSTRAINT ADH_PACKAGE_BOOKING_FK FOREIGN KEY (BOOKING_ID)
        REFERENCES ADH_BOOKING (BOOKING_ID) ON DELETE CASCADE,
    CONSTRAINT ADH_PACKAGE_CUSTOMER_FK FOREIGN KEY (CUSTOMER_ID)
        REFERENCES ADH_CUSTOMER (CUSTOMER_ID) ON DELETE RESTRICT,
    CONSTRAINT ADH_PACKAGE_BOOKED_FK FOREIGN KEY (PACKAGE_ID)
        REFERENCES ADH_PACKAGE (PACKAGE_ID) ON DELETE RESTRICT
) COMMENT = 'Which customer on a booking bought which package';

CREATE TABLE ADH_TRANSACTION (
    TRANSACTION_ID INT           NOT NULL AUTO_INCREMENT COMMENT 'Transaction ID',
    PAYMENT_DATE   DATE          NOT NULL COMMENT 'Payment date',
    PAYMENT_AMOUNT DECIMAL(9,2)  NOT NULL DEFAULT 0 COMMENT 'Payment amount',
    PAYMENT_METHOD VARCHAR(30)   COLLATE utf8mb4_bin NOT NULL COMMENT 'Payment method: Credit Card, Debit Card, Apple Pay, PayPal, Gift Card or Bank Transfer',
    BOOKING_ID     INT           NOT NULL COMMENT 'Booking ID',
    TRANSACTION_TYPE VARCHAR(10) COLLATE utf8mb4_bin NOT NULL DEFAULT 'PAYMENT' COMMENT 'PAYMENT (money in) or REFUND (money back to the customer)',
    CONSTRAINT ADH_TRANSACTION_PK PRIMARY KEY (TRANSACTION_ID),
    CONSTRAINT ADH_TRANSACTION_BOOKING_FK FOREIGN KEY (BOOKING_ID)
        REFERENCES ADH_BOOKING (BOOKING_ID) ON DELETE RESTRICT,
    CONSTRAINT C_TRANSACTION_AMOUNT CHECK (PAYMENT_AMOUNT >= 0),
    CONSTRAINT C_TRANSACTION_TYPE CHECK (TRANSACTION_TYPE IN ('PAYMENT', 'REFUND')),
    CONSTRAINT C_TRANSACTION_METHOD CHECK (PAYMENT_METHOD IN ('Credit Card', 'Debit Card', 'Apple Pay', 'PayPal', 'Gift Card', 'Bank Transfer'))
) COMMENT = 'A payment toward a booking, or a refund back to the customer; a booking can be paid in several parts';


-- Audit trail for payments. A trigger (below) copies every change made to
-- ADH_TRANSACTION into this table, so a payment that is edited or deleted can
-- still be traced. It has no foreign keys on purpose: history must survive
-- even if the original row or booking is later removed.
CREATE TABLE ADH_TRANSACTION_HISTORY (
    HISTORY_ID     INT           NOT NULL AUTO_INCREMENT COMMENT 'History row ID',
    ACTION         VARCHAR(6)    COLLATE utf8mb4_bin NOT NULL COMMENT 'What happened: INSERT, UPDATE or DELETE',
    CHANGED_AT     DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT 'When the change happened',
    CHANGED_BY     VARCHAR(100)  NOT NULL COMMENT 'Database user who made the change',
    TRANSACTION_ID INT           NOT NULL COMMENT 'Transaction ID of the payment that changed',
    BOOKING_ID     INT           NOT NULL COMMENT 'Booking the payment belongs to',
    PAYMENT_DATE   DATE          NOT NULL COMMENT 'Payment date',
    PAYMENT_AMOUNT DECIMAL(9,2)  NOT NULL COMMENT 'Payment amount',
    PAYMENT_METHOD VARCHAR(30)   NOT NULL COMMENT 'Payment method',
    TRANSACTION_TYPE VARCHAR(10) COLLATE utf8mb4_bin NOT NULL DEFAULT 'PAYMENT' COMMENT 'PAYMENT or REFUND',
    CONSTRAINT ADH_TRANSACTION_HISTORY_PK PRIMARY KEY (HISTORY_ID),
    CONSTRAINT C_TRANSACTION_HISTORY_ACTION CHECK (ACTION IN ('INSERT', 'UPDATE', 'DELETE'))
) COMMENT = 'Audit trail: a copy of each payment row when it is added, changed or deleted (INSERT stores the new row; UPDATE and DELETE store the row as it was before)';

-- ---------------------------------------------------------------------------
-- Indexes for the queries the app runs most (B-tree, the MySQL default)
-- ---------------------------------------------------------------------------
CREATE INDEX ADH_TRIP_START_IX ON ADH_TRIP (START_DATE);
CREATE INDEX ADH_BOOKING_INVOICE_IX ON ADH_BOOKING (INVOICE_DATE);
CREATE INDEX ADH_TRANSACTION_BOOKING_DATE_IX ON ADH_TRANSACTION (BOOKING_ID, PAYMENT_DATE);


-- ---------------------------------------------------------------------------
-- Triggers: rules that compare rows in two tables
-- ---------------------------------------------------------------------------
-- CHECK constraints can only see one row, so these rules use triggers. The
-- DELIMITER lines let each trigger body contain semicolons; the setup script
-- and MySQL Workbench both understand them.

DELIMITER //

-- A payment can't be dated before its booking's invoice date (it may be after
-- the trip ends).
CREATE TRIGGER ADH_TRANSACTION_DATE_BI
BEFORE INSERT ON ADH_TRANSACTION
FOR EACH ROW
BEGIN
    IF NEW.PAYMENT_DATE < (SELECT INVOICE_DATE FROM ADH_BOOKING
                           WHERE BOOKING_ID = NEW.BOOKING_ID) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'PAYMENT_DATE can''t be before the booking''s INVOICE_DATE';
    END IF;
END//

CREATE TRIGGER ADH_TRANSACTION_DATE_BU
BEFORE UPDATE ON ADH_TRANSACTION
FOR EACH ROW
BEGIN
    IF NEW.PAYMENT_DATE < (SELECT INVOICE_DATE FROM ADH_BOOKING
                           WHERE BOOKING_ID = NEW.BOOKING_ID) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'PAYMENT_DATE can''t be before the booking''s INVOICE_DATE';
    END IF;
END//

-- Moving a booking's invoice date later than a payment already made on it
-- would break the same rule.
CREATE TRIGGER ADH_BOOKING_INVOICE_DATE_BU
BEFORE UPDATE ON ADH_BOOKING
FOR EACH ROW
BEGIN
    IF NEW.INVOICE_DATE > (SELECT MIN(PAYMENT_DATE) FROM ADH_TRANSACTION
                           WHERE BOOKING_ID = NEW.BOOKING_ID) THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'INVOICE_DATE can''t be after a payment already made on this booking';
    END IF;
END//

-- ---------------------------------------------------------------------------
-- History triggers: record every change to a payment in ADH_TRANSACTION_HISTORY
-- ---------------------------------------------------------------------------
-- INSERT stores the new row. UPDATE and DELETE store the row as it was before
-- the change. USER() is the database login that made the change.
CREATE TRIGGER ADH_TRANSACTION_HIST_AI
AFTER INSERT ON ADH_TRANSACTION
FOR EACH ROW
BEGIN
    INSERT INTO ADH_TRANSACTION_HISTORY
        (ACTION, CHANGED_BY, TRANSACTION_ID, BOOKING_ID,
         PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, TRANSACTION_TYPE)
    VALUES
        ('INSERT', USER(), NEW.TRANSACTION_ID, NEW.BOOKING_ID,
         NEW.PAYMENT_DATE, NEW.PAYMENT_AMOUNT, NEW.PAYMENT_METHOD, NEW.TRANSACTION_TYPE);
END//

CREATE TRIGGER ADH_TRANSACTION_HIST_AU
AFTER UPDATE ON ADH_TRANSACTION
FOR EACH ROW
BEGIN
    INSERT INTO ADH_TRANSACTION_HISTORY
        (ACTION, CHANGED_BY, TRANSACTION_ID, BOOKING_ID,
         PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, TRANSACTION_TYPE)
    VALUES
        ('UPDATE', USER(), OLD.TRANSACTION_ID, OLD.BOOKING_ID,
         OLD.PAYMENT_DATE, OLD.PAYMENT_AMOUNT, OLD.PAYMENT_METHOD, OLD.TRANSACTION_TYPE);
END//

CREATE TRIGGER ADH_TRANSACTION_HIST_AD
AFTER DELETE ON ADH_TRANSACTION
FOR EACH ROW
BEGIN
    INSERT INTO ADH_TRANSACTION_HISTORY
        (ACTION, CHANGED_BY, TRANSACTION_ID, BOOKING_ID,
         PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, TRANSACTION_TYPE)
    VALUES
        ('DELETE', USER(), OLD.TRANSACTION_ID, OLD.BOOKING_ID,
         OLD.PAYMENT_DATE, OLD.PAYMENT_AMOUNT, OLD.PAYMENT_METHOD, OLD.TRANSACTION_TYPE);
END//
-- ---------------------------------------------------------------------------
-- Function and stored procedure for payments
-- ---------------------------------------------------------------------------

-- Total due for a booking: stateroom (price per night x nights) plus packages.
-- A package priced per night (RATE_TYPE N) costs rate x nights; a package
-- priced per trip (T) costs its rate once. Returns NULL if the booking does
-- not exist. (The team agreed this formula; see the README.)
CREATE FUNCTION ADH_BOOKING_TOTAL_DUE(p_booking_id INT)
RETURNS DECIMAL(12,2)
READS SQL DATA
BEGIN
    DECLARE v_total DECIMAL(12,2);

    SELECT b.STATEROOM_PRICE_PER_NIGHT * DATEDIFF(t.END_DATE, t.START_DATE)
           + IFNULL((SELECT SUM(CASE p.RATE_TYPE
                                    WHEN 'N' THEN p.RATE * DATEDIFF(t.END_DATE, t.START_DATE)
                                    ELSE p.RATE
                                END)
                     FROM   ADH_PACKAGE_BOOKED pb
                     JOIN   ADH_PACKAGE p ON p.PACKAGE_ID = pb.PACKAGE_ID
                     WHERE  pb.BOOKING_ID = b.BOOKING_ID), 0)
    INTO   v_total
    FROM   ADH_BOOKING b
    JOIN   ADH_TRIP    t ON t.TRIP_ID = b.TRIP_ID
    WHERE  b.BOOKING_ID = p_booking_id;

    RETURN v_total;
END//

-- Make a payment as one transaction. It locks the booking row first
-- (SELECT ... FOR UPDATE) so two people paying at once are handled one after
-- the other, then refuses a payment that is zero, more than the balance, or
-- for a booking that is already paid. Any error rolls everything back.
-- Call it like:  CALL ADH_MAKE_PAYMENT(1005, 100.00, 'PayPal', @balance);
CREATE PROCEDURE ADH_MAKE_PAYMENT(
    IN  p_booking_id  INT,
    IN  p_amount      DECIMAL(9,2),
    IN  p_method      VARCHAR(30),
    OUT p_new_balance DECIMAL(12,2))
BEGIN
    DECLARE v_booking INT DEFAULT NULL;
    DECLARE v_total   DECIMAL(12,2);
    DECLARE v_paid    DECIMAL(12,2);

    -- On any error: undo the whole payment, then pass the error on.
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;

    -- Lock the booking so a second payment on it has to wait.
    SELECT BOOKING_ID INTO v_booking
    FROM   ADH_BOOKING
    WHERE  BOOKING_ID = p_booking_id
    FOR UPDATE;

    IF v_booking IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Booking not found';
    END IF;

    IF p_amount IS NULL OR p_amount <= 0 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Payment must be more than zero';
    END IF;

    SET v_total = ADH_BOOKING_TOTAL_DUE(p_booking_id);

SELECT IFNULL(SUM(CASE WHEN TRANSACTION_TYPE = 'REFUND'
 THEN -PAYMENT_AMOUNT ELSE PAYMENT_AMOUNT END), 0) INTO v_paid    
 FROM   ADH_TRANSACTION
    WHERE  BOOKING_ID = p_booking_id;

    IF v_paid >= v_total THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'This booking is already paid in full';
    END IF;

    IF v_paid + p_amount > v_total THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Payment is more than the balance due';
    END IF;

    INSERT INTO ADH_TRANSACTION (PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, BOOKING_ID)
    VALUES (CURDATE(), p_amount, p_method, p_booking_id);

    SET p_new_balance = v_total - v_paid - p_amount;

    COMMIT;
END//

DELIMITER ;
