# مواصفة AI-001 — AI Production Insights

**الحالة:** Implemented كتصميم في ARCH-AI-003 (2026-12-19). يحتاج مراجعة Codex ثم ChatGPT ثم اعتماد أحمد. لا كود في هذه المهمة.
**القرار المعماري:** [ADR-011](../../adr/ADR-011-ai-integration-boundaries.md). **التقييم:** [AI-001-evaluation-plan](../evaluations/AI-001-evaluation-plan.md). **الخلفية:** [AI_READINESS](../AI_READINESS.md).
**التصنيف:** **متحقق** = مأخوذ من الكود بمسار وسطر. **قرار تصميم** = يقترحه هذا الملف ويعتمده أحمد. **مفتوح** = ينتظر قرارًا.

المواصفة مستقلة عن المزوّد: لا تذكر مزوّدًا ولا نموذجًا ولا مكتبة، ولا تضيف اعتمادية.

---

## 1. النطاق
**المستخدم:** مدير الإنتاج أو مدير المصنع، داخل منظمته، بصلاحياته الحالية.
**الاحتياج:** ملخص مكتوب، عربي أو إنجليزي، لما حدث في فترة: الإنتاج، والفقد بالوزن، والتوقفات، وحالة الأوامر، مع أبرز الأوامر من حيث الفقد.
**التدفق للمستخدم:** في لوح الإنتاج يختار الفترة ثم يضغط «توليد ملخص». تظهر مسودة بعلامة واضحة «مسودة مولّدة آليًا»، وفيها روابط للأوامر المذكورة. لا يُحفظ الملخص.

**خارج النطاق في AI-001:** الكتابة في أي سجل؛ التلخيص المجدول أو لعدة منظمات؛ المحادثة والأسئلة الحرة؛ الملاحظات النصية؛ وحدات غير production؛ اختيار مزوّد؛ أي طابور.

## 2. التدفق التقني (طلب واحد متزامن)
1. `POST /api/v1/ai/production-insights` بجسم `{period, language}`.
2. التحقق بالترتيب، ويتوقف عند أول رفض (§7):
   1. `IORP_AI_ENABLED`؛
   2. صلاحية `ai:production_insights:generate`، وواحدة على الأقل من قراءات اللوح الأربع؛
   3. تفعيل المنظمة؛
   4. سقف التكلفة الشهري للمنظمة.
3. `production_insights().snapshot(db, tenant.organization_id, period, can)`: العقد يعيد اللقطة المسموحة وجدول الربط (§3، §5). المنظمة من `TenantContext`، و`can` من صلاحيات المستخدم.
4. `app/ai` يبني الحمل من اللقطة فقط، ويحسب بصمة SHA-256 له.
5. المحوّل `ModelProvider.generate(prompt_version, language, payload)` بمهلة `IORP_AI_TIMEOUT_SECONDS` (قرار تصميم: 20). لا إعادة محاولة.
6. **فحص مطابقة الأرقام والمراجع** (§8). إن فشل لا يُعرض شيء.
7. إعادة الربط: كل «Order n» في النص يُستبدل داخل IORP برقم الأمر ورابطه من جدول الربط.
8. يُكتب سطر في سجل الاستخدام (§6) في كل الحالات، ومنها الرفض والفشل.
9. الاستجابة (§4.3).

## 3. العقد `core/interfaces/production_insights.py`
**قرار تصميم.** Protocol تملكه production وتسجّله في `main.py`، على نمط `workforce_directory.py`:

```python
class ProductionInsightsSource(Protocol):
    def snapshot(self, db, organization_id, period: Period, can) -> InsightsResult: ...

def register_production_insights(provider: ProductionInsightsSource) -> None: ...
def production_insights() -> ProductionInsightsSource: ...   # RuntimeError إن لم تُسجَّل
```

`Period` من `app/core/dashboard.py:15` (`1w` و`1m` و`3m` و`6m` و`ytd` و`1y`)، والنافذة بالدالة `window()` نفسها (`:49`)، فيطابق الملخص اللوح.

`InsightsResult` كائنان منفصلان:
- `snapshot: ProductionInsightsSnapshot`: **الشيء الوحيد الذي يُرسل.**
- `refs: dict[str, OrderRef]`: جدول الربط. **لا يُرسل ولا يُحفظ.**

