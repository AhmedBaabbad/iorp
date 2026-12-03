"""SAMPLES-002 migration in a disposable PostgreSQL schema: each sample becomes a one-item sample under its own id,
the old hand-chosen decision survives as the item's latest result, and quality checks name the item."""
import importlib.util
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core.db import engine

pytestmark = pytest.mark.skipif(os.environ.get('RUN_POSTGRES_TESTS') != '1', reason='Isolated PostgreSQL opt-in')

OLD_SCHEMA = """
CREATE TYPE sample_status AS ENUM ('requested','in_preparation','delivered','evaluated','cancelled');
CREATE TYPE sampledecision_enum AS ENUM ('accepted','rejected','pending');
CREATE TYPE sample_evaluation_result_status AS ENUM ('accepted','rejected','needs_modification');
CREATE TYPE sample_evaluation_next_action AS ENUM ('proceed_to_quote','revise_sample','close_request','further_review');
CREATE TABLE commercial_samples (
    id uuid PRIMARY KEY, customer_id uuid NOT NULL, sample_code varchar(64) NOT NULL, product_type varchar(120) NOT NULL,
    requested_spec_json json, is_sample_requested boolean NOT NULL, requested_sample_quantity numeric(14,2), unit varchar(32),
    request_date timestamptz NOT NULL, status sample_status NOT NULL, sample_decision sampledecision_enum, notes text,
    created_by_user_id uuid NOT NULL, created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL);
CREATE TABLE commercial_sample_evaluations (
    id uuid PRIMARY KEY, sample_id uuid NOT NULL REFERENCES commercial_samples(id), evaluation_date timestamptz NOT NULL,
    result_status sample_evaluation_result_status NOT NULL, comments text, next_action sample_evaluation_next_action NOT NULL,
    evaluated_by_user_id uuid NOT NULL, created_at timestamptz NOT NULL);
CREATE TABLE quality_checks (id uuid PRIMARY KEY, sample_id uuid);
"""


def at(day):
    return datetime(2026, 11, day, 10, tzinfo=timezone.utc)


def test_samples_become_one_item_samples_and_keep_their_outcome():
    path = Path(__file__).parents[1] / 'alembic/versions/f6a1b2q2_sample_items.py'
    spec = importlib.util.spec_from_file_location('sample_items_migration', path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    schema = 'test_sample_items_' + uuid4().hex
    with engine.begin() as connection:
        connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    isolated = sa.create_engine(engine.url, connect_args={'options': f'-csearch_path={schema}'})
    user = uuid4()
    # name: (status, decision, [evaluation results, oldest first])
    cases = {
        'evaluated_only': ('evaluated', 'pending', ['rejected', 'accepted']),
        'decided_only': ('delivered', 'accepted', []),
        'decision_overrides': ('evaluated', 'rejected', ['accepted']),
        'agreeing': ('evaluated', 'accepted', ['accepted']),
        'cancelled': ('cancelled', 'accepted', []),
        'untouched': ('requested', None, []),
        'needs_change': ('evaluated', 'pending', ['needs_modification']),
    }
    ids = {name: uuid4() for name in cases}
    try:
        with isolated.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            connection.execute(sa.text(OLD_SCHEMA))
            for n, (name, (status, decision, results)) in enumerate(cases.items()):
                connection.execute(sa.text("""INSERT INTO commercial_samples VALUES (:id, :customer, :code, 'sheet', CAST(:spec AS json), true, 2.5,
                    'kg', :at, CAST(:status AS sample_status), CAST(:decision AS sampledecision_enum), NULL, :user, :at, :updated)"""),
                    dict(id=ids[name], customer=uuid4(), code=f'RFS-{n}', spec='{"thickness": 5}', at=at(1), status=status,
                         decision=decision, user=user, updated=at(20)))
                for day, result in enumerate(results, 2):
                    connection.execute(sa.text("""INSERT INTO commercial_sample_evaluations VALUES (:id, :sample, :at,
                        CAST(:result AS sample_evaluation_result_status), NULL, 'further_review', :user, :at)"""),
                        dict(id=uuid4(), sample=ids[name], at=at(day), result=result, user=user))
            connection.execute(sa.text('INSERT INTO quality_checks VALUES (:id, :sample), (:other, NULL)'),
                               dict(id=uuid4(), sample=ids['agreeing'], other=uuid4()))

            migration.upgrade()

            items = {row.sample_id: row for row in connection.execute(sa.text('SELECT * FROM commercial_sample_items'))}
            outcome = {name: items[ids[name]].outcome for name in cases}
            assert outcome == {'evaluated_only': 'accepted', 'decided_only': 'accepted', 'decision_overrides': 'rejected',
                               'agreeing': 'accepted', 'cancelled': 'cancelled', 'untouched': 'pending', 'needs_change': 'needs_modification'}
            final = dict(connection.execute(sa.text('SELECT id, final_outcome FROM commercial_samples')).all())
            assert {name: final[ids[name]] for name in cases} == {
                'evaluated_only': 'accepted', 'decided_only': 'accepted', 'decision_overrides': 'rejected', 'agreeing': 'accepted',
                'cancelled': 'cancelled', 'untouched': 'pending', 'needs_change': 'pending'}
            row = items[ids['untouched']]
            assert (row.id, row.line_no, row.product_type, row.requested_spec_json, float(row.quantity), row.unit) == (
                ids['untouched'], 1, 'sheet', {'thickness': 5}, 2.5, 'kg')
            # Carried-over decisions are evaluations of the item, later than the latest one already there.
            carried = connection.execute(sa.text('SELECT sample_id, evaluation_date, result_status FROM commercial_sample_evaluations '
                                                 'WHERE comments = :c'), dict(c=migration.CARRIED)).all()
            assert {(r.sample_id, r.result_status) for r in carried} == {
                (ids['decided_only'], 'accepted'), (ids['decision_overrides'], 'rejected'), (ids['cancelled'], 'accepted')}
            assert connection.scalar(sa.text('SELECT count(*) FROM commercial_sample_evaluations WHERE sample_item_id <> sample_id')) == 0
            assert connection.scalar(sa.text('SELECT sample_item_id FROM quality_checks WHERE sample_id IS NOT NULL')) == ids['agreeing']
            columns = {c['name'] for c in sa.inspect(connection).get_columns('commercial_samples')}
            assert not columns & {'product_type', 'requested_spec_json', 'requested_sample_quantity', 'unit', 'sample_decision'}

            migration.downgrade()
            back = {r.id: r for r in connection.execute(sa.text('SELECT * FROM commercial_samples'))}
            assert back[ids['untouched']].product_type == 'sheet' and float(back[ids['untouched']].requested_sample_quantity) == 2.5
            assert back[ids['decision_overrides']].sample_decision == 'rejected'
            assert back[ids['cancelled']].sample_decision == 'pending'
            assert not sa.inspect(connection).has_table('commercial_sample_items')
            migration.upgrade()
            assert connection.scalar(sa.text('SELECT count(*) FROM commercial_sample_items')) == len(cases)
    finally:
        isolated.dispose()
        with engine.begin() as connection:
            connection.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))
