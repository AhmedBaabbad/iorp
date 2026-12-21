"""AI-001 spec §11, N-09: the AI migration upgrades and downgrades on PostgreSQL, and its downgrade refuses while the
usage ledger has rows, losing nothing. CI's migrations step runs `alembic upgrade head` only (ci.yml:122), so this
test (RUN_POSTGRES_TESTS, picked up by ci.yml:124) is what proves the downgrade, in a disposable schema."""
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core.db import Base, engine
from app.main import app  # noqa: F401  registers every table

pytestmark = pytest.mark.skipif(os.environ.get("RUN_POSTGRES_TESTS") != "1", reason="Isolated PostgreSQL opt-in")

AI_TABLES = {"ai_organization_settings", "ai_usage_events"}


def _migration():
    spec = importlib.util.spec_from_file_location("ai_migration", Path(__file__).parents[2] / "alembic/versions/f6a1b2q9_ai_governance.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _step(isolated, action):
    with isolated.begin() as connection, Operations.context(MigrationContext.configure(connection)):
        return action(connection)


def _ai_tables(connection):
    return AI_TABLES & set(sa.inspect(connection).get_table_names())


def test_ai_migration_round_trip_and_the_downgrade_keeps_the_usage_log():
    migration = _migration()
    assert (migration.revision, migration.down_revision) == ("f6a1b2q9", "f6a1b2q8")
    schema = "test_ai_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    isolated = sa.create_engine(engine.url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(isolated, tables=[t for t in Base.metadata.sorted_tables if t.name not in AI_TABLES])
        # 1. The upgrade creates both tables, and nothing else.
        before = _step(isolated, lambda c: set(sa.inspect(c).get_table_names()))
        _step(isolated, lambda c: migration.upgrade())
        after = _step(isolated, lambda c: set(sa.inspect(c).get_table_names()))
        assert after - before == AI_TABLES
        # 2. Without rows the downgrade succeeds and drops them.
        _step(isolated, lambda c: migration.downgrade())
        assert _step(isolated, _ai_tables) == set()
        # 3. With a ledger row the downgrade fails explicitly.
        _step(isolated, lambda c: migration.upgrade())
        org, row = uuid4(), uuid4()

        def seed(c):
            c.execute(sa.text("INSERT INTO foundation_organizations(id,name,code,status,timezone,default_locale,created_at,updated_at) "
                              "VALUES (:id,'AI test','AI-MIG','active','UTC','ar',now(),now())"), dict(id=org))
            c.execute(sa.text("INSERT INTO ai_usage_events(id,organization_id,user_id,feature,status,period_key,language,prompt_version,"
                              "contract_version,created_at) VALUES (:id,:org,:user,'production_insights','forbidden','3m','ar',"
                              "'production_insights_v1','1',now())"), dict(id=row, org=org, user=uuid4()))
        _step(isolated, seed)
        with pytest.raises(RuntimeError, match="ai_usage_events holds 1 rows: archive the AI usage log before downgrading"):
            _step(isolated, lambda c: migration.downgrade())
        # 4. After the refusal the tables and the row are exactly as they were.
        assert _step(isolated, _ai_tables) == AI_TABLES
        kept = _step(isolated, lambda c: c.execute(sa.text("SELECT id, status FROM ai_usage_events")).all())
        assert kept == [(row, "forbidden")]
        # The table's checks hold on PostgreSQL: an unknown status is refused.
        with pytest.raises(sa.exc.IntegrityError):
            _step(isolated, lambda c: c.execute(sa.text("UPDATE ai_usage_events SET status='leaked'")))
    finally:
        isolated.dispose()
        with engine.begin() as connection:
            connection.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))
