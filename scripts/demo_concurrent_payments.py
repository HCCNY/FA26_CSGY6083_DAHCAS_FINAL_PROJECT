"""Show what row locking does: two people paying the same booking at once.

Run it from the project root with the virtual environment active:

    python scripts/demo_concurrent_payments.py            # picks a booking that still owes
    python scripts/demo_concurrent_payments.py 1002       # or name one yourself

Both threads try to pay the whole outstanding balance at the same moment. Only
one can succeed, because the first one to reach SELECT ... FOR UPDATE holds the
booking row until it commits; the second waits there and then sees the new
balance. Without the lock both would read the old balance and the booking would
end up overpaid.

It writes real rows into ADH_TRANSACTION. To put the database back as it was,
run: python -m app.database.init_db --reset
"""

import sys
import threading
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from app.database.session import db_cursor  # noqa: E402
from app.repositories.payment_repository import (  # noqa: E402
    BookingNotFoundError,
    PaymentRejectedError,
    add_payment,
    get_booking_payments,
)


def find_booking_with_a_balance() -> int | None:
    """The booking that still owes the most, using the same total-due rule."""
    with db_cursor() as cursor:
        cursor.execute("SELECT BOOKING_ID FROM ADH_BOOKING ORDER BY BOOKING_ID", ())
        booking_ids = [int(row[0]) for row in cursor.fetchall()]

    still_owing = [
        (get_booking_payments(booking_id).balance, booking_id)
        for booking_id in booking_ids
    ]
    still_owing = [pair for pair in still_owing if pair[0] > Decimal("0.00")]
    return max(still_owing)[1] if still_owing else None


def attempt(name: str, booking_id: int, amount: Decimal, start: threading.Barrier, results: dict):
    """One shopper trying to pay. The barrier makes both start at the same instant."""
    start.wait()
    try:
        after = add_payment(booking_id=booking_id, amount=amount, method="Credit Card")
        results[name] = f"PAID {amount}. Balance is now {after.balance}."
    except PaymentRejectedError as exc:
        results[name] = f"REFUSED: {exc}"
    except Exception as exc:  # noqa: BLE001 - a demo should show whatever happened
        results[name] = f"ERROR: {type(exc).__name__}: {exc}"


def main() -> int:
    if len(sys.argv) > 1:
        booking_id = int(sys.argv[1])
    else:
        found = find_booking_with_a_balance()
        if found is None:
            print("Every booking is already paid in full.")
            print("Run: python -m app.database.init_db --reset")
            return 1
        booking_id = found

    try:
        before = get_booking_payments(booking_id)
    except BookingNotFoundError as exc:
        print(exc)
        return 1

    print(f"Booking {booking_id}")
    print(f"  {before.nights} nights, stateroom {before.stateroom_charge}, "
          f"packages {before.package_charge}")
    print(f"  total due {before.total_due}, paid so far {before.total_paid}, "
          f"balance {before.balance}")

    if before.balance <= Decimal("0.00"):
        print("\nThis booking is already paid in full, so there is nothing to race for.")
        print("Run: python -m app.database.init_db --reset")
        return 1

    amount = before.balance
    print(f"\nTwo threads will each try to pay the full balance of {amount} at once.\n")

    results: dict[str, str] = {}
    start = threading.Barrier(2)
    threads = [
        threading.Thread(target=attempt, args=(name, booking_id, amount, start, results))
        for name in ("Shopper A", "Shopper B")
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for name in ("Shopper A", "Shopper B"):
        print(f"  {name}: {results[name]}")

    after = get_booking_payments(booking_id)
    print(f"\nAfter both: paid {after.total_paid} of {after.total_due}, "
          f"balance {after.balance}")
    paid_twice = after.total_paid > after.total_due
    print("OVERPAID - the lock did not work!" if paid_twice
          else "Exactly one payment went through, as it should.")
    return 1 if paid_twice else 0


if __name__ == "__main__":
    raise SystemExit(main())