### 3.1 قائمة السماح: حقول `ProductionInsightsSnapshot`
كل الكائنات `@dataclass(frozen=True)`، وحقولها أرقام `Decimal` أو `int` أو `date` أو قيم من مجموعة ثابتة. **لا حقل `str` حرّ.**

| الحقل | النوع | المصدر (متحقق) | الصلاحية | لماذا مسموح |
|---|---|---|---|---|
| `contract_version` | ثابت `"1"` | — | — | للتتبع |
| `period` | `{key, start, end, previous_start}` | `core/dashboard.py:49` | — | تواريخ الفترة، لا سجل فردي |
| `unit` | رمز من مفاتيح `core/units.py:UNITS` | `dashboard_service.py:82-88` | `results:read` | رمز ثابت. إن لم يكن من المفاتيح يُحذف قسم الإنتاج كله |
| `cards.produced` | `{value, previous}` | `dashboard_service.py:102` | `results:read` | مجمّع |
| `cards.downtime_hours` | `{value, previous}` | `:130-131` | `downtime_events:read` | مجمّع |
| `cards.completed_orders` | `{value, previous}` | `:150` | `production_orders:read` | عدد |
| `cards.on_time_pct` | `{value, previous}` | `:155-156` | `production_orders:read` | نسبة مجمّعة |
| `cards.active_orders`، `cards.on_hold_orders` | `int` | `:161-162` | `production_orders:read` | عدد |
| `cards.waiting_demands` | `int` | `:180` | `demands:read` | عدد |
| `series.produced` | `[(date, value)]` | `:107` | `results:read` | مجمّع يومي (أسبوعي فوق 92 يومًا) |
| `downtime_by_category` | `[(DowntimeCategory, hours)]` | `:133`؛ القيم الثابتة في `models.py:308-309` | `downtime_events:read` | فئة من مجموعة ثابتة |
| `orders_by_status` | `[(ProductionOrderStatus, int)]` | `:163` | `production_orders:read` | حالة من مجموعة ثابتة |
| `attention_counts` | `{open_downtime, overdue_orders, waiting_demands}` | استعلام عدّ جديد (انظر الملاحظة) | كل عدد بصلاحية قسمه | أعداد فقط |
| `loss` | §3.3 | `production/domain/weight_loss_rules.py` | `results:read` | نسب ووزن مجمّع |
| `orders_loss` | `[OrderLoss]`، بحد أقصى 20 | §3.3 | `results:read` | نسب لكل أمر بترقيم بديل |

**ملاحظة (متحقق):** `attention_total` في اللوح يُحسب بعد قص القائمة إلى `ATTENTION_LIMIT = 10` (`dashboard_service.py:38`، `:64-66`). لذلك الأعداد لكل نوع يحسبها العقد بـ `COUNT` مستقل، ولا تُشتق من القائمة.

**قسم بلا صلاحية:** يكون `None`، لا صفرًا. هكذا يميّز النموذج «لا صلاحية» من «لا بيانات».

### 3.2 الممنوع، ولماذا (متحقق)
| الممنوع | أين يظهر اليوم |
|---|---|
| UUID لأي سجل | `Attention.id` (`dashboard_service.py:139`، `:172`، `:182`) |
| أرقام الأوامر والطلبات | `label=number` (`:172`، `:182`)؛ `ResultOverviewRow.number` (`result_schemas.py`) |
| الروابط `href` | كل البطاقات والتنبيهات |
| أسماء مراكز العمل | `output_by_center` (`:110`)؛ تنبيهات `:139` و`:172` |
| نوع المنتج `product_type` | `top_products` (`:112-113`)؛ `String(120)` حر (`models.py:179`) |
| رمز السبب `reason_code` | `scrap_by_reason` (`:111`)؛ `String(64)` غير مقيّد (`models.py:646`) |
| الملاحظات وأسباب التصحيح | السجلات التفصيلية؛ `correction_reason` |
| أسماء الأشخاص | قسم فريق التشغيل في تقرير الأمر (`production/reporting/definitions.py`) |

