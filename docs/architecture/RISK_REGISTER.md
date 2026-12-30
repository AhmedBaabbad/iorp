# سجل المخاطر والديون التقنية — المصدر الموحد

**آخر تحديث:** 2026-12-29 (SEC-DEP-003، مراجعة استثناء Pillow) · **المرجع:** `main` عند `690488f`.

**مراجعة أمنية محددة:** 2026-12-29 (SEC-DEP-003، استثناء Pillow فقط)، على أساس `main` عند `690488f`؛ بقية المخاطر لم تُعَد مراجعتها في هذه المهمة.

هذا هو السجل الوحيد للمخاطر والديون التقنية المفتوحة. التقييمات المؤرخة (2026-10-08 و2026-10-14) تبقى أدلة تاريخية؛ عند إغلاق بند أو فتحه يُحدَّث هذا الملف في الـ PR نفسه.

**عائق AI:** «فعلي» يعني أن البند يمنع تنفيذ أول حالة AI بأمان. «ليس الآن» يعني أنه لا يمنعها، مع ذكر الشرط الذي يجعله عائقًا.

## 1. المخاطر المفتوحة

| المعرّف | البند | الدليل | الشدة | عائق AI | الخطوة أو الشرط التالي |
|---|---|---|---|---|---|
| R-ARCH-01 | مخالفات حدود الوحدات: استيرادات نماذج عابرة للوحدات | `dashboard/api/routes_dashboard.py:5-17` (نماذج 5 وحدات)؛ `production/application/execution_service.py:9,16` (نماذج workforce وfoundation). **السبب فجوة تغطية:** `tests/test_module_boundaries.py` (b01–b12) يغطي علاقات محددة فقط (foundation⇄platform، الوحدات التشغيلية⇄platform، masterdata وnotifications عبر core). لا يحوي قاعدة عامة، ولا قاعدة لـ `app/ai` | متوسطة | **لا أثر على AI** إذا قرأ AI عبر `core/interfaces` لا عبر `routes_dashboard` | المطلوب: اختبار حدود خاص بـ `app/ai` ضمن AI-001 (أول قدرة AI؛ انظر [docs/ai/TASKS](../ai/TASKS.md)). **صُمّم:** `test_b13_ai_reads_only_through_core` في [مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §9.1 و[ADR-011](../adr/ADR-011-ai-integration-boundaries.md). إصلاح dashboard وexecution_service مهمة منفصلة |
| R-ARCH-02 | ADR-001..004 مُشار إليها ولم تُحفظ في git | لا ملف في أي فرع (`git log --all -- 'docs/adr/*'`)؛ أُعيد بناؤها في [ADR-001](../adr/ADR-001-tenant-context.md) … [ADR-004](../adr/ADR-004-module-boundaries.md) بحالة Reconstructed | منخفضة | ليس الآن | اعتماد النص المعاد بناؤه أو تعديله |
| R-SEC-07 | مسح العزل الشامل مع الاختبار الحارس يغطي 8 وحدات فقط؛ commercial وproduction وquality وadmin تعتمد اختبارات أقدم بلا حارس | `tests/security/test_cross_tenant_sweep.py:27` (`SWEPT`)؛ شرط N-3 في `foundation-hardening/BATCH1_5_INDEPENDENT_ACCEPTANCE.md` | متوسطة | **فعلي للحالة المرشحة:** يجب إثبات عزل مسارات production التي ستقرأها AI قبل التجربة | توسيع المسح أو إضافة اختبار عزل مخصص لعقد AI. **صُمّم للعقد:** `tests/security/test_ai_isolation.py` مع حارس لمسارات `/api/v1/ai/` ([مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §9.3). توسيع المسح لبقية production يبقى مفتوحًا |
| R-SEC-05 | لا Content-Security-Policy على صفحات الواجهة (جزء F-05) | `frontend/next.config.mjs:28-34` | منخفضة | ليس الآن. يصبح مهمًا إن عرضت الواجهة نصًا مولدًا من نموذج كـ HTML أو Markdown | CSP بوضع Report-Only أولًا |
| R-SEC-10 | قائمة المنظمات في المنصة: N+1 وبلا صفحات (F-10) | `foundation/infrastructure/organization_queries.py:117-119,253-264` | منخفضة الآن | ليس الآن | يصبح مهمًا مع عشرات المنظمات |
| R-SEC-11 | صلاحيات المنصة غير دقيقة: الأرشفة تحت SUSPEND، والحصة واسترداد الجذر تحت UPDATE المتاحة لـ Admin (F-11) | `platform/domain/permissions.py:6-38`؛ `routes_platform_admin.py:125` | متوسطة | ليس الآن | صلاحيات `archive` و`quota` و`root_recovery` لـ Root |
| R-SEC-12 | لا إبلاغ لمدير المنظمة بإجراءات المنصة على منظمته (F-12) | لا استخدام للإشعارات في `app/platform/` | منخفضة | ليس الآن | — |
| R-SEC-13a | ~~استثناء starlette 0.52.1 تجاوز موعد مراجعته (2026-11-15)~~ **مغلق (2026-12-19، SEC-DEP-001، PR #55):** الترقية إلى Starlette 1.11.1 في الـ lockين، وFastAPI 0.143.1 بلا تغيير. CI الكامل نجح على الإصدار الجديد. بقي تنظيف تقني منفصل: CI ما زال يتجاهل المعرّفات الخمسة القديمة | `.github/security-exceptions.md`؛ `backend/requirements.lock` (`starlette==1.11.1`)؛ `backend/pyproject.toml`؛ دمج `7d3a85b` | — | — | تغيير CI منفصل يزيل تجاهل PYSEC-2026-249 و-161 و-248 و-2280 و-2281 من pip-audit |
| R-SEC-13b | ~~استثناء picomatch (GHSA-fc5q-39xc-vjpf) بلغ موعد مراجعته (قبل 2026-12-17)~~ **مغلق (2026-12-19، SEC-DEP-001، PR #55):** GitHub سحب التنبيه في 2026-11-18 (ليس ثغرة)، وnpm audit للإنتاج بلا نتائج. لا تغيير إصدار | `.github/security-exceptions.md`؛ GHSA-fc5q-39xc-vjpf (`withdrawn_at` 2026-11-18)؛ دمج `7d3a85b` | — | — | تغيير CI منفصل يزيل قاعدة picomatch واختباراتها من `.github/scripts/npm_audit_gate.py` |
| R-SEC-13c | استثناء python-jose (CVE-2026-85394) وecdsa (PYSEC-2026-1325). **جُدّد في SEC-DEP-001 (PR #55) إلى 2027-01-18:** لا إصدار مُصلح على PyPI، والتوقيع والتحقق بمفتاح الخادم وبـ HS256 مثبتة (`backend/app/core/security.py:38`، `:109`، `:129-130`) | `.github/security-exceptions.md` | متوسطة | ليس الآن | مراجعة قبل 2027-01-18، أو فورًا عند إصدار مُصلح أو تغيير في معالجة المفاتيح. الخروج: استبدال python-jose بـ PyJWT بمراجعة كود منفصلة |
| R-SEC-13d | استثناء Pillow 13.0.0 (GHSA-rr9w-vmjp-9cg9، أُضيف في SEC-DEP-002، PR #60). **أُعيدت المراجعة في 2026-12-29، SEC-DEP-003:** لا إصدار مُصلح على [PyPI](https://pypi.org/pypi/pillow/json)، والتنبيه لا يذكر إصدارًا مُصلحًا. البحث في مصادر التطبيق لم يجد `ImageMath` أو `_imagingmath` أو `lambda_eval` أو `unsafe_eval`؛ الاستيراد الوحيد لـ Pillow في `backend/app/core/files.py:20`. مسار الرفع (`:109-158`) يفك الصور ويصحح اتجاهها ويغيّر حجمها وألوانها ويعيد ترميزها؛ لم يُوجد مسار إلى العمليات المتأثرة، ولا مراجع إلى ImageMath في الوحدات الأخرى في Pillow 13.0.0 المثبّت. الاستثناء مؤقت والخطر ما زال مفتوحًا | [دليل البحث والمراجعة](../../.github/security-exceptions.md)؛ `.github/workflows/ci.yml` (`--ignore-vuln GHSA-rr9w-vmjp-9cg9`) | منخفضة | ليس الآن | **المراجعة التالية في 2027-01-12**، أو فورًا عند إصدار مُصلح أو إدخال ImageMath. الخروج: ترقية ملفي الـ lock وحذف الاستثناء من CI |
| R-SEC-14 | شعار المنظمة بـ `Cache-Control: public` في مسار مصادَق (F-14) | `platform/api/routes_platform_admin.py:160` | منخفضة | ليس الآن | تغيير إلى `private` |
| R-SEC-17 | تحديد المعدل في ذاكرة العملية؛ لذلك عملية واحدة فقط (F-17) | `core/rate_limit.py:10`؛ `backend/Dockerfile:51-53` | منخفضة الآن | ليس الآن | يصبح عائقًا عند الحاجة لأكثر من عملية |
| R-SEC-20 | `allow_headers=["*"]` في CORS (F-20) | `core/middleware.py:41` | منخفضة | ليس الآن | تضييقها |
| R-OPS-01 | المعالجة الخلفية داخل عملية الويب الواحدة، ولا طابور مهام | `main.py:229-238`؛ `Dockerfile:53`. التفاصيل في [ARCHITECTURE_BASELINE §3.4](ARCHITECTURE_BASELINE.md) | منخفضة الآن | **ليس الآن** لحالة متزامنة قصيرة يطلبها المستخدم | يصبح عائقًا فعليًا إذا: (أ) تجاوز زمن استدعاء AI مهلة الطلب أو الـ proxy، (ب) احتجنا معالجة مجدولة أو دفعية لعدة منظمات، (ج) احتجنا إعادة محاولة مضمونة بعد إعادة التشغيل، (د) أضفنا أكثر من عملية. **لا اختيار لحل الآن** |
| R-OPS-02 | لا مقاييس ولا تتبّع؛ `logging` فقط | لا مكتبة رصد في `app/` | متوسطة | **فعلي لـ AI:** يلزم تسجيل استخدام وتكلفة وزمن لكل استدعاء | جدول أو سجل استخدام داخل وحدة AI، دون منصة رصد جديدة. **صُمّم:** `ai_usage_events` ([مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §6) |
| R-OPS-22 | تخزين الملفات محلي (F-22) | `core/files.py`، `core/storage.py` | منخفضة | ليس الآن | object storage عند تعدد النسخ |
| R-DOC-01 | الوثائق المعيارية متقادمة: `docs/modules/*` و`docs/api/*` و`docs/erd/*` بنمط Sprint 1–7؛ `foundation.md:70` ما زال يقول «RBAC is stored but not enforced» | الملفات المذكورة | منخفضة | ليس الآن | تحديث تدريجي مع كل PR يلمس الوحدة |
| R-DOC-02 | ~~`docs/ai/` و`docs/architecture-assessment/` غير متتبعة في git، والثانية ملفات فارغة~~ **مغلق (2026-12-19، N-01):** `docs/ai/` متتبَّع منذ PR #54، و`docs/architecture-assessment/` حُذف فيه (ملفات فارغة غير متتبَّعة) | `git ls-files docs/ai`؛ PR #54 (`0d57043`) | — | — | لا شيء |
| R-DOC-03 | `IORP_PRODUCTION_DEPLOYMENT_PLAN.md` ما زال في الجذر | الجذر | منخفضة | ليس الآن | نقله إلى `docs/operations/` بقرار مستقل |
| R-DATA-01 | لا سياسة مكتوبة لحماية البيانات الشخصية (PDPL) ولا لمشاركة البيانات مع مزود خارجي | لا وثيقة في `docs/` | عالية لـ AI | **فعلي** قبل إرسال أي بيانات إلى مزود خارجي | قرار المالك (انظر [AI_READINESS](../ai/AI_READINESS.md)). **صُمّمت البوابة في الكود:** رفض الإقلاع بمزوّد غير `fake` دون `IORP_AI_EXTERNAL_DATA_APPROVED` ([مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §10). AI-001 يعمل بالمحوّل `fake` قبل القرار |
| R-AI-01 | إعادة التعرّف والحساسية التجارية: الترقيم البديل (Order 1…n) لا يخفي الهوية كاملًا، والمؤشرات المجمّعة قد تبقى سرًا تجاريًا | [مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §5 و§10 | متوسطة | **فعلي قبل مزوّد حقيقي**، لا قبل AI-001 بالمحوّل `fake` | جزء من قرار سياسة البيانات: هل يُرسل `orders_loss` وأي مؤشرات |
| R-AI-02 | تكلفة استدعاءات تتجاوز السقف، ومنها الطلبات المتزامنة | [مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §6.3، §9.7 | متوسطة | ليس الآن (لا مزوّد حقيقي) | صُمّم سقف شهري صارم: الحجز والتسوية وتسوية الحجز العالق وتصحيح التكلفة كلها تحت قفل سطر المنظمة. التسوية idempotent، والتكلفة الفعلية منفصلة عن الاحترازية. اختبارات تزامن وتداخل على PostgreSQL. الافتراضي صفر؛ القيمة لأحمد |
| R-AI-03 | ادعاءات غير مسنودة في الملخص: رقم مختلق، أو رقم صحيح منسوب إلى مؤشر أو وحدة أو فترة أو أمر آخر، أو اتجاه معكوس، أو استنتاج لا تثبته البيانات | [مواصفة AI-001](../ai/architecture/AI-001-production-insights-spec.md) §8 | عالية لو عُرضت | ليس الآن (صُمّم المنع) | النموذج يعيد ادعاءات مقيّدة يتحقق منها IORP واحدًا واحدًا، والنص من قالب محلي؛ حالات الرفض R01–R09 وعتبة 100% في [خطة التقييم](../ai/evaluations/AI-001-evaluation-plan.md) |
| R-SEC-AUD | إعادة التحقق من بنود تقييم 2026-10-08 (AUD-xx) التي لم يُعَد التحقق منها، ومن بندي النسخة المؤرشفة لتقييم 2026-10-14 (F08: سبب إلزامي لانتقالات حالة المنظمة؛ F11: توكن المنصة في localStorage) | §3 أدناه؛ `docs/audits/2026-10-14-multitenant/README.md` | غير مقدّرة حتى التحقق | ليس الآن | **مسار الأمن والعمليات**، مستقل عن مسار AI. مهمة تحقق بأدلة، تُحدَّث نتيجتها في هذا السجل |

## 2. حالة نتائج MULTITENANT_SECURITY_ASSESSMENT (F-01…F-22)

المرجع: [foundation-hardening/MULTITENANT_SECURITY_ASSESSMENT.md](foundation-hardening/MULTITENANT_SECURITY_ASSESSMENT.md) (2026-10-14).

| البند | الحالة | الدليل |
|---|---|---|
| F-01 MFA للمنصة | **مغلق** | `176af21`؛ `platform/api/routes_mfa.py`؛ `tests/test_platform_mfa.py`؛ `972723e` (اختبارات replay وحدود الفترة) |
| F-02 جلسات المنصة | **مغلق** | `38bbec7`؛ `dependencies.py:162-163`؛ `config.py:34`؛ `security.py:235`؛ `tests/test_platform_sessions_audit.py:49-97` |
| F-03 step-up | **مغلق** | `176af21`؛ `main.py:356-357` (`require_step_up` على مسارات المنظمات والمسؤولين) |
| F-04 توثيق API مكشوف | **مغلق** | `23095a4`؛ `main.py:246-248` |
| F-05 ترويسات الأمان | **مغلق جزئيًا**: nosniff وHSTS وX-Frame-Options وReferrer-Policy وPermissions-Policy موجودة؛ لا CSP على صفحات الواجهة (CSP موجودة على مستندات PDF فقط) | `23095a4`؛ `core/middleware.py:22-28`؛ `frontend/next.config.mjs:28-34`؛ `core/reporting/routes.py:40` |
| F-06 تدقيق ذري وحصة مدقَّقة | **مغلق** | `38bbec7`؛ `routes_platform_admin.py:131-141`؛ اختبارات fault injection في `test_platform_sessions_audit.py:142-220` |
| F-07 تغطية العزل | **مغلق جزئيًا** | `tests/security/test_cross_tenant_sweep.py` و`test_cross_tenant_additional.py`، وبوابة CI `ci.yml:70-71`. الباقي في R-SEC-07 |
| F-08 النسخ والاستعادة | **مغلق** | `50b4fdd` (#2)، `ee313d1` (#4)، `8732097` (#5)، #16؛ CI `ci.yml:74-93`. الأهداف المعلنة RPO 24 ساعة وRTO ساعتان (`docs/operations/BACKUP_OPERATIONS.md:5`). قياس RTO على الإنتاج لم يُتحقق منه في هذه الجولة |
| F-09 CI | **مغلق** | `c60a451`؛ `.github/workflows/ci.yml` |
| F-10 أداء قائمة المنظمات | مفتوح | R-SEC-10 |
| F-11 دقة صلاحيات المنصة | مفتوح | R-SEC-11 |
| F-12 إبلاغ مدير المنظمة | مفتوح | R-SEC-12 |
| F-13 ثغرات الاعتماديات | **مغلق** كآلية (بوابة CI). بقي استثناء python-jose/ecdsa (R-SEC-13c)، واستثناء Pillow المؤقت من PR #60 (R-SEC-13d، أُعيدت مراجعته في SEC-DEP-003). starlette وpicomatch أُغلقا في PR #55 | `69a9f1e` (#3)، `ee62c63`، #19، #55 (`7d3a85b`)، #60؛ R-SEC-13a…d |
| F-14 Cache-Control للشعار | مفتوح | R-SEC-14 |
| F-15 FK مركّبة | مقبول، بلا تغيير (قرار التقييم) | — |
| F-16 RLS | مقبول، مؤجل (قرار التقييم) | — |
| F-17 تحديد المعدل في الذاكرة | مقبول مع عملية واحدة | R-SEC-17 |
| F-18 تفرّد البريد عالميًا | مقبول | — |
| F-19 مفتاح توقيع واحد | مقبول | — |
| F-20 `allow_headers=["*"]` | مفتوح (منخفض) | R-SEC-20 |
| F-21 حالة `provisioning` غير مستخدمة | مقبول، توثيق فقط | — |
| F-22 تخزين محلي | مقبول الآن | R-OPS-22 |

**المجموع:** 8 مغلقة + 2 مغلقة جزئيًا + 5 مفتوحة + 7 مقبولة (F-15…F-19، F-21، F-22) = **22**.

**الحكم المحدَّث:** بوابة P0 في التقييم (F-01…F-09): **7 مغلقة + 2 مغلقة جزئيًا (F-05، F-07)**. لذلك **اعتماد مستأجر ثانٍ مستقل غير مثبت بعد.** لم يُشغَّل اختبار اختراق خارجي.

## 3. تقييم 2026-10-08 (AUD-01…AUD-20)

[docs/audits/2026-10-08/ASSESSMENT.md](../audits/2026-10-08/ASSESSMENT.md). البنود المتداخلة: AUD-05 = F-08 (مغلق)، AUD-06 = F-09 (مغلق)، AUD-07 = F-06 (مغلق)، AUD-13 = F-17 (مقبول)، AUD-14 (أصبح لـ SMTP timeout: `core/email/service.py:30-32`؛ التسليم الموثوق غير متحقق). **باقي البنود لم يُعَد التحقق منها في هذه الجولة.** مسجلة بندًا في مسار الأمن والعمليات: R-SEC-AUD.
