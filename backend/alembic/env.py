from alembic import context
from app import models  # noqa: F401  (registers the tables)
from app.db import Base, engine


def run() -> None:
    if context.is_offline_mode():
        context.configure(url=str(engine.url), target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
        return
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run()
