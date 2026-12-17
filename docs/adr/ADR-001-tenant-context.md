# ADR-001 — سياق المنظمة من الخادم، والعزل في طبقة التطبيق

Status: **Reconstructed** (ARCH-AI-002، 2026-12-17). القرار الأصلي لم يُحفظ في git؛ أُعيد بناؤه من الكود والإشارات في الوثائق. لا يتضمن مبررات تاريخية، فالسياق الأصلي ومن قرّر ومتى غير معروف. يحتاج اعتماد المالك.

**القرار كما يظهر في الكود:** كل طلب مستأجر يبني `TenantContext` من المستخدم المحمَّل من القاعدة، لا من قيمة يرسلها العميل. كل استعلام مقيَّد بـ `organization_id`. الكيانات الفرعية تُعزل عبر الأب. المراجع بين الكيانات يُتحقق من انتمائها للمنظمة نفسها قبل الحفظ.

**الأدلة:**
- `backend/app/dependencies.py:get_current_user`؛ `backend/app/core/tenancy.py` (`TenantContext`، `validate_same_organization`).
- `docs/modules/foundation.md:66`، `production.md:245-253`، `quality.md:336`.
- `tests/test_tenant_isolation.py`؛ `tests/security/test_cross_tenant_sweep.py`؛ `test_tenant_create_update_schemas_do_not_accept_organization_scope`.

**النطاق الحالي:** ما زال ساريًا. RLS خارج القرار (F-16 في [سجل المخاطر](../architecture/RISK_REGISTER.md)).

## Provenance
- `git log --all -- 'docs/adr/*'` لا يظهر إلا `.gitkeep` (`8996be0`، Sprint 1)، ثم ADR-005..008 (`18b06ed`)، ثم ADR-009..010 (`e697270`).
- أقدم إشارة إلى ADR-001 في `8996be0` (2026-06-08)، وإلى ADR-002 في `746ca67` (2026-09-28).
- العنوان مستنتج من طريقة استخدام الرقم في الوثائق.
