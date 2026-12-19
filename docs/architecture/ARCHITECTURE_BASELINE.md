# خط الأساس المعماري — وثيقة حيّة

**آخر تحقق:** 2026-12-17 · **المرجع:** `main` عند `63ffed3` (PR #53) · **الطريقة:** Delta على [لقطة 2026-10-14](foundation-hardening/CURRENT_ARCHITECTURE_BASELINE.md)، بفحص الكود وسجل git. لم تُشغَّل الاختبارات في هذا التحديث.

> هذه الوثيقة هي المرجع الحالي للمعمارية. لقطة 2026-10-14 تبقى كما هي دليلًا تاريخيًا. المخاطر المفتوحة في [سجل المخاطر](RISK_REGISTER.md)، والقرارات في [docs/adr](../adr/).
>
> التصنيف: **متحقق** (كود أو اختبار أو commit محدد) · **افتراض** (لم يُتحقق منه في هذه الجولة) · **توصية**.

## 1. الصورة العامة

| البند | القيمة الآن | منذ 2026-10-14 | المصدر |
|---|---|---|---|
| النمط | Modular Monolith: FastAPI وSQLAlchemy 2 وAlembic وPostgreSQL 16، وواجهة Next.js 15 | دون تغيير | `backend/pyproject.toml`، `frontend/package.json` |
| الوحدات | 13 حزمة: foundation، platform، commercial، production، quality، procurement، shipping، masterdata، workforce، notifications، dashboard، ai، core | دون تغيير | `backend/app/` |
| واجهات core | 28 ملف عقد في `app/core/interfaces/` | 22 ← 28 | عدّ الملفات |
| المسارات | نحو 513 مزخرف مسار (عدّ ساكن) | 489 (عدّ وقت التشغيل) | الطريقتان مختلفتان، فلا تُقارنان مباشرة |
| الجداول | 128 اسم `__tablename__` فريد (عدّ ساكن) | 100 في الـ metadata | — |
| الترحيلات | 151 ملف Alembic | 130 ← 151 | `backend/alembic/versions/` |
| ملفات اختبار الخلفية | 202 ملف `test_*.py` عند `63ffed3` | — | `backend/tests/`. طريقة العد: الملفات التي يبدأ اسمها بـ `test_` وتنتهي بـ `.py` تحت `backend/tests/` في `git ls-tree -r --name-only 63ffed3` |
| CI | موجود: `.github/workflows/ci.yml` و`ghcr-retention.yml` | لم يكن موجودًا | `c60a451`، `7d9afd8` |
| الإنتاج | يعمل منذ 2026-11-15؛ النشر staging ثم production بصور GHCR | لم يكن منشورًا | `docs/operations/`، `deploy/` |

## 2. ما تغيّر منذ 2026-10-14 (متحقق)

| المجال | الحالة الآن | الدليل |
|---|---|---|
| تثبيت خط الأساس في git (Batch 1.5) | **مُنجز.** التقرير الذي قال BLOCKED أُدرج في commit الدمج نفسه | `e697270` (515 ملفًا) ثم `09f68d6` و`4d2fded` |
| جلسات المنصة والتدقيق الذري (Batch 2) | مُنجز | `38bbec7`؛ `tests/test_platform_sessions_audit.py` |
| MFA (TOTP) وstep-up للمنصة (Batch 3) | مُنجز | `176af21`؛ `app/platform/api/routes_mfa.py`؛ `main.py:356-357` |
| ترويسات الأمان وحجب docs في الإنتاج (Batch 4) | مُنجز، عدا CSP لصفحات الواجهة (R-SEC-05) | `23095a4`؛ `core/middleware.py:22-28`؛ `main.py:246-248`؛ `frontend/next.config.mjs` |
| CI ببوابات أمنية | مُنجز | `ci.yml`: الحدود والتفويض، العزل، MFA والجلسات، النسخ الاحتياطي، ترحيل PostgreSQL، فحص الاعتماديات والأسرار |
| مسح العزل بين المنظمات | مُنجز للوحدات التي كانت بلا تغطية | `tests/security/test_cross_tenant_sweep.py` (procurement وshipping وmasterdata وdelegations وapprovals وnotifications وannouncements وworkforce مع اختبار حارس) |
| النسخ الاحتياطي | مشفّر وخارج الخادم مع تحقق استعادة يومي | `50b4fdd` (PR #2)، و#4 و#5 و#16؛ `deploy/backup/`؛ `docs/operations/BACKUP_OPERATIONS.md` |
| سجل تاريخ السجلات | موحد لكل الوحدات عبر `core/interfaces/record_history.py` | PRs #33–#38؛ `docs/architecture/record-history.md` |

## 3. القدرات الحالية

### 3.1 الحدود المعمارية
| القدرة | الحالة | الدليل |
|---|---|---|
| الوصول بين الوحدات عبر `core/interfaces` (Protocol مع `register_*` في `main.py`) | متحقق | `main.py:105-226` |
| اختبار حدود آلي | **جزئي** | `tests/test_module_boundaries.py` يفحص foundation⇄platform، وعدم استيراد الوحدات التشغيلية لـ platform، وmasterdata وnotifications عبر core فقط. لا يفحص عمومًا استيراد وحدة تشغيلية لنماذج وحدة أخرى |
| استيرادات نماذج عابرة للوحدات | **موجودة** | `dashboard/api/routes_dashboard.py:5-17` يستورد نماذج commercial وfoundation وproduction وquality وworkforce. `production/application/execution_service.py:9,16` يستورد `Organization` و`WorkforceMember`. انظر R-ARCH-01 |
| ملكية الجداول ببادئة لكل وحدة | متحقق (اصطلاح) | `test_b03`/`test_b04` تفرضها على platform وfoundation فقط |

### 3.2 تعدد المنظمات والتفويض
| القدرة | الحالة | الدليل |
|---|---|---|
| قاعدة مشتركة مع `organization_id` في طبقة التطبيق؛ المنظمة من الخادم لا من العميل | متحقق | `app/dependencies.py:get_current_user`؛ `core/tenancy.py`؛ `test_tenant_create_update_schemas_do_not_accept_organization_scope` |
| صلاحية لكل مسار، واختبار 403 حسب فئة المسار | متحقق | `tests/test_all_route_authorization.py:54-90` و`test_route_inventory.py` (بوابة CI): كل مسار يعلن سياسة صلاحية، أو صلاحية منصة، أو يكون في `PUBLIC_OR_SELF` (`:54-57`). اختبار 403 بلا صلاحيات يشمل **المسارات التشغيلية ذات السياسة الثابتة** فقط (`STATIC`، `:26` و`:80-90`)، ومسارات التقارير باختبار خاص (`:60-71`). مسارات `PUBLIC_OR_SELF` والمنصة لا تمر بهذا الاختبار |
| مسح عزل بمنظمتين | متحقق لـ 8 وحدات، مع `test_tenant_isolation.py` و`test_batch1_isolation.py` | انظر R-SEC-07 لما بقي |
| RLS في PostgreSQL | غير مفعّل (قرار F-16) | — |

### 3.3 الهوية والجلسات
| القدرة | الحالة | الدليل |
|---|---|---|
| جلسات المنصة: فحص `sid`، حد مطلق، خمول | متحقق | `dependencies.py:162-163`؛ `config.py:34` (`PLATFORM_SESSION_MAX_HOURS=8`)؛ `security.py:235` |
| MFA للمنصة مع step-up للعمليات الحساسة | متحقق | `routes_mfa.py:87-116`؛ `tests/test_platform_mfa.py`؛ `cli/recover_platform_mfa.py` |
| جلسات المستأجر (SEC-001) | دون تغيير | `tests/foundation/test_session_security.py` |
| مكتبة JWT | `python-jose` مع استثناء أمني مقبول مؤقتًا | `.github/security-exceptions.md` (R-SEC-13c) |

### 3.4 المعالجة الخلفية
| المهمة | آلية التشغيل | الدليل |
|---|---|---|
| البدء التلقائي لأوامر الإنتاج بالتاريخ | `asyncio.create_task` داخل عملية الويب، **opt-in** (`PRODUCTION_AUTO_START_BY_DATE=false` افتراضيًا)، idempotent ويستخدم `skip_locked` | `main.py:229-238`؛ `production/application/order_scheduler.py` |
| النسخ الاحتياطي وتحقق الاستعادة | systemd timers على المضيف، خارج عملية الويب | `deploy/backup/*.timer` |
| البريد | SMTP متزامن داخل الطلب مع timeout | `core/email/service.py:30-32` |
| تقارير PDF | Gotenberg عبر HTTP بمهلة 60 ث، وبناء البيانات بـ `statement_timeout` | `core/reporting/renderers.py:30`؛ `core/reporting/service.py:174-176` |
| عدد العمليات | عملية uvicorn واحدة، لأن تحديد المعدل في ذاكرة العملية | `backend/Dockerfile:51-53` |

لا توجد طابور مهام ولا worker منفصل. متى يصبح ذلك عائقًا: R-OPS-01.

### 3.5 الرصد والتدقيق
| القدرة | الحالة | الدليل |
|---|---|---|
| معرّف الطلب `X-Request-ID` | متحقق | `core/middleware.py` |
| تدقيق المنصة ذري في معاملة واحدة | متحقق | `tests/test_platform_sessions_audit.py:142-220` |
| سجل نشاط المستأجر وسجل الأمان وتاريخ السجلات | متحقق | `core/interfaces/activity_log.py` و`audit_trail.py` و`record_history.py` |
| مقاييس وتتبّع (metrics/tracing) | **غير موجود**؛ `logging` القياسي فقط | لا Prometheus ولا OpenTelemetry في `app/` |

### 3.6 الذكاء الاصطناعي
`backend/app/ai/` هيكل فارغ في git: `__init__.py` و`.gitkeep` في `providers/` و`services/`. لا اعتماديات LLM. التفاصيل في [docs/ai/AI_READINESS.md](../ai/AI_READINESS.md).

## 4. ما يجب ألا يتغير (من لقطة 2026-10-14، ما زال صحيحًا)
- قاعدة مشتركة مع `organization_id`، ونمط الوحدات والواجهات.
- المنظمة تُستخرج من المستخدم في الخادم، والرد على المورد غير الموجود 404 مطابق.
- آلة حالات المنظمة ومنع الحذف.
- فصل هوية المنصة عن المستأجر، ولا انتحال هوية.
