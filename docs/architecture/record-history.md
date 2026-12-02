# Unified record history

`core/interfaces/record_history.py` is the strict write and visibility contract.
Each module registers its entity types, read permissions and organization/row
visibility rule. The foundation reader never imports business-module models.
Unknown, absent, foreign and unauthorized entities return the same 404.

`record_event` uses the existing strict activity provider within the mutation's
transaction. It never commits independently; failure rolls back the mutation.
Actor names come through `core/interfaces/user_directory`. Automatic events have
a null actor and their trigger in `related`.

Version-1 details:

```json
{
  "schema_version": 1,
  "changes": [
    {"field": "target_spec_json.color", "old": "blue", "new": "red"},
    {"field": "target_spec_json.thickness", "old": {"min": 0.7, "max": 0.75}, "new": {"min": 0.8, "max": 0.85}}
  ],
  "reason": "Correct specifications",
  "related": {"production_order_id": "<uuid>", "production_order_number": "PO-2026-000001"}
}
```

Decimals become strings, dates ISO strings, enums canonical codes. Each
specification key has a separate change; ranges remain `{min,max}`. Sensitive
password/token/secret/credential/recovery/authorization keys and change field
names are omitted recursively. Callers explicitly select business fields and
must never pass credentials in entity names or reasons.

## Reading, pagination and archives

`GET /record-history/{entity_type}/{entity_id}` uses ADR-006's page envelope,
default 50/max 100, newest first with ID as a deterministic tie breaker. Migration
`f6a1b2p9` adds its supporting index to the existing activity table.

`activity_archive` is a monthly export/download receipt, **not a database of
archived events**. CSV bytes are generated on request, returned and not retained.
Cleanup now preserves version-1 events and legacy events with an entity ID of a
registered history type. They remain in `foundation_activity_log`, are included
in exports, and the same organization-scoped query reads them after archival.
Completed months are excluded from repeated reminders/purges. Other activity
retains its previous retention policy. No new history/archive table is needed.

Events physically deleted before this change cannot be reconstructed from the
download receipt; previously downloaded CSV files are not imported. This is a
documented retention exception required to keep history queryable.

`RecordHistory` translates events, fields, template properties and enum values,
and formats specification ranges with `formatSpecValue`. Production orders keep
the previous `OrderStatusTimeline` in a collapsed "Previous status timeline"
section of the History tab, preserving older rows without duplicating them in
the main unified view. Existing status-history tables are not removed.

## Demand rework and immutable allocation sources

The organization mutex serializes edits, allocations, returns and status changes.
Header editing stays locked after the first allocation. Items may be edited in
draft/ready/partially-planned, or in planned when a free item exists. ACTIVE
allocations lock every item field (`DEMAND_ITEM_ALLOCATED`). Released history
permits editing, never deletion. Adding items is allowed in
draft/ready/partially-planned and synchronizes demand status. Existing sales-order
source restrictions and product/specification/unit validation remain.

Allocations copy `target_spec_json_snapshot`, `product_type_snapshot`, and the
existing immutable `unit`. Backfill uses demand items for active rows; released
rows prefer their linked order line and order product, otherwise the demand item.
Existing unit snapshots are retained. Only counts are logged. Downgrade removes
the two snapshot columns and history index; it does not modify source data.

The response additionally groups returned quantities by their allocation units;
the UI uses these exact decimal totals. Historical kilograms must never become
rolls just because a returned item now uses another unit. The older scalar total
remains in the API for compatibility, without interpreting it as one unit.

Return is blocked by rows in `production_result_entries`,
`production_waste_records`, `quality_checks`, `quality_defects`,
`quality_rejections`, or `quality_certificates`. Quality provides evidence through
`core/interfaces/order_line_evidence`; no cross-module model imports.
`production_allocations` is the other table with this exact item-ID column; its
rows represent planning provenance, not production. Runs and downtime reference
the order rather than an item and retain their order-level cancellation rules.
`LAST_ACTIVE_ALLOCATION` and `ORDER_ALLOCATION_LOCKED` are unchanged.

Actual results/quality also prevent line rebuilding on a released order; existing
lines are adjusted so returning an untouched sibling cannot erase another line's
execution history.

## Commercial (PR2)

`commercial/application/record_history.py` registers `customer`, `quote`,
`sample` and `sales_order`. Visibility is the record page's own RBAC-002 owner
filter (`visibility.visible_owner`): an "own" reader cannot read the history of
another sales owner's customer or of its quotations, samples and orders.

| Record | Events |
|---|---|
| `customer` | `customer.created/updated/owner_reassigned`, `customer.contact_added/updated`, `customer.site_added/updated`, `interaction.created/updated/deleted`, `followup.created/updated/completed/reopened/cancelled/reassigned/deleted`, and `quote.deleted`, `sample.deleted`, `sales_order.deleted` |
| `quote` | `quote.created/updated`, `quote.issued/accepted/rejected/expired/revised` (status and revision old→new, with the reason) |
| `sales_order` | `sales_order.created/updated` (`related.quote_number` when made from a quotation), `sales_order.confirmed/revised/cancelled` |
| `sample` | `sample.created/updated`, `sample.evaluation_added/updated/deleted` (with the sample status the evaluation changed) |