فلا تدخل العقد الأقسامُ الثلاثة `output_by_center` و`scrap_by_reason` و`top_products`. **مفتوح:** إدخال `scrap_by_reason` لاحقًا إن تحوّل `reason_code` إلى مجموعة ثابتة.

### 3.3 المقياس المعتمد للفقد
**متحقق:** في المصدر ثلاث نسب مختلفة:

| النسبة | التعريف | المصدر |
|---|---|---|
| `total_loss_pct` | (هالك النتائج + الهدر التشغيلي) ÷ الوزن المخطط، بالكيلوغرام | `weight_loss_rules.py:102-103`، `:111` |
| `waste_pct` | الهدر التشغيلي (سجلات الهدر) ÷ الوزن المخطط | `weight_loss_rules.py:111` |
| `scrap_rate` | هالك النتائج ÷ (الجيد + الهالك)، بوحدة اللوح | `dashboard_service.py:104-106` |

**قرار تصميم:**
1. **المقياس الأساسي:** `total_loss_pct` بالوزن الصافي، لأنه يشمل الهالك والهدر معًا ويقسم على المخطط.
2. **مكوّن ثانوي:** `waste_pct`، ويُسمّى في الـ prompt «الهدر التشغيلي»، لا «الهالك».
3. **`scrap_rate` لا يدخل عقد AI-001.** وجود نسبتين بتعريفين مختلفين تحت كلمة «هالك» يدعو إلى مقارنة خاطئة. **مفتوح:** إعادة النظر بعد التجربة.

**`loss` (مجمّع الفترة):**
- `orders_count`: الأوامر التي أصبحت `completed` داخل الفترة، من سجل الحالة كما في `dashboard_service.py:144-150`.
- `orders_with_weights`: منها ما `weight_loss_missing` فيه false.
- `planned_kg`، `total_loss_kg`، `waste_kg`: مجموعها على الأوامر ذات الأوزان الكاملة فقط.
- `total_loss_pct`، `waste_pct`: مرجّحة بالوزن، أي المجموع ÷ المخطط. ليست متوسط النسب.
- `orders_missing_weights` = `orders_count - orders_with_weights`. يجب أن يذكره الملخص إن كان أكبر من صفر.
- الحساب بقواعد `summarize_weight_loss` نفسها، فالوزن المجهول لا يصير صفرًا.

**`OrderLoss`:**
- الحقول: `ref` («Order n»)، و`total_loss_pct`، و`waste_pct`، و`exceeds_planned_weight` (منطقي).
- بلا تاريخ ولا حالة ولا منتج ولا مركز.
- الترتيب: `total_loss_pct` تنازليًا، ثم ترتيب عشوائي للتعادل يُولَّد لكل طلب.
- الحد: 20 أمرًا (قرار تصميم). يُذكر العدد الكلي في `loss.orders_count`.

### 3.4 قواعد العقد
1. يستقبل المنظمة معاملًا، ويقيّد كل استعلام بـ `organization_id`. لا يقرأ منظمة من الطلب.
2. يبني كل قسم بشرط `can(...)` نفسه الذي يحكم القسم في `dashboard_service.py:56-63`.
3. يعيد أنواعًا بسيطة فقط. لا نماذج ORM ولا مخططات Pydantic من production.
4. لا يُغيّر شيئًا: قراءة فقط، بلا `commit`.
5. أي حقل جديد في اللقطة يحتاج تعديل هذا الملف واختبار الحقول (§9.2) معًا، وقرار أحمد.

## 4. وحدة `app/ai`
### 4.1 البنية (قرار تصميم)
```
app/ai/
  domain/permissions.py        رموز ai:* (نقية) وتسمياتها AR/EN
  domain/numbers.py            فحص مطابقة الأرقام والمراجع (نقي)
  application/insights.py      تنسيق التدفق §2
  application/prompts/production_insights_v1.py   نص الـ prompt بإصدار (كود، لا وثيقة)
  providers/base.py            ModelProvider (Protocol)
  providers/fake.py            محوّل حتمي للاختبار والتقييم
  infrastructure/models.py     ai_organization_settings، ai_usage_events
  api/routes.py                المسارات §4.3
```
`app/ai/services/` الفارغ يُحذف، أو يُستبدل بـ `application/`.

