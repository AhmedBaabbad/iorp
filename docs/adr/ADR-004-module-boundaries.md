# ADR-004 — حدود الوحدات: لا استيراد لنماذج وحدة أخرى، ولا FK بين الوحدات

Status: **Reconstructed** (ARCH-AI-002، 2026-12-17). القرار الأصلي لم يُحفظ في git؛ أُعيد بناؤه من الكود والإشارات في الوثائق. لا يتضمن مبررات تاريخية، فالسياق الأصلي ومن قرّر ومتى غير معروف. يحتاج اعتماد المالك.

**القرار كما يظهر في الكود:** الوحدة لا تستورد نماذج وحدة أخرى. المراجع بين الوحدات معرّفات UUID بلا FK، والقراءة عبر `app/core/interfaces/*` (Protocol مع `register_*` في `main.py`). كل وحدة الكاتب الوحيد لجداولها ذات البادئة.

**الأدلة:** `docs/modules/production.md:255-260`، `quality.md:346`، `docs/erd/sprint-3.md:190`، `sprint-4.md:24,141`؛ `docs/adr/ADR-005-master-data.md:21`؛ `backend/tests/test_module_boundaries.py`.

**الاستثناءات الموثقة:** `created_by_user_id` له FK إلى `foundation_users` على مستوى القاعدة فقط (`production.md:259`).

**انحراف قائم (متحقق في 2026-12-17):** `dashboard/api/routes_dashboard.py` و`production/application/execution_service.py` يستوردان نماذج وحدات أخرى. اختبار الحدود لا يفرض القاعدة عمومًا. السجل: R-ARCH-01.

## Provenance
- `git log --all -- 'docs/adr/*'` لا يظهر إلا `.gitkeep` (`8996be0`، Sprint 1)، ثم ADR-005..008 (`18b06ed`)، ثم ADR-009..010 (`e697270`).
- أقدم إشارة إلى ADR-001 في `8996be0` (2026-06-08)، وإلى ADR-002 في `746ca67` (2026-09-28).
- العنوان مستنتج من طريقة استخدام الرقم في الوثائق.