Child records (contacts, sites, interactions, follow-ups, evaluations) are
written under their parent with `related.subject_kind/subject_id/subject_name`,
so one tab shows them and a deleted child stays visible. A deleted quotation,
sample or draft order is written under its customer for the same reason.

Document lines are compared by line number. Each line change carries `line` and
`line_change` (`added`, `removed`, `changed`); specification keys are split as
above. People are stored by name (`sales_owner`, `assigned_user`, `contact`) and
linked records by number (`quote`, `sample`), never by id. Decimals are
normalized (`1000.000` and `1000` are one value), so re-reading a stored value
is not a change, and an edit that changes nothing writes nothing.

`core/contact_records.save` takes an optional `on_saved(before, row)` hook that
runs inside its transaction, before its commit.

Complaints keep their existing decision history (`commercial_complaint_events`,
COMPLAINTS-001). It already records every step with its actor, reason and named
facts, so it is not duplicated here. Quotations and sales orders also keep the
`commercial_status_history` timeline ("سجل الحالة"), which holds the steps
taken before this change.

Earlier `interaction.*` and `followup.*` activity rows were written with entity
types `interaction`/`followup`. They stay in the activity log but are not shown
in the customer's tab. Earlier `customer.*` rows have no version-1 details: the
tab shows their event without a change table.

The frontend `RecordHistory` is shared:
- shared words come from `common.recordHistory`;
- module words come from `<namespace>.events|fields|subjects`. The default is `production.recordHistory` for `production_*` records and `commercial.recordHistory` for the others.

Enumerations are worded by record (or child record) and field. Tabs marked
`lazy` build the history only while open, so it is read again on each visit.

## PR3: remaining modules and bilingual people

Each module owns `application/record_history_rest.py`. These policies extend the
same reader; there is no business-model import in foundation or in the core.
Unless explicitly noted below, visibility is existence in the current tenant,
exactly like the corresponding detail service, including inactive records.

| Module | Entity type | Read permission | Visibility / history entry point |
|---|---|---|---|
| Shipping | `shipment` | `shipping:shipments:read` | Tenant; shipment History tab, header/lines/weights and all delivery steps |
| Shipping | `shipment_return` | `shipping:returns:read` | Tenant; return History tab, creation/approval/rejection/receipt/cancellation |
| Shipping | `shipping_carrier`, `shipping_driver`, `shipping_vehicle` | `shipping:directory:read` | Tenant; history dialog from the transport directory row |
| Quality | `quality_specification`, `quality_test_parameter` | `quality:specifications:read` | Tenant; specification History tab and test-parameter row history dialog |
| Quality | `quality_check` | `quality:quality_checks:read` | Tenant; check History tab, including measurement plans/readings and incoming-lot decisions |
| Quality | `quality_defect` | `quality:quality_defects:read` | Tenant; defect row history dialog |
| Quality | `quality_rejection` | `quality:rejections:read` | Tenant; rejection History tab, including decision/execution |
| Quality | `ncr` | `quality:ncr_reports:read` | Tenant; NCR History tab, report/item edits and lifecycle steps |
| Quality | `ncr_action` | `quality:ncr_actions:read` | Tenant; corrective-action row history dialog, including completion/cancellation |
| Quality | `quality_certificate` | `quality:certificates:read` | Tenant; certificate History tab, creation/edit/issue/revoke/replacement |
| Procurement | `supplier` | `procurement:suppliers:read` | Tenant; supplier History tab, including standing/approval changes |
| Procurement | `material` | `procurement:materials:read` | Tenant; material row history dialog |
| Procurement | `purchase_order` | `procurement:purchase_orders:read` | Tenant; PO History tab, lines and approval/send/close/cancel |
| Procurement | `goods_receipt` | `procurement:receipts:read` | Tenant; receipt History tab, lines and receipt/cancellation |
| Masterdata | `masterdata_product` | `masterdata:products:read` | Tenant; product screen History tab, including template properties/options |
| Masterdata | `masterdata_list_item` | `masterdata:lists:read` | Tenant; reference-list row history dialog |
| Masterdata | `masterdata_settings` | `masterdata:settings:read` | Entity id must equal current organization id; settings History tab |
| Production | `production_downtime` | `production:downtime_events:read` | Tenant; downtime History tab, including closure/deletion |
| Production | `production_waste` | `production:waste_records:read` | Tenant; waste History tab, including category lines/deletion |
| Production | `production_result` | `production:results:read` | Tenant; result-entry history dialog, including corrections |
| Production | `work_center` | `production:work_centers:read` | Tenant; work-center History tab |
| Production | `shift` | `production:shifts:read` | Tenant; shift History tab |
| Production | `shift_roster` | `production:shift_rosters:read` | Tenant; selected roster History tab, members/replacements/closure |
| Production | `production_run` | `production:runs:read` | Tenant; selected run History tab, members/participations/transitions |
| Workforce | `workforce_member` | `workforce:members:read` | Tenant; member History tab, including user link/unlink |
| Commercial | `complaint` | `commercial:complaints:read` | The same customer-owner scope as `ComplaintService.query`; item/property field edits only |