### 4.2 المحوّل
```python
class ModelProvider(Protocol):
    name: str
    def generate(self, *, prompt_version: str, language: Literal["ar", "en"], payload: dict, timeout_s: float) -> ProviderResult: ...
# ProviderResult: text, model, input_tokens, output_tokens, cost_estimate
```
- `fake` يولّد نصًا من الحمل بقالب ثابت، فأرقامه مطابقة دائمًا.
- لاختبار الفشل: `fake` يقبل وضعًا يُدخل رقمًا غير موجود، أو يتجاوز المهلة، أو يرمي خطأ.

### 4.3 المسارات
| المسار | الصلاحية | الوصف |
|---|---|---|
| `POST /api/v1/ai/production-insights` | `ai:production_insights:generate` + واحدة على الأقل من `production:production_orders:read` و`results:read` و`downtime_events:read` و`demands:read` | يولّد مسودة |
| `GET /api/v1/ai/settings` | `ai:settings:manage` | حالة تفعيل المنظمة وسقفها |
| `PUT /api/v1/ai/settings` | `ai:settings:manage` | تفعيل أو تعطيل، وتعديل السقف، بسبب إلزامي |
| `GET /api/v1/ai/usage` | `ai:usage:view` | سجل استخدام المنظمة، بصفحات |

**استجابة التوليد (200):**
```json
{"status": "draft", "language": "ar", "period": {...},
 "text": "...نص بعد إعادة الربط...",
 "references": [{"ref": "Order 1", "order_number": "PO-...", "href": "/production-orders/<id>"}],
 "coverage": {"sections": ["results", "downtime"], "orders_missing_weights": 2},
 "prompt_version": "production_insights_v1", "contract_version": "1", "generated_at": "..."}
```
تُعرض `references` للمستخدم نفسه، داخل منظمته، وهو يملك `results:read`. لا تخرج إلى المزوّد.

**أخطاء:** رمز ثابت مع رسالة AR/EN من ملفات اللغة:
- `ai_disabled` (404): المفتاح العام أو تفعيل المنظمة.
- `forbidden` (403).
- `ai_cost_cap_reached` (429).
- `ai_provider_timeout` (504).
- `ai_provider_error` (502).
- `ai_output_rejected` (422): فشل فحص المطابقة.

لا يظهر نص المزوّد ولا تفاصيل الخطأ الداخلي للمستخدم.

## 5. الترقيم البديل وإعادة الربط
- **قرار تصميم:** يُبنى `refs` داخل `snapshot()` في production: `{"Order 1": OrderRef(id, number), ...}` بالترتيب في §3.3.
- **عمره عمر الطلب:** يبقى في الذاكرة فقط، ولا يُكتب في القاعدة ولا السجل ولا الـ log.
- **إعادة الربط:** بعد نجاح الفحص يستبدل `app/ai` كل `Order n` الموجود في `refs` برقم الأمر، ويضيف الرابط إلى `references`. «Order n» غير موجود في `refs` يُسقط الملخص (§8).
- **الترقيم لا يُشتق** من رقم الأمر أو معرّفه أو ترتيب إنشائه.
- **حدّه (توضيح معتمد):** الترقيم البديل لا يعني إخفاء الهوية الكامل. من يعرف المنظمة قد يستنتج الأمر من نسبته. لذلك يبقى قرار إرسال `orders_loss` جزءًا من سياسة البيانات (§10).

## 6. سجل الاستخدام والتكلفة
**`ai_usage_events` (قرار تصميم)، سطر لكل محاولة، ومنها المرفوضة:**

| الحقل | النوع | ملاحظة |
|---|---|---|
| `id` | UUID | |
| `organization_id` | UUID، FK للمنظمة | من `TenantContext` |
| `user_id` | UUID | المستخدم الطالب |
| `feature` | `production_insights` | قيمة ثابتة، تسمح بقدرات لاحقة |
| `status` | `succeeded` / `rejected_output` / `provider_error` / `timeout` / `blocked_disabled` / `blocked_cap` | |
| `error_code` | قيمة ثابتة أو null | لا رسالة المزوّد |
| `period_key`، `language` | قيم ثابتة | |
| `prompt_version`، `contract_version` | نص قصير ثابت من الكود | |
| `provider`، `model` | نص قصير | من المحوّل، لا من المستخدم |
| `sections` | قائمة قيم ثابتة | الأقسام التي دخلت الحمل |
| `orders_sent` | int | عدد عناصر `orders_loss` |
| `payload_sha256` | 64 حرفًا | بصمة الحمل، لإثبات ما أُرسل دون حفظه |
| `input_tokens`، `output_tokens` | int أو null | |
| `cost_estimate` | Numeric(12,6) | بعملة واحدة يحددها الإعداد `IORP_AI_COST_CURRENCY` |
| `latency_ms` | int | |
| `numbers_check` | `passed` / `failed` / `skipped` | |
| `created_at` | timestamptz | |

