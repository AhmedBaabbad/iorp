"""Transaction-local field tracking for explicitly declared module mutation boundaries.

Modules register only their own models and wrap only their write methods. The
collector observes ORM changes before each flush, including child writes; it
never observes seed scripts or reads, never commits, and stores diffs, not rows.
"""
from copy import deepcopy
from functools import wraps
from inspect import signature
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import event as sa_event, inspect
from sqlalchemy.orm import Session

from app.core.interfaces.record_history import record_event, diff_fields, safe
from app.core.interfaces.user_directory import directory

_models = {}
IGNORED = {'id', 'organization_id', 'created_at', 'updated_at', 'created_by_user_id', 'updated_by_user_id', 'created_by', 'updated_by', 'version'}


class HistoryTrackingError(RuntimeError):
    pass


def parent_record(db, row, model, key):
    identity = getattr(row, key)
    if identity:
        pending = next((r for r in db.new if isinstance(r, model) and r.id == identity), None)
        return pending if pending is not None else db.get(model, identity)
    for relation in inspect(type(row)).relationships:
        if relation.mapper.class_ is model and not relation.uselist:
            parent = getattr(row, relation.key)
            if parent is not None:
                return parent
            previous = inspect(row).attrs[relation.key].history.deleted
            if previous:
                return previous[0]
    for candidate in set(db.new) | set(db.dirty):
        if isinstance(candidate, model):
            for relation in inspect(model).relationships:
                if relation.uselist and relation.mapper.class_ is type(row) and row in getattr(candidate, relation.key):
                    return candidate
    return None


def register_model(model, entity_type, *, parent=None, name=None, fields=None, field_key=None, line_number=None):
    """parent(row, db) -> owning record; children share their parent's tab."""
    fields = tuple(fields or (c.key for c in inspect(model).columns if c.key not in IGNORED))
    _models[model] = (entity_type, parent, name, fields, field_key, line_number)
    for key in fields:
        inspect(model).get_property(key).active_history = True
        attribute = getattr(model, key)
        if not sa_event.contains(attribute, 'set', _retain_old):
            sa_event.listen(attribute, 'set', _retain_old, active_history=True)


def _retain_old(target, value, oldvalue, initiator):
    # active_history fetches an expired column before assignment; the ORM owns the value.
    pass


def _plain(value):
    from datetime import datetime, timezone
    from decimal import Decimal
    if isinstance(value, (Decimal, float)):
        return format(Decimal(str(value)).normalize(), 'f')
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()
    return safe(deepcopy(value))


def snapshot(row, fields):
    return {f: _plain(getattr(row, f)) for f in fields}


def changes(before, after, fields):
    return diff_fields(before, after, fields)


def created(values, fields):
    return changes({}, {k: v for k, v in values.items() if v not in (None, '', {}, [])}, fields)


def line_changes(old, new, fields):
    return [dict(c, line=no, line_change='added' if no not in old else 'removed' if no not in new else 'changed')
            for no in sorted(set(old) | set(new)) for c in changes(old.get(no, {}), new.get(no, {}), fields)]


def people(db, org, values):
    """Person ids are stable references with an Arabic fallback, localized by the reader."""
    def is_user(key):
        return key.endswith('_user_id') or key in ('user_id', 'assigned_to', 'verified_by')
    ids = [v for k, v in values.items() if is_user(k) and v]
    names = directory().names(db, org, [UUID(str(v)) for v in ids], lang='ar') if ids else {}
    result = {k: {'user_id': str(v), 'name': names.get(UUID(str(v)))} if v and is_user(k) else v for k, v in values.items()}
    if values.get('workforce_member_id'):
        from app.core.interfaces.workforce_directory import directory as workforce
        identity = UUID(str(values['workforce_member_id']))
        member = workforce().batch(db, org, [identity]).get(identity)
        result['workforce_member_id'] = {'workforce_member_id': str(identity), 'name': member.get('name') if member else None}
    return result


