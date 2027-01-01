from alembic import context

from app.database import engine
from app.models import Base
from app.tables import metadata

if context.is_offline_mode():
    context.configure(
        dialect_name="postgresql",
        target_metadata=[Base.metadata, metadata],
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine().connect() as connection:
        context.configure(
            connection=connection, target_metadata=[Base.metadata, metadata]
        )
        with context.begin_transaction():
            context.run_migrations()