**لا يُحفظ:** الحمل، ونص الـ prompt بعد التعبئة، ونص المخرج، وجدول الربط. ولا تُكتب في `logging` أيضًا. اختبار §9.6 يتحقق من ذلك.

**السقف:**
- `ai_organization_settings.monthly_cost_cap`، والافتراضي من `IORP_AI_DEFAULT_MONTHLY_CAP`.
- قبل الاستدعاء: إن بلغ مجموع `cost_estimate` للمنظمة في الشهر الجاري السقف، يُرفض الطلب بـ `blocked_cap` ولا يُستدعى المزوّد.
- **مفتوح:** قيمة السقف لأحمد.

**الاحتفاظ (مفتوح):** يُقترح 13 شهرًا ثم حذف آلي، وهو قرار ضمن سياسة البيانات.

## 7. الصلاحيات والتفعيل
### 7.1 رموز `ai:*` في `app/ai/domain/permissions.py`
على نمط `notifications/domain/permissions.py`:

| الرمز | EN | AR |
|---|---|---|
| `ai:production_insights:generate` | Generate production insights | توليد ملخص الإنتاج |
| `ai:settings:manage` | Manage AI settings | إدارة إعدادات الذكاء الاصطناعي |
| `ai:usage:view` | View AI usage | عرض استخدام الذكاء الاصطناعي |

- **لا رمز `ai:*` ينتهي بـ `:read`.** متحقق: `_BUSINESS_READS` في `foundation/domain/system_roles.py:28` يجمع كل رمز ينتهي بـ `:read` تلقائيًا لدور المشاهد. اختبار §9.4 يمنع ذلك.
- **الأدوار:** لا يدخل أي رمز `ai:*` في الأدوار المولّدة. مدير المنظمة يملك كل شيء أصلًا، ويمنحها لدور آخر من شاشة الأدوار.
- يُضاف `AI_PERMISSIONS` إلى `foundation/domain/permission_catalog.py` كما أُضيف `NOTIFICATION_PERMISSIONS` (`:228`، `:264`).

### 7.2 التفعيل لكل منظمة
**`ai_organization_settings`:**
- الحقول: `organization_id` (فريد)، `enabled` (افتراضيًا false)، `monthly_cost_cap`، `changed_by`، `changed_at`، `change_reason` (إلزامي).
- غياب السطر يعني معطّلًا.
- كل تغيير يُسجَّل عبر `core/interfaces/activity_log.py`.

**إعدادات عامة في `core/config.py`، بلا اعتماديات:**

| الإعداد | الافتراضي | الأثر |
|---|---|---|
| `IORP_AI_ENABLED` | false | يطفئ كل مسارات التوليد |
| `IORP_AI_PROVIDER` | `fake` | اسم المحوّل |
| `IORP_AI_EXTERNAL_DATA_APPROVED` | false | §10 |
| `IORP_AI_TIMEOUT_SECONDS` | 20 | مهلة المحوّل |
| `IORP_AI_DEFAULT_MONTHLY_CAP` | 0 | صفر يعني لا استدعاء حتى يُضبط سقف |
| `IORP_AI_COST_CURRENCY` | — | عملة التقدير |

**حد المعدل:** 10 طلبات توليد لكل مستخدم في الساعة (قرار تصميم)، بالمحدد القائم في الذاكرة (`core/rate_limit.py`). يكفي مع عملية واحدة (R-SEC-17).

