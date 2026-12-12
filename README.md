# CSGY6083 Project

## Team Members

- `da2410 - Dayana Alejandro`
- `hc4288 - Hoi Cheng`
- `as23663 - Ahana Shaikh`

## Architecture and Database Design

- [`docs/project_Roadmap.html`](docs/project_Roadmap.html) charts every component:
  the pages, API endpoints, database queries and tables, how they connect, who
  owns each one, and whether it's built, being revised or not built yet. Open
  it in a browser (double-click it; no server needed). To update it, edit the
  DATA section at the top of its `<script>`: one entry per box and per arrow.
- [`docs/database.md`](docs/database.md) documents the tables, columns,
  relationships and rules, including an ER diagram.

## Local Setup

You only need to do steps 1–5 once per machine. After that, each time you work
on the project: start MySQL in XAMPP, activate the virtual environment (step 3)
and run the API (step 6).

### 1. Start MySQL

Open the XAMPP Control Panel and click **Start** next to **MySQL**. Leave it
running while you work. Note the number in its **Port(s)** column, usually
`3306` but sometimes `3307` (for example when another MySQL already uses
3306). You'll need it in step 4.

MySQL Workbench is only a viewer: having it open doesn't start the MySQL
server.

### 2. Check your Python

You need the standard Python 3.10 or newer from
[python.org](https://www.python.org/downloads/), 64-bit. On Windows, list the
versions you have with:

```powershell
py --list
```

Don't use the Python that comes with MSYS2 or Cygwin (`python` pointing into a
folder like `C:\msys64\...`): pip can't install `pydantic-core`, which FastAPI
needs, on those.

### 3. Create a virtual environment and install the dependencies

A virtual environment (`.venv`) is this project's own copy of Python and its
packages. From the project root on Windows (PowerShell), using a version from
`py --list`:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Your prompt now starts with `(.venv)`. Activate it again (the second line) in
every new terminal before running the project. If PowerShell says running
scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
once, then try again. `.venv` is ignored by git.

### 4. Create your `.env` file

Copy `.env.example` to a new file named `.env` in the project root:

```bash
cp .env.example .env        # macOS / Linux / Git Bash
copy .env.example .env      # Windows (PowerShell or Command Prompt)
```

Then open `.env` and check it:

