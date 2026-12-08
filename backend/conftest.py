import os
import tempfile

test_backend = os.environ.get("TEST_DB_BACKEND", "sqlite")

# Must run before db.py is imported.
if test_backend == "sqlite":
    os.environ["DATABASE_URL"] = (
        "sqlite:///"
        + os.path.join(tempfile.mkdtemp(), "test.db")
    )

elif test_backend == "postgresql":
    os.environ["DATABASE_URL"] = (
        "postgresql+psycopg://"
        "stocksapp_test:local_test_password"
        "@127.0.0.1:5433/stocksapp_pytest"
    )

else:
    raise RuntimeError(
        f"Unsupported test database: {test_backend}"
    )
def pytest_sessionstart(session):
    if test_backend != "postgresql":
        return

    from db import engine, Base
    from sqlalchemy import text

    with engine.begin() as conn:
        database = conn.execute(
            text("SELECT current_database()")
        ).scalar_one()

        if (
            database != "stocksapp_pytest"
            or engine.url.host != "127.0.0.1"
            or engine.url.port != 5433
        ):
            raise RuntimeError(
                "Unsafe database for test cleanup."
            )

        tables = ", ".join(
            f'public."{table.name}"'
            for table in Base.metadata.sorted_tables
        )

        conn.execute(
            text(f"TRUNCATE TABLE {tables} RESTART IDENTITY")
        )

    print("\nPostgreSQL test database cleaned successfully.")