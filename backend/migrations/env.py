from alembic import context

from backend.app import models  # noqa: F401  (registers the tables)
from backend.app.database import Base, get_engine


def run() -> None:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          render_as_batch=connection.dialect.name == "sqlite", compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported: set TS_DATABASE_URL.")
run()