| Setting               | What to put                                                                 |
| --------------------- | --------------------------------------------------------------------------- |
| `MYSQL_HOST`          | Keep `127.0.0.1`.                                                           |
| `MYSQL_PORT`          | The MySQL port from the XAMPP Control Panel (step 1), usually `3306`.       |
| `MYSQL_ROOT_USER`     | `root` (XAMPP's default admin).                                             |
| `MYSQL_ROOT_PASSWORD` | Leave blank. XAMPP's root has no password unless you set one yourself.      |
| `MYSQL_USER`          | `root` for local demos (the team default). Or any other name, and the setup script creates that user with no permission to drop or alter tables. |
| `MYSQL_PASSWORD`      | Blank when `MYSQL_USER` is `root`, unless your root has a password: then put it here too. Otherwise any password for your user. |
| `MYSQL_DATABASE`      | Keep `da2410hc4288as23663`.                                                 |
| `SESSION_SECRET_KEY`  | A long random value. It signs the login session cookie.                     |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Only for "Forgot password?" emails. Create a free [Mailtrap](https://mailtrap.io) account, open **Email Testing > Inboxes > SMTP Settings** and copy the host, port, username and password. Leave `SMTP_HOST` blank to turn reset emails off. |
| `MAIL_FROM`, `APP_BASE_URL` | Keep the defaults. `APP_BASE_URL` is where the emailed reset link points (`http://127.0.0.1:8000`). |

`.env` is ignored by git, so your settings stay on your machine. If you change
`.env` while the API is running, stop it and start it again (step 6): it only
reads `.env` when it starts.

### 5. Set up the database

```bash
python -m app.database.init_db
```

This connects as root and:

1. creates the database. If `MYSQL_USER` is a separate user rather than
   `root`, it also creates that user with permission to read, add, update and
   delete rows but not to change or drop tables (see
   [Deleting Data](docs/database.md#deleting-data)),
2. creates the tables from `sql/schema.sql`,
3. loads the dummy data from `sql/seed.sql`.

It's safe to run again. If the tables already exist, it leaves them and their
data alone.

To wipe the database and rebuild it from the SQL files (for example after the
schema or dummy data changes):

```bash
python -m app.database.init_db --reset
```

It asks for confirmation first; add `--yes` to skip the prompt.

### 6. Run the API

With MySQL running and the virtual environment active (`(.venv)` in your
prompt):

```bash
uvicorn main:app --reload
```

When it prints `Uvicorn running on http://127.0.0.1:8000`, open
<http://127.0.0.1:8000/health/mysql>. You should see
`{"status": "ok", "database": "da2410hc4288as23663"}`. Leave the terminal open
while you work; press **Ctrl+C** in it to stop the server.

### Viewing the pages locally

With the server running, open the pages in your browser at
<http://127.0.0.1:8000/>, for example <http://127.0.0.1:8000/book-cruise>
(see [Application Pages](#application-pages)). `--reload` restarts the server
when you save a Python file. After editing HTML, CSS or JavaScript, refresh the
page.

You can also double-click a file in `app/static/` to see its layout without the
server, but data such as the trip list won't load: pages get their data from the
API, which only answers at `http://127.0.0.1:8000`.

## Run Tests

```bash
pip install -r requirements-dev.txt
pytest -v
```

## Changing the Schema or Dummy Data

- Table definitions go in `sql/schema.sql` and inserts go in `sql/seed.sql`.
- Don't include `CREATE DATABASE` or `USE` statements. The setup script
  manages the database (it skips them if they're there).
- Order matters: create and fill parent tables before the tables that reference
  them with foreign keys.
- Triggers (or anything else whose body contains `;`) go between
  `DELIMITER //` and `DELIMITER ;` lines, as at the end of `sql/schema.sql`.
- After editing either file, run `python -m app.database.init_db --reset`.
  That wipes the database. To add a new column or rule to a database you
  already have **without** losing its data, put the `ALTER` in a numbered file
  in `sql/migrations/` and run `python -m app.database.migrate` (safe to run
  twice). A database built before `ADH_TRANSACTION.TRANSACTION_TYPE` or
  `ADH_PASSWORD_RESET` existed needs this once.
- To check row counts (e.g. for screenshots), run `sql/counts.sql` in MySQL
  Workbench.

## Demo Logins

The dummy data includes login accounts. Passwords are stored as bcrypt hashes.

| Who | Username | Password |
| --- | --- | --- |
| Any adult customer | `first.last`, e.g. `maria.gonzalez`, `liam.obrien` | `CruiseDemo2026!` |
| Admin | `admin` | `AdminDemo2026!` |

These are for the local demo only. Customers under 18 have no login.

## Troubleshooting

| Error                                    | Fix                                                                                 |
| ---------------------------------------- | ----------------------------------------------------------------------------------- |
| `Failed to build 'pydantic-core'` during `pip install` | Your Python isn't the standard python.org build (e.g. it's MSYS2's). Use steps 2–3: a virtual environment made with `py`. |
| `py`, `python` or `uvicorn` "is not recognized" | Activate the virtual environment (`.venv\Scripts\activate`), or run `python -m uvicorn main:app --reload`. If `py` itself is missing, install Python from python.org. |
| `running scripts is disabled on this system` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again. |
| `Can't reach MySQL at 127.0.0.1:3306`    | Start MySQL in the XAMPP Control Panel. If it's already running, check its port there and set `MYSQL_PORT` in `.env` to match (e.g. `3307`). |
| `MySQL rejected the admin login for 'root'` | You've set a root password. Put it in `MYSQL_ROOT_PASSWORD`, and in `MYSQL_PASSWORD` too while `MYSQL_USER` is `root`. |
| `No .env file found`                     | Do step 4.                                                                          |
| `/health/mysql` says "MySQL database unavailable", or a page says "Couldn't load trips" | The API can't reach MySQL. Stop the server, run `python -m app.database.init_db` to see the exact error and fix it as above, then start the server again (it only reads `.env` when it starts). |
| `Note: MYSQL_USER is the admin user 'root'` | Expected with the team default. The app can drop and alter tables when it logs in as root. Use a separate `MYSQL_USER` if you want that blocked. |
| My bookings says "Your bookings aren't available right now" (the server log shows `Unknown column`) | Your database is older than the code you pulled. Run `python -m app.database.migrate` (keeps your data), then refresh. |
| `sql/seed.sql, statement N failed: ...`  | Fix that statement (the error shows it), then run with `--reset`. A failed seed is rolled back, so no partial data is left. |

## API Endpoints

- Interactive API documentation: <http://127.0.0.1:8000/docs>
- Registration page: <http://127.0.0.1:8000/register>
- Login page: <http://127.0.0.1:8000/login> (customers go to `/dashboard`, admins to `/admin/dashboard`)
- `/dashboard`: any signed-in user. `/admin/*` pages and `GET /api/admin/status`: admins only. Visitors who are not signed in are sent to `/login`.
- `GET /logout` or the **Log Out** button: ends the session.
- `GET /auth/me`: returns the signed-in user, without the password hash.
- `GET /health`: confirms the API is running.
- `GET /health/mysql`: confirms the API can reach the database.

### Booking a trip

Members book for their whole travel group. One booking is one stateroom on one
trip, plus any packages chosen for each traveler in the group. The stateroom
price is the trip's nightly price for that kind of room, set by an admin when
the trip was created (`ADH_TRIP_ROOM_PRICE`); the booking copies it into
`STATEROOM_PRICE_PER_NIGHT`. No payment is taken when booking: the booking
appears on `/my-bookings`, where the customer pays all or part of it.

**Where:**

- **Customers** on **Book a cruise** (`/book-cruise`): each voyage shows its
  route map, its starting price and **Book this voyage**. Visitors who aren't
  signed in get **Sign in to book**.
- **Admins** get **Book for a group** on the same page and on **Manage cruise
  trips** (`/admin/cruise-trips`), with a group picker first.

Both open the booking panel (`app/static/trip-booking.js`): choose a free
stateroom (each shows its nightly price on this trip), tick packages for each
traveler, see the running total (nights x room price + each traveler's
packages), and book. `POST /book_trip` saves it and returns the charges.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/book_trip/{trip_id}/options` | Signed in. Free staterooms on the trip's ship with their nightly price on this trip, and every package. Customers also get their own group's travelers. Admins get every travel group, plus that group's travelers with `?group_id=`. |
| `POST` | `/book_trip` | Signed in. JSON body: `trip_id`, `stateroom_id`, optional `packages` as a list of `{customer_id, package_id}`, and for admins `group_id`. Customers always book for their own group. Returns the booking's charges, the same as `GET /booking_payments/{booking_id}`. |

`app/repositories/booking_repository.py` saves a booking in one transaction:

1. The trip exists and hasn't started (`START_DATE` is today or later).
2. The group exists.
3. The stateroom is on that trip's ship, its kind of room has a price on this
   trip, and it isn't booked for the trip yet.
4. Each package is for a traveler in the group and exists.
5. Insert `ADH_BOOKING` (invoice date today, the trip's price for that kind of
   room), then one `ADH_PACKAGE_BOOKED` row per traveler per package.

If any step fails, nothing is saved. If two people book the same room at the
same moment, the database's unique key on (`TRIP_ID`, `STATEROOM_ID`) lets only
one through and the other is asked to pick another room.

### Route maps

Each voyage on Book a cruise has a map of its port stops (`app/static/route-map.js`),
drawn as SVG over Natural Earth coastlines (public domain,
`app/static/geo/land.json`; see `app/static/geo/README.md`).

`ADH_PORT` has an address but no coordinates, so the server looks each port up
on OpenStreetMap's geocoder (Nominatim) the first time it's needed and saves the
answer in `app/data/port_coordinates.json` (`app/services/port_locations.py`).
It follows Nominatim's rules: one lookup per second, an app name in the request,
and results saved. **Commit that file** so teammates don't look the ports up
again. To look every port up in advance (about a second each):

```
python -m app.services.port_locations
```

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/port_locations?port_id=1&port_id=2` | Latitude and longitude of each port, or `null` if it can't be located yet. Ports not saved yet are looked up first. |

### Payments

A booking is an invoice: it can be paid in several parts, and a payment is
accepted only while money is still owed.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/my-bookings` | The page a customer uses: every booking of their group, what is owed, and a Pay form. Admins see all bookings. |
| `POST` | `/my-bookings/pay` | The Pay form on that page. Protected with a CSRF token. |
| `GET` | `/booking_payments/{booking_id}` | What the booking costs, what has been paid, the balance, and every payment made. Customers see their own group's bookings; admins see all. |
| `POST` | `/make_payment` | Pay toward a booking. JSON body: `booking_id`, `payment_amount`, `payment_method`. |
| `GET` | `/api/my-trips` | The signed-in customer's group bookings, for the dashboard's trip list. |
| `GET` | `/api/my-bookings/{booking_id}/edit-options` | Customers: the free staterooms and packages they can switch to on a booking of their group. |
| `PUT` | `/api/my-bookings/{booking_id}` | Customers: change a booking's stateroom and packages (the **Change this trip** button). JSON body: `stateroom_id`, `packages`. Needs the `X-CSRF-Token` header. If the new total is lower than what was paid, the extra is refunded automatically. |

Every row of `ADH_TRANSACTION` has a `TRANSACTION_TYPE`: `PAYMENT` or `REFUND`.
Amounts are never negative; what a customer has paid is payments minus refunds.
An edit that lowers a booking's total below what was paid adds a `REFUND` row
(to the method of the latest payment) in the same transaction as the edit.
Refunds are records only: no money actually moves.

`payment_method` must be one of: Credit Card, Debit Card, Apple Pay, PayPal,
Gift Card, Bank Transfer.

How the amount owed is worked out (one function, `app/repositories/payment_repository.py`):

    nights           = END_DATE - START_DATE of the booking's trip
    stateroom charge = nights x STATEROOM_PRICE_PER_NIGHT
    package charge   = each package a customer on the booking bought,
                       RATE x nights if priced per night ('N'), or RATE once if per trip ('T')
    total due        = stateroom charge + package charge
    balance          = total due - payments already made

Each payment runs in one transaction that locks the booking row with
`SELECT ... FOR UPDATE` before checking the balance, so two people paying at the
same moment cannot both pass the check and overpay. Bookings are always locked
in the same order, and a deadlock (MySQL error 1213) is retried once.

Extras in the database itself (see `docs/database.md`): `ADH_TRANSACTION_HISTORY`
is an audit table filled by triggers whenever a payment is added, changed or
deleted; `ADH_BOOKING_TOTAL_DUE()` is a stored function with the total-due
formula above; `ADH_MAKE_PAYMENT()` is a stored procedure that makes a payment
as one transaction. Try them with `sql/demo_extra_credit.sql`.

To see that for yourself:

    python scripts/demo_concurrent_payments.py

Two threads try to pay the whole balance at the same instant; exactly one
succeeds. It writes real rows, so run `python -m app.database.init_db --reset`
afterwards to put the dummy data back.

### Cruise ships

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/get_cruises` | Returns all ships with `SHIP_ID`, `SHIP_NAME`, and `NO_OF_FLOORS`. |

### Ports

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/current_ports` | Returns all ports ordered by `PORT_ID` in a `ports` list, with `PORT_ID`, `PORT_NAME`, `STREET`, `CITY`, `STATE`, `ZIPCODE`, `COUNTRY`, `NEAREST_AIRPORT`, and `PARKING_CAPACITY`. Returns an empty list when there are no ports. |
| `POST` | `/create_port` | Creates a port and returns its generated `port_id`. JSON body requires `port_name`, `street`, `city`, `country`, and `nearest_airport`; `port_name` cannot be blank. `state`, `zipcode`, and `parking_capacity` are optional. If provided, `state` must be two uppercase letters, `zipcode` a five-digit string, and `parking_capacity` an integer from 0 to 999. |
| `DELETE` | `/delete_port/{port_id}` | Deletes a port by ID. Returns 404 if it does not exist; a port referenced by a trip stop cannot be deleted (409). |

### Port stops

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/current_port_stops` | Returns all port stops in a `port_stops` list, ordered by `TRIP_ID` and `STOP_NO`, with `STOP_NO`, `PSTART_DATE`, `PEND_DATE`, `TRIP_ID`, and `PORT_ID`. Returns an empty list when there are no stops. |
| `POST` | `/create_port_stop` | Creates a stop. JSON body requires `stop_no`, `pstart_date`, `pend_date`, `trip_id`, and `port_id`; the trip and port must exist, and the stop number must be unique within the trip. Dates must have no time zone or fractional seconds, and departure must be on or after arrival. Returns `trip_id` and `stop_no`. |
| `DELETE` | `/delete_port_stop/{trip_id}/{stop_no}` | Deletes the stop identified by its trip ID and stop number. Returns 404 if it does not exist. |

### Trips

| Method | Route | Description |
| --- | --- | --- |
| `POST` | `/create_trip` | Creates a trip. JSON body: `start_date`, `end_date`, `ship_id`, and `room_prices`: a `{sr_type_id, price_per_night}` for **every** stateroom type on the ship (see `/ship_room_types`), no more and no fewer; MySQL generates `trip_id`. Optionally include `port_stops` with `stop_no`, `port_id`, `pstart_date`, and `pend_date`. Trip, room prices and stops are saved in one transaction. Stops must be numbered from 1, within the trip dates, have departure after arrival, and follow the previous stop. Date-times must omit time zones and fractional seconds. |
| `GET` | `/current_trips` | Returns all trips with `TRIP_ID`, `START_DATE`, `END_DATE`, and `SHIP_ID`. |
| `GET` | `/ship_room_types/{ship_id}` | The stateroom types on a ship (`SR_TYPE_ID`, `SR_TYPE_NAME`, `NO_BEDS`, `SIZE`, `BALCONY`, `ROOMS`): what a new trip needs a price for. |
| `GET` | `/available_trips` | Returns trips starting today or later, soonest first, each with `TRIP_ID`, `START_DATE`, `END_DATE`, `NIGHTS`, `SHIP_ID`, `SHIP_NAME`, `FROM_PRICE` (cheapest room per night, or null if unpriced) and `PORT_STOPS` (in order, with port name, city, country, arrival and departure). Returns an empty list when nothing is scheduled. Used by the Book a cruise page. |
| `GET` | `/available_trips/near_me` | Signed-in customers: upcoming voyages whose first port is within 500 miles of their home city (`ADH_CUSTOMER` city, state, country), closest first, each with `TRIP_ID`, `MILES`, `HOME_CITY` and `DEPARTS_FROM`. If none are that close, the 3 closest, with `nearby: false`. Home cities are placed on the map like the ports and saved in `app/data/city_coordinates.json`. Visitors and admins get `home: null`. Used for "Sailing from near you". |
| `DELETE` | `/delete_trip/{trip_id}` | Deletes a trip by ID, along with its port stops and room prices. |


### Admin management

All of these need an admin session (`401` when signed out, `403` for customers)
and are listed in Swagger. Lists are paged 20 per page and filtered and sorted
in SQL. Edits that can change money run in one transaction.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/api/admin/status` | Confirms the caller is an admin. |
| `GET` | `/api/admin/bookings` | Search bookings by customer name, cruise ship or booking number (`Booking 1023`). Filters: `status`, `payment`, `start_from`, `start_to`, `booked_within`; `sort`; `page`. |
| `GET` | `/api/admin/bookings/{booking_id}/edit-options` | The staterooms and packages a booking can be changed to. |
| `PUT` | `/api/admin/bookings/{booking_id}` | Change a booking's stateroom and packages. Returns the new total, paid, balance and any refund made. |
| `DELETE` | `/api/admin/bookings/{booking_id}` | Cancel a booking (removes it and its payments). |
| `GET` | `/api/admin/customers` | Customers, paged, with `name` search (name, email or username). |
| `PUT` | `/api/admin/customers/{customer_id}` | Edit a customer's details. Customers with a login must be 18 or older. |
| `DELETE` | `/api/admin/customers/{customer_id}` | Delete a customer and their login. If they are the only person in their travel group, the group's bookings are removed too. |
| `GET` | `/api/admin/insights` | The numbers behind the Insights charts: bookings per ship, revenue per ship (payments minus refunds), and bookings per month (every month from the first to the last, quiet ones as 0). `ship_month=01..12` and `ship_year=YYYY` limit the two per-ship charts (a month alone means that month in every year; both together mean one month of one year), and `year=YYYY` limits the bookings-per-month chart to that year (January to December); a bad value gets a 422. The per-ship filters and the monthly chart's year are independent. A booking counts in the month its cruise starts. |
| `GET` | `/api/admin/ports` | One page (20) of ports, each with how many trip stops use it. `sort`: `name_asc` (default), `name_desc`, `stops_*`, `parking_*`; `page`. The Manage ports page adds and deletes ports with `POST /create_port` and `DELETE /delete_port/{id}` (below). |
| `GET` | `/api/admin/ships` | One page (20) of ships with floors, rooms by type and trip count, plus the room types a new ship can use. `sort`: `name_asc` (default), `name_desc`, `floors_*`, `rooms_*`, `trips_*`; `page`. |
| `POST` | `/api/admin/ships` | Add a ship and its staterooms in one transaction. JSON body: `ship_name`, `no_of_floors` (1 to 99), `rooms` as a list of `{sr_type_id, count}`. Needs at least one room; names must be unique. Rooms are spread over the ship's four parts. |
| `DELETE` | `/api/admin/ships/{ship_id}` | Remove a ship and its rooms. Refused (409) while the ship has trips. |
| `GET` | `/api/admin/trips` | Search trips, with filters `ship_id`, `start_from`, `end_to`, `trip_id` and sorts by nights, ship name and start date; paged. |
| `PATCH` | `/api/admin/trips/{trip_id}/dates` | Change a trip's dates. A trip that has sailed keeps its start date but its end date can change. |
| `PATCH` | `/api/admin/trips/{trip_id}/stops/{stop_no}` | Change a port stop's dates, including on a trip that has sailed (delays). |
| `DELETE` | `/api/admin/trips/{trip_id}/stops/{stop_no}` | Remove a port stop. |

The create and delete routes for ships, ports, port stops and trips (below) are
admin-only too.

### Record locking

Edits of existing records lock rows inside their MySQL transaction; new records
aren't locked. The locks are released when the save commits (or rolls back).

- **The row being changed: `SELECT ... FOR UPDATE`** (exclusive). A second save
  of the same booking, trip or customer waits until the first has committed, so
  two saves never overlap or half-apply.
- **Rows a save only checks: `LOCK IN SHARE MODE`** (shared). Other transactions
  can still read and share-lock them, but nobody can change them until the save
  commits. For example, a booking edit share-locks the new stateroom and its price,
  the group's members and the packages; a trip date change share-locks the trip's
  bookings (so none is added meanwhile); a customer edit share-locks their login.
- **Ordinary reads never wait** for either kind of lock (InnoDB reads a consistent
  snapshot), so pages keep showing the record while it's being saved.

If two saves ever lock each other out (a deadlock), MySQL cancels one; a booking
edit then says someone else was changing it at the same moment, to try again.
`tests/test_row_locks.py` shows on the real database what each lock blocks.

### Forgot password

Signed-out customers recover an account by email. Admin logins can't use it
(they have no customer email), and the page always gives the same answer, so
it can't be used to find out who has an account.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/forgot-password` | The request page, linked from **Sign in**: username and the email on the account. |
| `POST` | `/forgot-password` | Always answers "If those details match an account, we've sent a link". If they match, a link is emailed. CSRF-protected; at most 5 requests per client per 15 minutes and one link per account per minute. |
| `GET` | `/reset-password?token=...` | The page the emailed link opens. A used, expired or unknown token shows "this link isn't valid". |
| `POST` | `/reset-password` | Saves the new password (same length rules as registration) and sends the user to **Sign in**. |

The link is made of a random 256-bit token that works **once** and expires after
15 minutes. Only its SHA-256 hash is stored (`ADH_PASSWORD_RESET`), and using it
runs in one transaction that locks the token row, so two people using the same
link can't both succeed. The link exists only in the email: it is never shown on
screen or logged. The emails go through the SMTP settings in `.env` (use a
Mailtrap sandbox inbox for the demo); with `SMTP_HOST` blank, no email is sent.
These are form routes, so they are hidden from Swagger.

**Limits on requests.** A reset email is sent every time the details match an
account, so the form could otherwise be used to flood someone's inbox or to try
many username and email pairs. Two limits stop that, and a request over either
limit gets the same "if those details match..." answer as any other:

- **Per client:** `app/core/throttle.py` allows 5 requests per client (by IP
  address) in 15 minutes. The counts are kept in the server's memory, so they
  reset when the server restarts.
- **Per account:** one new link per login per minute, and a new link replaces the
  old one. This is checked in the database (`ADH_PASSWORD_RESET`), so it holds
  even after a restart.

**Where do the emails go?** With the Mailtrap *sandbox* settings, every email is
caught in your Mailtrap inbox (**Email Testing > Inboxes**) and none is delivered
to the real address, so a reset email "arrives" there. Open it in Mailtrap and
click the link. Sending to real inboxes would need a real sending provider.

**Nothing in the Mailtrap inbox?** The page answers the same way whether or not an email
was sent, so the reason is only in the terminal running Uvicorn. Each request logs
one line: `no customer login matches` (wrong username or email),
`already made in the last 60 seconds`, `email sent to m***@example.com`, or
`email ... was NOT sent: <SMTP error>` (for example a wrong Mailtrap login). The
log never contains the link or token.

### My account

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/account` | Page where a signed-in user edits their details (customers) and changes their password (everyone). Signed-out visitors go to `/login`. |
| `POST` | `/account/profile` | The details form. CSRF-protected; same validation as the registration and admin edit forms. Customers only. |
| `POST` | `/account/password` | The change-password form. Needs the current password; the new one must differ and meet the length rules. |

These three are form routes, so they are hidden from Swagger like `/login`.

## Application Pages

| Route | Page |
| --- | --- |
| `/` | Public home page |
| `/book-cruise` | Upcoming voyages with route maps and starting prices. Customers book here for their group; admins book for any group. |
| `/dashboard` | Regular-user dashboard |
| `/my-bookings` | A customer's bookings: pay, change a trip, see payments and refunds |
| `/account` | My account: edit details and change password |
| `/forgot-password`, `/reset-password` | Reset a forgotten password with an emailed link |
| `/admin/dashboard` | Admin dashboard |
| `/admin/insights` | Bookings per month (filter by year or all years), then a By ship section with totals and bookings and revenue per ship (filter by year and/or month) |
| `/admin/ports` | List, sort, add and delete ports (20 per page) |
| `/admin/ships` | Add a cruise ship with its rooms, and remove ships that have no trips |
| `/admin/bookings` | Search, filter, sort, edit and cancel bookings (20 per page) |
| `/admin/customers` | Search, edit and delete customers (20 per page) |
| `/admin/cruise-trips` | Create trips (ship, dates, a nightly price for each room type, port stops), remove them, edit their dates and port stops, and book them for a group. Searchable, filterable and paged. |

Trip, port, and port-stop creation events, trip and port-stop deletions, and
database failures are logged in the
terminal running Uvicorn. The page checks saved stops after a trip is created.
If verification fails or the stops do not match, check the trip ID and database
before trying again to avoid creating a duplicate trip.

## Known Limitations

- **Deadlocks:** every code path locks rows in a consistent order, which keeps
  deadlocks rare. A payment that is still chosen as a deadlock victim (MySQL
  error 1213) is retried once automatically. Booking edits, customer edits and
  deletes, and trip edits are not retried: the save is rolled back, nothing is
  half-saved, and the user sees a "try again" message. This is deliberate, so
  an admin can check why it failed before saving again.
- **Cancelling a booking deletes its payment records.** Deleting a customer who
  is the only person in their travel group cancels the group's bookings the
  same way. Keeping payments and recording a full refund on cancel is not built.
- **No way to add travelers to an existing travel group** in the app. A group's
  members are created at registration (and in the seed data).
- **Deleting the only adult with a login** in a group can leave minors with no
  one able to manage the group's bookings.
- **Editing the end date of a trip that has already sailed** changes the number
  of nights, and so the total of its bookings.
- **Request limits are kept in memory.** The password reset limit per client
  (5 requests in 15 minutes) resets when the server restarts and is not shared
  between several servers. The one-link-per-minute limit per account is stored in
  the database, so it is not affected. The login form has no request limit.
- **Ships and ports cannot be edited** after they are created, only added and
  deleted (and only while no trip uses them).