## 8. فحص مطابقة الأرقام والمراجع (`ai/domain/numbers.py`)
1. **الاستخراج:** كل رقم في النص بالأرقام الغربية أو العربية الهندية (٠–٩)، وبفاصل عشري `.` أو `٫`، وبفاصل آلاف `,` أو `٬`، ومعه علامة % إن وجدت.
2. **المطابقة:** كل رقم يجب أن يساوي قيمة في الحمل بعد تقريبها إلى دقة الرقم المكتوب: عدد صحيح، أو منزلة عشرية، أو منزلتان.
3. **المستثنى:**
   - n داخل «Order n»، ويُفحص وجوده في `refs`؛
   - مكوّنات التواريخ إن طابقت تاريخًا في الحمل.
4. **لا اشتقاق في v1:** لا فروق ولا نسب تغيّر يحسبها النموذج. إن احتاج الملخص فرقًا يضعه العقد في الحمل رقمًا جاهزًا (**مفتوح:** إضافة `change_pct` لكل بطاقة).
5. **النتيجة:** أي رقم أو مرجع غير مطابق يعني رفض الملخص كاملًا بـ `ai_output_rejected` و`numbers_check=failed`. لا يُصحَّح ولا يُعرض جزئيًا.
6. **العرض:** يُعرض النص نصًا عاديًا، لا HTML ولا Markdown منفّذ. لذلك لا يتوقف AI-001 على CSP (R-SEC-05).

## 9. الاختبارات الإلزامية
### 9.1 الحدود: `tests/test_module_boundaries.py`
```python
def test_b13_ai_reads_only_through_core():
    allowed = ("app.ai", "app.core", "app.dependencies")
    own = {i for i in _imports(APP_ROOT / "ai") if i.startswith("app.")}
    assert own and all(i.startswith(allowed) for i in own), own - ...
    for module in ("commercial", "production", "quality", "shipping", "procurement", "workforce",
                   "masterdata", "notifications", "platform", "dashboard", "core"):
        assert not {i for i in _imports(APP_ROOT / module) if i.startswith("app.ai")}, module
    assert {i for i in _imports(APP_ROOT / "foundation") if i.startswith("app.ai")} <= {"app.ai.domain", "app.ai.domain.permissions"}
    tables = _model_tables(importlib.import_module("app.ai.infrastructure.models"))
    assert tables and all(t.startswith("ai_") for t in tables)
```
- ويُضاف `ProductionInsightsSource` إلى قائمة `test_b08_core_interfaces_are_protocols`.
- **اختبار يجب أن يفشل:** ملف مؤقت في `app/ai` يستورد `app.production.infrastructure.models` يُسقط b13. يُثبَت ذلك مرة في الـ PR بـ commit تجريبي، أو بـ `monkeypatch` لـ `_imports`.

### 9.2 العقد: `tests/production/test_production_insights_contract.py`
1. **الحقول:** مجموعة أسماء الحقول في اللقطة (تكرارًا في كل الكائنات المتداخلة) تساوي `ALLOWED_FIELDS` مكتوبة حرفيًا في الاختبار. أي حقل جديد يُسقطه.
2. **الأنواع:** كل قيمة نصية في اللقطة إما رمز وحدة من `UNITS`، أو قيمة من `DowntimeCategory` أو `ProductionOrderStatus`، أو مفتاح فترة، أو `^Order \d+$`، أو `"1"`. وإلا يفشل.
3. **الكناري:** بيانات اصطناعية يُكتب فيها نص فريد `CANARY-<uuid>` في: اسم مركز العمل، و`product_type`، و`reason_code`، والملاحظات، و`correction_reason`، ورقم الأمر، ورقم الطلب. يتحقق الاختبار أن الكناري ومعرّفات السجلات لا تظهر في `json.dumps(snapshot)`. ويتحقق أيضًا أنها تظهر في `refs`، فالربط يعمل.
4. **المقياس:** لأوامر بأوزان معروفة يطابق `loss.total_loss_pct` القيمة المرجّحة المحسوبة يدويًا. وأمر بلا وزن يرفع `orders_missing_weights` ولا يدخل المجموع.
5. **الأعداد:** 12 توقفًا مفتوحًا تعطي `attention_counts.open_downtime == 12`، لا 10.
6. **قراءة فقط:** عدد الصفوف قبل `snapshot()` وبعده متساوٍ، ولا `commit`.

