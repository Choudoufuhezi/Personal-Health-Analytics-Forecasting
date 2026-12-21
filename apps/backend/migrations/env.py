from alembic import context

from app.db import Dataset, check_identity, engine
from app.schema_v1 import metadata

dataset = Dataset(context.get_x_argument(as_dictionary=True)["dataset"])
with engine(dataset).connect() as connection:
    check_identity(connection, dataset)
    connection.commit()
    context.configure(connection=connection, target_metadata=metadata, include_schemas=True)
    with context.begin_transaction():
        context.run_migrations()
