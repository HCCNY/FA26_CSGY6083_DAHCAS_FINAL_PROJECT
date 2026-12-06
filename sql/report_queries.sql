-- Business analysis queries for the Part 2 report (MySQL 8 / MariaDB 10.4+).
-- Each query: A1 = the SELECT, A3 = the business question (comment above it).
-- Run in MySQL Workbench / phpMyAdmin against da2410hc4288as23663 and screenshot A2 (result).

-- ===========================================================================
-- Q1  Table join with 3+ tables
-- Business question: Which ships bring in the most stateroom revenue, and how
-- many bookings does each one have? (helps decide which ships to promote)
-- ===========================================================================
SELECT s.SHIP_NAME                                              AS ship_name,
       COUNT(b.BOOKING_ID)                                      AS bookings,
       ROUND(SUM(b.STATEROOM_PRICE_PER_NIGHT
                 * DATEDIFF(t.END_DATE, t.START_DATE)), 2)      AS stateroom_revenue
FROM   ADH_CRUISE_SHIP s
JOIN   ADH_TRIP        t ON t.SHIP_ID = s.SHIP_ID
JOIN   ADH_BOOKING     b ON b.TRIP_ID = t.TRIP_ID
GROUP  BY s.SHIP_NAME
ORDER  BY stateroom_revenue DESC;

-- ===========================================================================
-- Q2  Multi-row subquery (IN)
-- Business question: Which customers travel in a group that booked a stateroom
-- with a balcony? (target list for balcony / suite upgrade offers)
-- ===========================================================================
SELECT CONCAT(c.F_NAME, ' ', c.L_NAME) AS customer_name,
       c.CITY                           AS city,
       c.GROUP_ID                       AS group_id
FROM   ADH_CUSTOMER c
WHERE  c.GROUP_ID IN (SELECT b.GROUP_ID
                      FROM   ADH_BOOKING b
                      JOIN   ADH_STATEROOM sr      ON sr.STATEROOM_ID = b.STATEROOM_ID
                      JOIN   ADH_STATEROOM_TYPE st ON st.SR_TYPE_ID   = sr.SR_TYPE_ID
                      WHERE  st.BALCONY > 0)
ORDER  BY c.GROUP_ID, c.L_NAME, c.F_NAME;

-- ===========================================================================
-- Q3  Correlated subquery
-- Business question: Which bookings were priced above the average nightly price
-- of their own ship? (spot premium bookings, compared fairly per ship)
-- ===========================================================================
SELECT b.BOOKING_ID                                   AS booking_id,
       s.SHIP_NAME                                    AS ship_name,
       b.STATEROOM_PRICE_PER_NIGHT                    AS nightly_price,
       ROUND((SELECT AVG(b2.STATEROOM_PRICE_PER_NIGHT)
              FROM   ADH_BOOKING b2
              JOIN   ADH_TRIP t2 ON t2.TRIP_ID = b2.TRIP_ID
              WHERE  t2.SHIP_ID = t.SHIP_ID), 2)      AS ship_avg_price
FROM   ADH_BOOKING b
JOIN   ADH_TRIP        t ON t.TRIP_ID = b.TRIP_ID
JOIN   ADH_CRUISE_SHIP s ON s.SHIP_ID = t.SHIP_ID
WHERE  b.STATEROOM_PRICE_PER_NIGHT >
       (SELECT AVG(b2.STATEROOM_PRICE_PER_NIGHT)
        FROM   ADH_BOOKING b2
        JOIN   ADH_TRIP t2 ON t2.TRIP_ID = b2.TRIP_ID
        WHERE  t2.SHIP_ID = t.SHIP_ID)
ORDER  BY s.SHIP_NAME, b.STATEROOM_PRICE_PER_NIGHT DESC;

-- ===========================================================================
-- Q4  SET operator (UNION)
-- Business question: Which customers bought either the Unlimited Bar or the
-- Specialty Dining package? (one de-duplicated list for a food & drink campaign)
-- ===========================================================================
SELECT c.CUSTOMER_ID                    AS customer_id,
       CONCAT(c.F_NAME, ' ', c.L_NAME)  AS customer_name,
       c.EMAIL                          AS email
FROM   ADH_CUSTOMER c
JOIN   ADH_PACKAGE_BOOKED pb ON pb.CUSTOMER_ID = c.CUSTOMER_ID
JOIN   ADH_PACKAGE p         ON p.PACKAGE_ID   = pb.PACKAGE_ID
WHERE  p.PACKAGE_NAME = 'Unlimited Bar (21+)'
UNION
SELECT c.CUSTOMER_ID,
       CONCAT(c.F_NAME, ' ', c.L_NAME),
       c.EMAIL
FROM   ADH_CUSTOMER c
JOIN   ADH_PACKAGE_BOOKED pb ON pb.CUSTOMER_ID = c.CUSTOMER_ID
JOIN   ADH_PACKAGE p         ON p.PACKAGE_ID   = pb.PACKAGE_ID
WHERE  p.PACKAGE_NAME = 'Specialty Dining (5 Cuisines)'
ORDER  BY customer_name;

-- ===========================================================================
-- Q5  Inline view / WITH clause
-- Business question: Which ships earn more stateroom revenue than the average
-- ship, and by how much? (identify the top-performing part of the fleet)
-- ===========================================================================
WITH ship_revenue AS (
    SELECT s.SHIP_ID,
           s.SHIP_NAME,
           SUM(b.STATEROOM_PRICE_PER_NIGHT
               * DATEDIFF(t.END_DATE, t.START_DATE)) AS revenue
    FROM   ADH_CRUISE_SHIP s
    JOIN   ADH_TRIP    t ON t.SHIP_ID = s.SHIP_ID
    JOIN   ADH_BOOKING b ON b.TRIP_ID = t.TRIP_ID
    GROUP  BY s.SHIP_ID, s.SHIP_NAME
)
SELECT sr.SHIP_NAME                                                      AS ship_name,
       ROUND(sr.revenue, 2)                                              AS revenue,
       ROUND(sr.revenue - (SELECT AVG(revenue) FROM ship_revenue), 2)    AS above_average_by
FROM   ship_revenue sr
WHERE  sr.revenue > (SELECT AVG(revenue) FROM ship_revenue)
ORDER  BY sr.revenue DESC;

-- ===========================================================================
-- Q6  Top-N query
-- Business question: Which 5 bookings have received the most money in payments, after refunds?
-- (the biggest paying bookings, for VIP follow-up)
-- ===========================================================================
SELECT b.BOOKING_ID                        AS booking_id,
       s.SHIP_NAME                         AS ship_name,
       SUM(x.TRANSACTION_TYPE = 'PAYMENT') AS payments_made,
       ROUND(SUM(CASE WHEN x.TRANSACTION_TYPE = 'REFUND'
                      THEN -x.PAYMENT_AMOUNT ELSE x.PAYMENT_AMOUNT END), 2) AS total_paid
FROM   ADH_BOOKING     b
JOIN   ADH_TRANSACTION x ON x.BOOKING_ID = b.BOOKING_ID
JOIN   ADH_TRIP        t ON t.TRIP_ID    = b.TRIP_ID
JOIN   ADH_CRUISE_SHIP s ON s.SHIP_ID    = t.SHIP_ID
GROUP  BY b.BOOKING_ID, s.SHIP_NAME
ORDER  BY total_paid DESC
LIMIT  5;
