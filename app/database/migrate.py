"""Apply the SQL files in sql/migrations to an existing database, without wiping it.

    python -m app.database.migrate

Use this when the schema gains a column or constraint after your database was
built. A migration that has already been applied is skipped (the "duplicate
column" error is treated as "already done"). A fresh `init_db --reset` builds
the current schema directly, so it doesn't need these.
"""

import sys

from app.database import init_db

# MySQL errors that mean "this change is already in place".
ALREADY_APPLIED_ERRNOS = (1060, 1061, 3822)  # duplicate column, duplicate key, duplicate check


def main() -> int:
    settings = init_db.load_settings()
    files = sorted((init_db.SQL_DIR / "migrations").glob("*.sql"))
    if not files:
        print("No migrations found.")
        return 0

    connection = init_db.connect(settings, as_root=True, database=settings["database"])
    cursor = connection.cursor()
    try:
        for path in files:
            print(f"Applying {path.name}...")
            statements = init_db.split_sql(path.read_text(encoding="utf-8"))
            for number, statement in enumerate(statements, start=1):
                try:
                    cursor.execute(statement)
                except init_db.mysql.connector.Error as exc:
                    if getattr(exc, "errno", None) in ALREADY_APPLIED_ERRNOS:
                        print(f"  statement {number}: already applied, skipping.")
                        continue
                    print(f"  statement {number} failed: {exc}")
                    return 1
            connection.commit()
    finally:
        cursor.close()
        connection.close()
    print("Migrations done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
