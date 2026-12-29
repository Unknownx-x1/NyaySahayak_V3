import os
from logging.config import fileConfig

from sqlalchemy import create_engine, pool

from alembic import context

config = context.config
if config.config_file_name: fileConfig(config.config_file_name)
url = os.getenv("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
def run_migrations_online():
    eng = create_engine(url, poolclass=pool.NullPool)
    with eng.connect() as conn:
        context.configure(connection=conn)
        with context.begin_transaction(): context.run_migrations()
run_migrations_online()
