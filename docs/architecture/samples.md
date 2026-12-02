# Samples: items and the final outcome (SAMPLES-002, 2026-12)

A customer may ask, in one request, for the same product in several sizes (5 mm and 12 mm…) and accept some of them
only. A sample therefore holds **items**, and its result is worked out from them.

## Shape

| Record | Holds |
|---|---|
| `commercial_samples` | code, customer, request date, status (prepared and delivered together), notes, **final outcome** |
| `commercial_sample_items` | line number, product, specification, quantity, unit, cancelled at, the earlier item it modifies, **outcome** |
| `commercial_sample_evaluations` | one result for one item (`sample_item_id`), its date, next action and comments |

A sample inspection (`quality_checks.sample_item_id`) and a complaint line (`source_kind = 'sample'`, `source_id`) refer
to an **item**: each item has its own specification.

## Outcomes are never chosen by hand

`app/commercial/domain/sample_outcome.py`:

- **Item:** cancelled (the item or the whole sample) → `cancelled`; modified by a later item → `revised`; otherwise the
  result of its latest evaluation (latest by evaluation date, then by when it was recorded), or `pending`.
- **Sample (final outcome)**, from the items that still count (neither cancelled nor revised):
  1. sample cancelled, or no item left → `cancelled`
  2. an item `pending` or `needs_modification` → `pending`
  3. all `accepted` → `accepted`; all `rejected` → `rejected`
  4. otherwise → `partially_accepted`

Both are recalculated on every write that can change them (evaluation added, corrected or removed; item added,
cancelled or removed; sample cancelled or reopened) and stored, so lists, filters, reports and the dashboard read them
directly. Each change is in the sample's history as old → new.

## Rules

- An evaluation may judge only an item still in play (not cancelled, not revised), of a sample not cancelled.
- The sample becomes `evaluated` once every item that counts has a result, and goes back to `delivered` otherwise.
- A modification of an item is a new item of the same sample naming the item it modifies (`revises_item_id`, an
  earlier line only). Adding an item to a delivered or evaluated sample sends the sample back to `in_preparation`.
- An evaluated item keeps its product and specification. An item can be removed only while nothing refers to it (no
  evaluation, no later item modifying it, no complaint line); otherwise it is cancelled. Cancelling an item needs the
  same permission as cancelling the sample.

## API

- `POST /customers/{id}/samples`, `PATCH /samples/{id}`: `items: [...]` (an item named by `id` is kept, an item
  without `id` is added, an item left out is removed). The older single-item shape (`product_type`,
  `property_values`, `requested_sample_quantity`, `unit`) still works for a single-item sample.
- `POST /samples/{id}/evaluations/batch`: one result per item, saved together. `POST /samples/{id}/evaluations` judges
  one item (`sample_item_id`, optional when one item is still open).
- `GET /samples?outcome=partially_accepted`: filter by final outcome.

## Migration `f6a1b2q2`

Each existing sample became a one-item sample, the item taking the sample's own id (quality checks and complaint
lines that pointed at the sample stay valid). A hand-chosen accepted/rejected decision that the latest evaluation did
not already say was carried over as one more evaluation of the item, so its outcome still follows its latest
evaluation.