Complaint decisions continue to use `commercial_complaint_events`. That history
already records assignments, investigations, reasons and state steps. Its item
update event only counted rows, so PR3 supplements **item/property field diffs**
without duplicating the decisions. The complaint screen retains decision history.

### Transaction boundary and net changes

The shared `core/interfaces/record_history_tracking` helper is activated only by
the explicitly listed module write methods (and the transport directory writer).
It observes column histories before ORM flushes and buffers normalized field
changes in the caller's session. It accounts for deleted-orphan children and
replacement lines. Before commit, changes for the same record/line/field are
folded to their original old and final new value: replacing equal lines writes
nothing. The strict writer then runs in the **same transaction**, before commit.
No row snapshot is stored. A writer failure propagates to the outer mutation
boundary, which rolls back business rows and history together. Buffers are cleared
on rollback. Seed scripts and read-only calls do not activate this mechanism.

Existing business status/decision tables remain. Best-effort activity hooks inside
these boundaries no longer duplicate the strict events. Parent details carry
child line changes. Reference records with no independent detail route expose
history in a dialog; no new navigation is needed.

### Bilingual tenant users

Migration `f6a1b2q0` follows `f6a1b2p9` and adds nullable
`foundation_users.full_name_en VARCHAR(255)`. It leaves existing Arabic names
untouched. Downgrade removes only the new column. Workforce members' own names
and platform operator accounts remain single-name records.

`foundation/application/user_names.display_name` owns the fallback rule. The
`X-IORP-Language: ar|en` header sets a request-local context variable; missing or
unknown values select Arabic. The directory's `names` and `search_users` honor
that language, search both names, and remain tenant-scoped. Report generation
temporarily uses the **document's** `params.lang`, then restores request context.
Mail greetings use the recipient's preferred locale.

User responses retain Arabic `full_name`, add `full_name_en` and resolved
`display_name`. Both names are trimmed and required for creation or any name
save; locale-only changes do not force a name edit. The root's Arabic identity
remains protected, but its English name can be completed. Admin name maintenance
does not reopen administrator editing of another user's email/phone.

Actor text stays an Arabic fallback. The history/activity readers resolve actor
ids live and use the text when the user no longer exists. New person changes
store `{user_id, name}` with an Arabic fallback; the history reader localizes
these objects in one batch, without modifying stored history. Old string values
still render. A language switch already reloads the active application screens,
so their API data and names are fetched in the new language automatically.

## One list per record, and brief additions (2026-12)

**One "السجل" list.** Some records kept their own step history before this history existed:
- shipments and returns (`shipping_shipment_events`);
- purchase orders, receipts and suppliers (`procurement_events`);
- quality checks, certificates, rejections and NCRs (`quality_status_history`);
- quotations and sales orders (`commercial_status_history`);
- production orders (`production_order_status_history`).

These step tables are still written and still feed the reports. Their screens no longer show a second status list beside
"السجل". Each module registers `register_earlier_steps(entity_type, provider)`. The read route lists:
1. this history's entries, newest first;
2. then the record's own steps **older than its first entry here** (5 s margin, the same transaction), as `action:
   "earlier"` with an i18n `label`, optional `values`, `actor_label` (an automatic trigger), reason and from/to status.

A step is therefore shown once:
- from its own table before the record's history began;
- from this history since then.

Pagination spans both sources. Complaint decisions keep their own list: this history records only complaint item edits.

**Additions are brief.**
- Creating a record, or adding a child (`*.created`, `*_added`), is recorded with who and when only (`changes: []`).
- An added line or child inside an edit is one marker: `{line, line_change: "added", field: "", old: null, new: null}`,
  or `child_change: "added"` with its subject.
- Only edits carry old → new.
- The reader applies the same rule to entries written before this change.

**Order items completed.** An active allocation of an open order can be confirmed complete:
- `POST /production/allocations/{id}/complete`, permission `production:production_orders:manage_items`;
- it sets `completed_at` / `completed_by_user_id` (migration `f6a1b2q1`) and stays active, so quantities and sums are
  unchanged;
- it is final: not completed twice, not returned to planning, quantity not changed (`ALLOCATION_COMPLETED`);
- it writes `production_allocation.completed` to the order's and the demand's history;
- the order screen asks for confirmation and lists it under "البنود المكتملة" with a green check.

