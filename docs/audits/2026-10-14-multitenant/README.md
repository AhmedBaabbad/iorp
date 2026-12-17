# أرشيف تاريخي — تقييم تعدد المنظمات 2026-10-14 (النسخة الثانية)

**الحالة:** أرشيف. لا يُحدَّث. لا يُحذف لأنه دليل.

## علاقته بالمرجع
في 2026-10-14 كُتب تقييمان مستقلان للموضوع نفسه، وأُدرجا معًا في `e697270`:

| | المرجع المعتمد | هذا المجلد |
|---|---|---|
| المسار | [docs/architecture/foundation-hardening/](../../architecture/foundation-hardening/) | `docs/audits/2026-10-14-multitenant/` |
| الترقيم | F-01…F-22 مع P0/P1/P2 | F01…F11 بترقيم مختلف |
| الأدلة | أسطر محددة، وأعداد مقيسة (مسارات، جداول، FK)، وقائمة «ما يعمل ولا يُغيَّر» | جدول مختصر بتقييم RLS ومراجع منهجية |

**سبب اختيار المرجع:**
1. التفاصيل والأدلة القابلة للتحقق أكثر.
2. التنفيذ اللاحق تبع صياغته حرفيًا: `PLATFORM_SESSION_MAX_HOURS` (F-02) و`organization_storage_quota_changed` (F-06) و`require_step_up` (F-03) في `38bbec7` و`176af21`.
3. الترقيم F-01… هو المستخدم في المتابعة.

النتائج هنا متطابقة في الجوهر مع المرجع. ما ينفرد به هذا المجلد: سبب إلزامي لكل انتقالات حالة المنظمة (F08 هنا)، وملاحظة تخزين توكن المنصة في localStorage (ضمن F11 هنا). كلاهما لم يُعَد التحقق منه في 2026-12-17؛ مسجلان في مسار الأمن والعمليات: R-SEC-AUD في [RISK_REGISTER](../../architecture/RISK_REGISTER.md).

## محتوى المجلد
- `CONTROLLED_P0_PLAN.md`: الخطة التي وحّدت التقريرين ورتّبت Batch 1–4.
- `BATCH1_REPORT.md` و`BATCH1_5_STABILIZATION_REPORT.md` و`BATCH1_FINGERPRINTS.json`: أدلة Batch 1 و1.5.
- `BATCH1_5_FINAL_CLOSURE_REPORT.md`: نُقل من جذر المستودع في 2026-12-17 (ARCH-AI-002). نتيجته «BLOCKED» كانت صحيحة وقت كتابته. **رُفع الحجب** بالـ commit `e697270` الذي أدرج التقرير نفسه، ثم Batch 2 (`38bbec7`) وBatch 3 (`176af21`) وBatch 4 (`23095a4`، `c60a451`).

الحالة الحالية في [ARCHITECTURE_BASELINE](../../architecture/ARCHITECTURE_BASELINE.md) و[RISK_REGISTER](../../architecture/RISK_REGISTER.md).
