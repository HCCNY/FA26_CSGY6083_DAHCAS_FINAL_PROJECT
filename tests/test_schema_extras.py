"""Static checks on sql/schema.sql for the payment history table, function and
stored procedure. These do not need MySQL: they confirm the file still splits
into the statements the setup script runs, and that the objects are defined."""

from app.database.init_db import SCHEMA_FILE, split_sql


def _statements():
    return split_sql(SCHEMA_FILE.read_text(encoding="utf-8"))


def _find(prefix):
    return [s for s in _statements() if " ".join(s.split()).upper().startswith(prefix)]


def test_history_table_is_defined():
    assert _find("CREATE TABLE ADH_TRANSACTION_HISTORY")


def test_history_triggers_cover_insert_update_delete():
    for name, event in (
        ("ADH_TRANSACTION_HIST_AI", "AFTER INSERT"),
        ("ADH_TRANSACTION_HIST_AU", "AFTER UPDATE"),
        ("ADH_TRANSACTION_HIST_AD", "AFTER DELETE"),
    ):
        found = _find(f"CREATE TRIGGER {name}")
        assert found and event in found[0]


def test_total_due_function_is_defined():
    found = _find("CREATE FUNCTION ADH_BOOKING_TOTAL_DUE")
    assert found and "READS SQL DATA" in found[0]


def test_payment_procedure_locks_the_booking_and_rolls_back():
    found = _find("CREATE PROCEDURE ADH_MAKE_PAYMENT")
    assert found
    body = found[0]
    assert "FOR UPDATE" in body
    assert "ROLLBACK" in body and "COMMIT" in body
