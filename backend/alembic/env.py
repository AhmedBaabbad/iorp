import re
from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

from app.core.config import settings
from app.core.db import Base
import app.commercial.infrastructure.models  # noqa: F401
import app.foundation.infrastructure.models  # noqa: F401
import app.foundation.infrastructure.branding_models  # noqa: F401
import app.foundation.infrastructure.delegation_models  # noqa: F401
import app.production.infrastructure.models  # noqa: F401
import app.quality.infrastructure.models  # noqa: F401
import app.shipping.infrastructure.models  # noqa: F401
import app.procurement.infrastructure.models  # noqa: F401
import app.platform.infrastructure.models  # noqa: F401
import app.platform.infrastructure.mfa_models  # noqa: F401
import app.core.security_models  # noqa: F401
import app.workforce.infrastructure.models  # noqa: F401
import app.masterdata.infrastructure.models  # noqa: F401
import app.notifications.infrastructure.models  # noqa: F401
import app.ai.infrastructure.models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


MIGRATION_OWNED = re.compile(r"(^|_)[a-z]\d{1,2}(_|$)|_backup$")


def include_object(obj, name, type_, reflected, compare_to):
    # This migration-owned historical archive deliberately has no live ORM/FKs.
    # Autogenerate must never propose removing preserved legacy associations.
    if type_ == "table" and name == "production_legacy_shift_centers":
        return False
    # Rollback bookkeeping that migrations keep for their own downgrade (e.g. rbac_k9_added_grants,
    # quality_rbac_i6_backup): present in the database, absent from the models on purpose. Never propose dropping them.
    if type_ == "table" and reflected and compare_to is None and MIGRATION_OWNED.search(name):
        return False
    return True

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