### 9.3 العزل: `tests/security/test_ai_isolation.py`
يستخدم مثبّت المنظمتين `isolated_tenants` (`tests/test_tenant_isolation.py`). مكانه في `tests/security/` يُدخله خطوة «tenant isolation» في CI (`ci.yml:70-71`) دون تعديل CI.
1. المنظمة B فيها بيانات بكناري وأرقام مميزة (مثل وزن 777.77). المنظمة A تولّد ملخصًا بالمحوّل `fake` الذي يحفظ آخر حمل. لا يظهر في الحمل كناري B ولا أرقامها ولا معرّفاتها.
2. `refs` لـ A لا تحوي أوامر B.
3. سطر الاستخدام بمنظمة A فقط. و`GET /ai/usage` من A لا يُظهر أي سطر لـ B.
4. تفعيل B لا يفعّل A، والعكس. و`PUT /ai/settings` من A لا يمس سطر B.
5. محاولة تمرير `organization_id` في الجسم أو الاستعلام تُتجاهل أو تُرفض، ولا تغيّر المنظمة.
6. **حارس:** يجد كل مسار يبدأ بـ `/api/v1/ai/`. إن أُضيف مسار جديد بمعامل معرّف دون تغطيته هنا يفشل الاختبار، على نمط `SWEPT` في `test_cross_tenant_sweep.py:27`.

### 9.4 الصلاحيات: `tests/ai/test_ai_permissions.py`
- `test_all_route_authorization.py` يغطي المسارات الجديدة تلقائيًا، لأن لها سياسات ثابتة.
- وفوقه:
  1. بلا `generate`: 403.
  2. مع `generate` وبلا أي من القراءات الأربع: 403.
  3. مع `generate` و`downtime_events:read` فقط: الحمل فيه `downtime_*` فقط، وبقية الأقسام `None`، و`orders_loss` فارغ.
  4. مع `generate` و`results:read` فقط: لا أقسام الأوامر والتوقفات.
  5. لا رمز `ai:*` ينتهي بـ `:read`، ولا رمز `ai:*` في أي دور مولّد غير مدير المنظمة (`system_roles.py`).
  6. `settings` و`usage` بلا صلاحيتهما: 403.

### 9.5 البوابات: `tests/ai/test_ai_gates.py`
في كل حالة رفض يتحقق الاختبار أن المحوّل لم يُستدعَ، وأن سطر الاستخدام كُتب بالحالة الصحيحة:
1. `IORP_AI_ENABLED=false`: 404 `ai_disabled`.
2. المنظمة غير مفعّلة: 404 `ai_disabled`.
3. السقف بالغ: 429 `blocked_cap`.
4. **بوابة السياسة:** إقلاع التطبيق بمزوّد غير `fake` و`IORP_AI_EXTERNAL_DATA_APPROVED=false` يفشل برسالة صريحة (اختبار على `Settings` والإقلاع).
5. المهلة: 504، والخطأ: 502، بلا إعادة محاولة (المحوّل استُدعي مرة واحدة).

### 9.6 المخرج والسجل: `tests/ai/test_ai_output.py`
1. `fake` بوضع «رقم مختلق»: 422، و`numbers_check=failed`، ولا نص في الاستجابة.
2. `fake` بوضع «Order 99» غير موجود: 422.
3. النجاح: كل `Order n` استُبدل برقم الأمر، و`references` صحيحة.
4. **لا حفظ خام:** بعد توليد بحمل فيه أرقام مميزة: لا يظهر الحمل ولا النص في أي عمود من `ai_usage_events`، ولا في `caplog`. و`payload_sha256` يطابق بصمة الحمل.
5. وحدات `numbers.py`: أرقام عربية هندية، فواصل، نسب مئوية، تقريب.

## 10. بوابة سياسة البيانات والمزوّد
- **لا تُرسل بيانات حقيقية إلى مزوّد خارجي قبل اعتماد أحمد لسياسة البيانات والمزوّد (R-DATA-01).**
- **تُفرض في الكود:** الإقلاع يُرفض إن كان المزوّد غير `fake` دون `IORP_AI_EXTERNAL_DATA_APPROVED=true` (§9.5). قبل الاعتماد يعمل AI-001 بالمحوّل `fake` على بيانات اصطناعية فقط، في الاختبارات والتقييم والـ staging.
- **تحدد السياسة:**
  - هل يُرسل `orders_loss` أصلًا، بسبب حدود الترقيم البديل (§5)؛
  - المؤشرات المجمّعة، لأنها قد تبقى معلومات تجارية حساسة؛
  - منطقة المعالجة، والاحتفاظ والتدريب عند المزوّد؛
  - موافقة المنظمة قبل تفعيلها، ومدة الاحتفاظ بسجل الاستخدام.
