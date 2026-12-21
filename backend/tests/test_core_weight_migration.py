from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory


def test_core_weight_migration_is_on_the_single_head_line_and_preserves_existing_rows():
    root = Path(__file__).parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    heads = scripts.get_heads()
    assert len(heads) == 1 and "f6a1b2q8" in {r.revision for r in scripts.walk_revisions(base="base", head=heads[0])}
    revision = scripts.get_revision("f6a1b2q8")
    assert revision.down_revision == "f6a1b2q7"
    engine = sa.create_engine("sqlite://")
    columns = {"masterdata_settings": "default_core_weight_kg", "production_order_items": "core_weight_kg"}
    with engine.begin() as connection:
        for table in columns:
            connection.execute(sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
            connection.execute(sa.text(f"INSERT INTO {table} (id) VALUES (1)"))
        with Operations.context(MigrationContext.configure(connection)):
            revision.module.upgrade()
            for table, column in columns.items():
                added = next(c for c in sa.inspect(connection).get_columns(table) if c["name"] == column)
                assert added["nullable"] and added["type"].precision == 10 and added["type"].scale == 4
                assert connection.execute(sa.text(f"SELECT id, {column} FROM {table}")).one() == (1, None)
            revision.module.downgrade()
        for table in columns:
            assert [column["name"] for column in sa.inspect(connection).get_columns(table)] == ["id"]
            assert connection.execute(sa.text(f"SELECT id FROM {table}")).scalar_one() == 1
