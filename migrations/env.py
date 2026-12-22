from alembic import context
from cesh.storage import engine

with engine().begin() as connection:
    context.configure(connection=connection, transactional_ddl=True)
    connection.exec_driver_sql("BEGIN IMMEDIATE")
    context.run_migrations()