- **إضافة مزوّد حقيقي بعد الاعتماد** مهمة مستقلة: محوّل جديد خلف `ModelProvider`، واعتمادية تُراجع في PR خاص. لا تغيير في العقد ولا في `app/ai/application`.

## 11. الترحيل والتراجع
- **ترحيل Alembic واحد** يتبع آخر رأس عند التنفيذ، ويضيف `ai_organization_settings` و`ai_usage_events` فقط.
- **downgrade يرفض** إن كان في `ai_usage_events` سطور، على نمط ADR-010. لا حذف صامت للأدلة.
- **التراجع التشغيلي:** `IORP_AI_ENABLED=false` ثم إعادة تشغيل. لا يمس أي بيانات إنتاج.

## 12. معايير قبول AI-001
يُقبل AI-001 (حالة Reviewed) عند تحقق **كل** ما يلي، بأدلة في وصف الـ PR:

| # | المعيار | الدليل |
|---|---|---|
| AC-01 | العقد `core/interfaces/production_insights.py` مطابق لـ §3، وتسجّله production في `main.py` | الكود؛ §9.2 |
| AC-02 | **حدود التكامل مثبتة فعليًا:** b13 يمر، ويفشل عند إدخال استيراد ممنوع | §9.1 مع إثبات الفشل |
| AC-03 | قائمة السماح مثبتة: اختبار الحقول والأنواع والكناري يمر | §9.2 |
| AC-04 | **العزل مثبت فعليًا** بمنظمتين: الحمل والمراجع والسجل والإعدادات | §9.3 في خطوة tenant isolation في CI |
| AC-05 | **الصلاحيات مثبتة فعليًا:** كل قسم بصلاحيته، ورموز `ai:*` خارج الأدوار المولّدة وخارج `_BUSINESS_READS` | §9.4، و`test_all_route_authorization.py` |
| AC-06 | البوابات الأربع، ومنها رفض الإقلاع دون اعتماد السياسة | §9.5 |
| AC-07 | فحص المطابقة يرفض أي رقم أو مرجع غير مطابق، ولا يُعرض شيء | §9.6 |
| AC-08 | لا حفظ لمدخلات أو مخرجات خام في القاعدة أو السجلات | §9.6-4 |
| AC-09 | سجل الاستخدام لكل محاولة، والسقف يمنع الاستدعاء | §9.5، §9.6 |
| AC-10 | التقييم بالمحوّل `fake` يحقق العتبات المعتمدة في [خطة التقييم](../evaluations/AI-001-evaluation-plan.md) | تقرير التقييم في وصف الـ PR |
| AC-11 | الواجهة AR/EN من ملفات اللغة، والمسودة بعلامة واضحة، والنص يُعرض نصًا عاديًا | لقطات الشاشة |
| AC-12 | لا اعتمادية جديدة، ولا مزوّد حقيقي، ولا طابور | `git diff` لملفات الاعتماديات فارغ |
| AC-13 | الترحيل يصعد وينزل على PostgreSQL، والـ downgrade يرفض مع وجود سطور | خطوة migrations في CI |

**لا يعني قبول AI-001 الإرسال إلى مزوّد حقيقي.** ذلك بعد اعتماد السياسة (§10) وبمهمة مستقلة.

## 13. القرارات المفتوحة لأحمد
1. سياسة البيانات والمزوّد، ومعها إرسال `orders_loss` (§5، §10).
2. السقف الشهري الافتراضي والعملة (§6).
3. مدة الاحتفاظ بسجل الاستخدام (§6).
4. عتبات التقييم (خطة التقييم §4).
5. حد المعدل لكل مستخدم والمهلة (§7.2).
6. إضافة `change_pct` للبطاقات في الحمل (§8-4).