@sa_event.listens_for(Session, 'before_flush')
def _collect(db, flush_context, instances):
    context = db.info.get('record_history_write')
    if not context:
        return
    orphans = set()
    for owner in list(db.dirty):
        for relation in inspect(type(owner)).relationships:
            if relation.cascade.delete_orphan:
                orphans.update(inspect(owner).attrs[relation.key].history.deleted)
    for row in set(db.new) | set(db.dirty) | set(db.deleted) | orphans:
        policy = _models.get(type(row))
        if not policy:
            continue
        entity_type, parent, title, fields, field_key, line_number = policy
        state = inspect(row)
        new, deleted = row in db.new, row in db.deleted or row in orphans
        old = {} if new else {f: _plain(state.attrs[f].history.deleted[0] if state.attrs[f].history.deleted else getattr(row, f)) for f in fields}
        after = {} if deleted else snapshot(row, fields)
        owner = parent(row, db) if parent else row
        if owner is None:
            raise HistoryTrackingError('Required history parent unavailable')
        org = getattr(row, 'organization_id', None) or getattr(owner, 'organization_id', None)
        if not org or org != context['tenant'].organization_id:
            continue
        before_people, after_people = people(db, org, old), people(db, org, after)
        found = changes(before_people, after_people, fields)
        if field_key:
            found = [dict(c, field=field_key(row, c['field'])) for c in found]
        if not found:
            continue
        if not getattr(owner, 'id', None):
            owner.id = uuid4()
        if parent:
            found = [dict(c, subject_kind=type(row).__name__) for c in found]
            no = line_number(row, db) if line_number else getattr(row, 'line_no', None) or getattr(row, 'position', None)
            if no is not None:
                found = [dict(c, line=no, line_change='added' if new else 'removed' if deleted else 'changed') for c in found]
            else:
                subject_field = 'workforce_member_id' if hasattr(row, 'workforce_member_id') else 'category' if hasattr(row, 'category') else None
                if subject_field:
                    subject_value = after_people.get(subject_field) or before_people.get(subject_field)
                    found = [dict(c, subject_field=subject_field, subject_value=subject_value,
                                  **({'child_change': 'added'} if new else {'child_change': 'removed'} if deleted else {})) for c in found]
        # A copy, a revision or a correction is the new record's own story; a replacement is the OLD record's step
        # (the roster that was replaced), while the record taking its place is simply created.
        action = 'created' if new and not parent and context['action'] not in ('copied', 'revised', 'corrected') else 'deleted' if deleted and not parent else context['action']
        if action in ('create', 'update', 'delete'):
            action += 'd' if action != 'update' else 'd'
        if action.startswith(('set_', 'add_', 'update_', 'create_', 'delete_', 'link_', 'unlink_')):
            action = context.get('label', 'updated')
        entity_name = title(owner) if title else next((getattr(owner, k) for k in ('name', 'code', 'title', 'full_name', 'shipment_no', 'return_no', 'report_number', 'inspection_code') if getattr(owner, k, None)), None)
        queue = db.info.setdefault('record_history_pending', {})
        key = entity_type, owner.id, action
        pending = queue.setdefault(key, dict(org=org, entity_type=entity_type, identity=owner.id, name=entity_name,
            action=f'{entity_type}.{action}', tenant=context['tenant'], reason=context['reason'], changes={}, lines={}, related=context.get('related')))
        for change in found:
            if change.get('line') is not None:
                number, incoming = change['line'], change.get('line_change')
                prior_kind = pending['lines'].get(number)
                pending['lines'][number] = 'changed' if prior_kind == 'changed' or (prior_kind == 'removed' and incoming == 'added') else incoming
            discriminator = (getattr(row, 'workforce_member_id', None) or getattr(row, 'category', None) or getattr(row, 'id', None)) if parent and change.get('line') is None else None
            field_key = change.get('line'), discriminator, change['field']
            previous = pending['changes'].get(field_key)
            pending['changes'][field_key] = {**change, 'old': previous['old'] if previous else change['old']}


@sa_event.listens_for(Session, 'before_commit')
def _write_pending(db):
    if (not db.info.get('record_history_write') and not db.info.get('record_history_pending')) or db.info.get('record_history_committing'):
        return
    db.flush()
    pending = db.info.pop('record_history_pending', {})
    db.info['record_history_committing'] = True
    try:
        for item in pending.values():
            found = [dict(c, line_change=item['lines'][c['line']]) if c.get('line') in item['lines'] else c
                     for c in item['changes'].values() if c['old'] != c['new']]
            if found:
                record_event(db, item['org'], item['entity_type'], item['identity'], item['name'], item['action'],
                             item['tenant'], found, item['reason'], item.get('related'))
    except Exception:
        db.info['record_history_failed'] = True
        raise
    finally:
        db.info.pop('record_history_committing', None)


@sa_event.listens_for(Session, 'after_rollback')
def _forget_pending(db):
    db.info.pop('record_history_pending', None)
    db.info.pop('record_history_failed', None)


def instrument(service, methods):
    """Declare module mutation boundaries; required history failures roll back the transaction."""
    for method, action in methods.items():
        original = getattr(service, method)
        if getattr(original, '_record_history_boundary', False):
            continue
        sig = signature(original)

        @wraps(original)
        def wrapped(self, *args, __original=original, __sig=sig, __action=action, **kwargs):
            bound = __sig.bind(self, *args, **kwargs).arguments
            tenant = bound.get('tenant') or getattr(self, 'tenant', None) or self.db.info.get('history_tenant')
            if tenant is None:
                org = bound.get('organization_id') or getattr(self, 'org', None) or getattr(self, 'org_id', None)
                tenant = SimpleNamespace(organization_id=org, user_id=bound.get('actor_user_id'))
            data = bound.get('data') or bound.get('payload')
            reason = bound.get('reason') or bound.get('note') or bound.get('evidence') or getattr(data, 'reason', None) or getattr(data, 'decision_notes', None) or getattr(data, 'correction_reason', None)
            prior = self.db.info.get('record_history_write')
            chosen = __action(bound) if callable(__action) else __action
            self.db.info['record_history_write'] = dict(tenant=tenant, action=chosen, reason=reason or (prior or {}).get('reason'),
                related={'source_id': str(bound['spec_id'])} if __action == 'copied' and 'spec_id' in bound else None)
            try:
                result = __original(self, *args, **kwargs)
                self.db.flush()
                if prior is None:
                    _write_pending(self.db)
                return result
            except Exception as exc:
                if prior is None and (isinstance(exc, HistoryTrackingError) or self.db.info.get('record_history_failed') or not self.db.is_active):
                    self.db.rollback()
                raise
            finally:
                if prior is None:
                    self.db.info.pop('record_history_write', None)
                else:
                    self.db.info['record_history_write'] = prior
        wrapped._record_history_boundary = True
        setattr(service, method, wrapped)


def mutation(action='updated'):
    """The same boundary for module-owned route writers with explicit db/tenant arguments."""
    def decorate(fn):
        sig = signature(fn)
        @wraps(fn)
        def wrapped(*args, **kwargs):
            values = sig.bind(*args, **kwargs).arguments
            db, tenant = values['db'], values['tenant']
            prior = db.info.get('record_history_write')
            db.info['record_history_write'] = dict(tenant=tenant, action=action, reason=values.get('reason'))
            try:
                return fn(*args, **kwargs)
            except Exception:
                db.rollback()
                raise
            finally:
                if prior is None:
                    db.info.pop('record_history_write', None)
                else:
                    db.info['record_history_write'] = prior
        return wrapped
    return decorate
