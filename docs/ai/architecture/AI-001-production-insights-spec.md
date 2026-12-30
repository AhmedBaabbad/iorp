# مواصفة AI-001 — AI Production Insights

**الحالة:** Implemented كتصميم في ARCH-AI-003 (2026-12-19). عُدّلت بعد مراجعة Codex (B-01…B-04): ادعاءات مقيّدة بدل النص الحر (§8)، وسقف صارم بالحجز (§6.3)، وجدول حالات السجل (§6.1)، وكناري السجلات (§9.8). ثم بعد مراجعة Codex على PR #57: كل انتقال في الميزانية تحت قفل واحد وتسوية idempotent (§6.3)، وفحص الصلاحية داخل الخدمة بسياسة `permission_checked_in_handler` (§4.3)، وكناري لكل سيناريو (§9.8)، ومفتاح حد المعدل بالمستخدم (§7.2). يحتاج مراجعة Codex ثم ChatGPT ثم اعتماد أحمد. لا كود في هذه المهمة.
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
2. التحقق بالترتيب، ويتوقف عند أول رفض. لكل رفض حالة سجل ورمز استجابة في جدول §6.1:
   1. `IORP_AI_ENABLED`؛
   2. صلاحية `ai:production_insights:generate`، وواحدة على الأقل من قراءات اللوح الأربع. يُفحصان داخل الخدمة لا في تابع المسار، كي يُكتب سطر `forbidden` قبل أي استدعاء. المسار يعلن ذلك بـ `permission_checked_in_handler` (§4.3)؛
   3. تفعيل المنظمة؛
   4. حد المعدل لكل مستخدم (§7.2).
3. `production_insights().snapshot(db, tenant.organization_id, period, can)`: العقد يعيد اللقطة المسموحة وجدول الربط (§3، §5). المنظمة من `TenantContext`، و`can` من صلاحيات المستخدم.
4. `app/ai` يبني الحمل من اللقطة فقط، ويحسب بصمة SHA-256 له.
5. **حجز التكلفة القصوى ذريًا** مقابل سقف المنظمة (§6.3). إن لم يتسع السقف يُرفض الطلب ولا يُستدعى المزوّد.
6. المحوّل `ModelProvider.generate(...)` بمهلة `IORP_AI_TIMEOUT_SECONDS` (قرار تصميم: 20)، وبحد `max_output_tokens`. لا إعادة محاولة. **يعيد ادعاءات مقيّدة بصيغة JSON، لا نصًا حرًا** (§8).
7. **التحقق من كل ادعاء** مقابل الحمل (§8). أي ادعاء غير مسنود يُسقط الملخص كله، ولا يُعرض شيء.
8. **العرض من قالب محلي:** IORP يكتب النص بالعربية أو الإنجليزية من قوالب في ملفات اللغة، بقيم الحمل التي طابقتها الادعاءات. يُستبدل كل «Order n» برقم الأمر ورابطه من جدول الربط.
9. **تسوية الحجز** بالتكلفة الفعلية، وإكمال سطر السجل (§6). يُكتب السطر في كل الحالات، ومنها الرفض والفشل.
10. الاستجابة (§4.3).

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

**ملاحظة (متحقق، صُحّحت في AI-001a، N-06):** `attention_total` في اللوح يُحسب قبل القص النهائي إلى `ATTENTION_LIMIT = 10` (`dashboard_service.py:38`، `:65`، والقص في `:66`). لكن القائمة نفسها محدودة مسبقًا لكل نوع: التوقفات المفتوحة بـ `limit(ATTENTION_LIMIT)` (`:137`)، والأوامر المتأخرة بـ `limit(ATTENTION_LIMIT)` (`:170`)، والطلبات المنتظرة بـ `waiting[:ATTENTION_LIMIT]` (`:181`). فلا يتجاوز عدد أي نوع 10 في القائمة ولا في `attention_total`. لذلك الأعداد لكل نوع يحسبها العقد بـ `COUNT` مستقل، ولا تُشتق من القائمة.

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
  domain/claims.py             مخطط الادعاءات والتحقق منها مقابل الحمل (نقي، §8)
  domain/insight_types.py      أنواع الملاحظات الثابتة وقاعدة إسناد كل نوع (نقي، §8.2)
  application/insights.py      تنسيق التدفق §2
  application/budget.py        حجز التكلفة وتسويتها (§6.3)
  application/render.py        كتابة النص من القوالب المحلية (§8.4)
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
    price: Price          # تكلفة الرمز الداخل والخارج، بعملة IORP_AI_COST_CURRENCY
    def generate(self, *, prompt_version: str, payload: dict, max_output_tokens: int, timeout_s: float) -> ProviderResult: ...
# ProviderResult: output (JSON مفكوك)، model، input_tokens، output_tokens
```
- المحوّل لا يستلم اللغة: النموذج لا يكتب نصًا للمستخدم، واللغة تخص القالب المحلي فقط.
- التكلفة الفعلية يحسبها IORP من الرموز و`price`، لا يأخذها من المزوّد نصًا.
- `fake` يعيد ادعاءات صحيحة مشتقة من الحمل بقاعدة ثابتة، وسعره قابل للضبط في الاختبارات.
- **أوضاع `fake` للاختبار:** كل حالة رفض في §8.3، والمهلة، والخطأ، والانتظار على حاجز (لاختبار التزامن §9.7). وفي اختبار الكناري يضع `fake` نصوص كناري في مخرجاته وفي رسالة استثنائه (§9.8).

### 4.3 المسارات
| المسار | الصلاحية | الوصف |
|---|---|---|
| `POST /api/v1/ai/production-insights` | `permission_checked_in_handler("ai:production_insights:generate", <القراءات الأربع>)`. الخدمة تفحص `generate` وواحدة على الأقل من `production:production_orders:read` و`results:read` و`downtime_events:read` و`demands:read` | يولّد مسودة |
| `GET /api/v1/ai/settings` | `require_permission("ai:settings:manage")` (سياسة ثابتة) | حالة تفعيل المنظمة وسقفها |
| `PUT /api/v1/ai/settings` | `require_permission("ai:settings:manage")` (سياسة ثابتة) | تفعيل أو تعطيل، وتعديل السقف، بسبب إلزامي |
| `GET /api/v1/ai/usage` | `require_permission("ai:usage:view")` (سياسة ثابتة) | سجل استخدام المنظمة، بصفحات |

**لماذا سياستان (متحقق):** `permission_checked_in_handler` لا يفرض شيئًا بنفسه، بل يعلن الرموز التي يفحصها المعالج (`backend/app/dependencies.py:366-377`). اختبار الرفض الآلي يأخذ المسارات ذات السياسة الثابتة `all`/`any` فقط (`tests/test_all_route_authorization.py:26`، `:80-90`)، ويكتفي لمسارات `in_handler` بأن تعلن سياسة (`:54-57`). لذلك:
- مسار التوليد له اختبار 403 صريح (§9.4) يثبت سطر `forbidden` وأن المحوّل لم يُستدعَ؛
- مسارات الإعدادات والاستخدام بسياسات ثابتة، فيغطيها اختبار الرفض الآلي.

**استجابة التوليد (200):**
```json
{"status": "draft", "language": "ar", "period": {...},
 "text": "...نص من القالب المحلي بعد إعادة الربط...",
 "references": [{"ref": "Order 1", "order_number": "PO-...", "href": "/production-orders/<id>"}],
 "coverage": {"sections": ["results", "downtime"], "orders_missing_weights": 2},
 "prompt_version": "production_insights_v1", "contract_version": "1", "generated_at": "..."}
```
تُعرض `references` للمستخدم نفسه، داخل منظمته، وهو يملك `results:read`. لا تخرج إلى المزوّد.

**أخطاء:** رمز ثابت مع رسالة AR/EN من ملفات اللغة. الرموز ورموز HTTP في جدول §6.1، وهو المرجع الوحيد لها.

لا يظهر مخرج المزوّد ولا تفاصيل الخطأ الداخلي للمستخدم.

## 5. الترقيم البديل وإعادة الربط
- **قرار تصميم:** يُبنى `refs` داخل `snapshot()` في production: `{"Order 1": OrderRef(id, number), ...}` بالترتيب في §3.3.
- **عمره عمر الطلب:** يبقى في الذاكرة فقط، ولا يُكتب في القاعدة ولا السجل ولا الـ log.
- **إعادة الربط:** بعد نجاح التحقق يكتب القالب المحلي رقم الأمر مكان كل `ref` من نوع «Order n» في الادعاءات، ويضيف الرابط إلى `references`. `ref` غير موجود في الحمل يُسقط الملخص (§8.3).
- **الترقيم لا يُشتق** من رقم الأمر أو معرّفه أو ترتيب إنشائه.
- **حدّه (توضيح معتمد):** الترقيم البديل لا يعني إخفاء الهوية الكامل. من يعرف المنظمة قد يستنتج الأمر من نسبته. لذلك يبقى قرار إرسال `orders_loss` جزءًا من سياسة البيانات (§10).

## 6. سجل الاستخدام والتكلفة
**`ai_usage_events` (قرار تصميم):** سطر لكل محاولة توليد بعد المصادقة، ومنها المرفوضة. مسارات `settings` و`usage` لا تكتب فيه.

### 6.1 حالات السجل ورموز الاستجابة
**قاعدة واحدة:** رمز الخطأ في الاستجابة = `ai_` + قيمة `status`. بهذا تختفي الثنائية السابقة `ai_cost_cap_reached`/`blocked_cap`: الحالة `cost_cap_reached` والرمز `ai_cost_cap_reached`.

| `status` | HTTP | رمز الخطأ | متى | الحمل بُني؟ | المزوّد استُدعي؟ | التكلفة المحتسبة (§6.3) |
|---|---|---|---|---|---|---|
| `succeeded` | 200 | — | كل الادعاءات مسنودة (§8.3) | نعم | نعم | فعلية مؤكدة |
| `disabled` | 404 | `ai_disabled` | المنظمة غير مفعّلة | لا | لا | null |
| `forbidden` | 403 | `ai_forbidden` | بلا `generate`، أو بلا أي قراءة من الأربع | لا | لا | null |
| `rate_limited` | 429 | `ai_rate_limited` | تجاوز حد المستخدم (§7.2) | لا | لا | null |
| `cost_cap_reached` | 429 | `ai_cost_cap_reached` | المصروف + المحجوز + الحد الأقصى لهذا الطلب > السقف (§6.3) | نعم، ولم يُرسل | لا | null |
| `provider_timeout` | 504 | `ai_provider_timeout` | تجاوز `IORP_AI_TIMEOUT_SECONDS` | نعم | نعم، مرة واحدة | احترازية = المحجوزة (الرموز مجهولة)، قابلة للتصحيح |
| `provider_error` | 502 | `ai_provider_error` | المحوّل رمى خطأ نقل أو خطأ من المزوّد | نعم | نعم، مرة واحدة | فعلية مؤكدة إن أعاد المزوّد الرموز، وإلا احترازية = المحجوزة |
| `output_rejected` | 422 | `ai_output_rejected` | المخرج ليس بالمخطط، أو ادعاء غير مسنود (§8.3) | نعم | نعم | فعلية مؤكدة |
| `pending` | — | — | حالة داخلية: حجز قائم والاستدعاء جارٍ (§6.3) | نعم | جارٍ | المحجوزة |
| `reservation_expired` | — | — | حالة داخلية: حجز عالق سوّاه حجز لاحق، لأن العملية ماتت أو تأخرت نتيجتها (§6.3) | نعم | ربما | احترازية = المحجوزة، قابلة للتصحيح |

**لا يُكتب سطر، عمدًا، في ثلاث حالات:**
- `IORP_AI_ENABLED=false`: 404 `ai_disabled`، لأن الميزة كلها مطفأة؛
- 401: لا مستخدم ولا منظمة؛
- 422 من FastAPI لطلب غير صالح، قبل الخدمة: فترة أو لغة خارج القيم، أو حقل غير معلن، أو `organization_id` في الجسم أو في معاملات الاستعلام (AI-001c، قرار أحمد 2026-12-29). يتميّز عن `ai_output_rejected` بشكله: قائمة أخطاء تحقق، لا `{"code": ...}`.

**رموز مسار الإعدادات (AI-001c، اعتمدها أحمد 2026-12-29):** `PUT /api/v1/ai/settings` لا يكتب في `ai_usage_events`، ويرد بهذين الرمزين الثابتين مع رسالة AR/EN من ملفات اللغة:

| رمز الخطأ | HTTP | متى | الاختبار |
|---|---|---|---|
| `ai_cap_below_commitments` | 422 | السقف الجديد أقل مما التزم به الشهر (المصروف + المحجوز). يحمل الرد `committed` | `backend/tests/ai/test_ai_routes.py::test_a_cap_below_this_months_commitments_is_a_validation_error` |
| `ai_settings_invalid` | 422 | سبب فارغ بعد حذف المسافات، أو قيمة ترفضها الخدمة | `backend/tests/ai/test_ai_routes.py::test_an_invalid_change_is_refused_and_changes_nothing` |

**عمود «الرمز» في صفحة سجل الاستخدام (AI-001c، شرط أحمد 2026-12-29):**
- `ai_usage_events` يحفظ `status` فقط، ولا يحفظ رمز الاستجابة. لذلك تشتق الواجهة الرمز بقاعدة هذا القسم: `ai_` + الحالة، للحالات السبع ذات الرمز فقط (`frontend/src/lib/ai-usage-codes.ts`).
- `succeeded` و`pending` و`reservation_expired` تُعرض بلا رمز.
- **حالة B-02:** يفشل المزوّد بعد أن سوّى حجزٌ لاحق هذا الحجز. الطلب ردّ بـ `ai_provider_timeout`، لكن السطر يبقى `reservation_expired`، والرد نفسه غير محفوظ، فلا يظهر له رمز في العمود.
- الاختبارات:
  - `frontend/tests/ai-usage-codes.test.mjs` يطابق القاعدة مع `USAGE_STATUSES` و`HTTP_CODES` في `backend/app/ai/domain/usage.py`.
  - `frontend/tests/components/ai-pages.test.tsx` يعرض صفًا لكل حالة من الحالات العشر.

### 6.2 الحقول
| الحقل | النوع | null؟ | يُملأ |
|---|---|---|---|
| `id` | UUID | لا | |
| `organization_id` | UUID، FK للمنظمة | لا | من `TenantContext` |
| `user_id` | UUID | لا | المستخدم الطالب |
| `feature` | `production_insights` | لا | قيمة ثابتة تسمح بقدرات لاحقة |
| `status` | قيمة من §6.1 | لا | |
| `reject_reason` | قيمة من §8.3 | نعم | مع `output_rejected` فقط |
| `period_key`، `language` | قيم ثابتة | لا | من الجسم بعد التحقق |
| `prompt_version`، `contract_version` | نص قصير ثابت من الكود | لا | |
| `sections` | قائمة قيم ثابتة | نعم | بعد بناء الحمل |
| `orders_sent` | int | نعم | بعد بناء الحمل |
| `payload_sha256` | 64 حرفًا | نعم | بعد بناء الحمل. يثبت ما أُرسل دون حفظه |
| `provider` | نص قصير من الإعداد | نعم | عند الحجز |
| `model` | نص قصير من المحوّل | نعم | إن أجاب المزوّد |
| `reserved_cost` | Numeric(12,6) | نعم | عند الحجز (§6.3) |
| `input_tokens`، `output_tokens` | int | نعم | إن أجاب المزوّد |
| `cost_actual` | Numeric(12,6) | نعم | تكلفة فعلية مؤكدة من رموز أعادها المزوّد، بعملة `IORP_AI_COST_CURRENCY`. تُكتب مرة واحدة |
| `cost_provisional` | Numeric(12,6) | نعم | تكلفة احترازية = `reserved_cost`، حين لا تُعرف الرموز (مهلة، خطأ بلا رموز، حجز عالق) |
| `cost_corrected_at` | timestamptz | نعم | حين صُحّحت تكلفة احترازية بتكلفة فعلية لاحقة (§6.3) |
| `latency_ms` | int | نعم | بعد الاستدعاء |
| `claims_check` | `passed` / `failed` | نعم | بعد التحقق (§8.3) |
| `created_at` | timestamptz | لا | |
| `settled_at` | timestamptz | نعم | عند التسوية |

**لا يُحفظ:** الحمل، ونص الـ prompt بعد التعبئة، ومخرج المزوّد، وجدول الربط وأرقام الأوامر الأصلية، وتفاصيل استثناءات المزوّد. ولا تُكتب في `logging` أيضًا: عند استثناء من المزوّد يُسجَّل `status` ومعرّف الطلب فقط، بلا رسالة الاستثناء وبلا `exc_info`. اختبار §9.8 يثبت ذلك.

### 6.3 السقف حدّ صارم: حجز ثم تسوية
- **السقف:** `ai_organization_settings.monthly_cost_cap`، والافتراضي من `IORP_AI_DEFAULT_MONTHLY_CAP`. الشهر بتوقيت UTC (قرار تصميم).
- **التكلفة القصوى للطلب:** `max_cost = input_upper × price.input + IORP_AI_MAX_OUTPUT_TOKENS × price.output`.
  - `input_upper` = عدد بايتات UTF-8 للـ prompt المعبّأ والحمل، مع هامش ثابت يعلنه المحوّل. حد أعلى محافظ، لأن الرمز لا يقل عن بايت.
  - المحوّل يمرر `max_output_tokens` إلى المزوّد، فلا يتجاوز المخرج الحجز.
- **قاعدة واحدة لكل انتقال:** كل انتقال يؤثر في الميزانية يجري في معاملة قصيرة تبدأ بقفل سطر المنظمة نفسه:
  `SELECT … FROM ai_organization_settings WHERE organization_id = :org FOR UPDATE`.
  الانتقالات أربعة: الحجز، والتسوية، وتسوية الحجز العالق، وتصحيح التكلفة. فلا يتداخل انتقالان لمنظمة واحدة، ولا يُمسك القفل أثناء استدعاء المزوّد.
- **المحتسب في الميزانية لكل سطر:** `cost_actual` إن وُجدت، وإلا `cost_provisional`، وإلا `reserved_cost` إن كان السطر `pending`، وإلا صفر.
- **`spent` و`reserved` في استعلام واحد** بعد القفل، داخل المعاملة نفسها، على سطور المنظمة في شهر `created_at`:
  ```sql
  SELECT COALESCE(SUM(reserved_cost) FILTER (WHERE status = 'pending'), 0)                       AS reserved,
         COALESCE(SUM(COALESCE(cost_actual, cost_provisional)) FILTER (WHERE status <> 'pending'), 0) AS spent
  FROM ai_usage_events WHERE organization_id = :org AND created_at >= :month_start
  ```
- **الحجز (قبل الاستدعاء):**
  1. القفل، ثم إعادة فحص `enabled`.
  2. تسوية أي حجز عالق للمنظمة (انظر أدناه)، ثم الاستعلام الواحد.
  3. إن كان `spent + reserved + max_cost > cap`: سطر `cost_cap_reached`، ثم `commit`، ولا استدعاء.
  4. وإلا: سطر `pending` بـ `reserved_cost = max_cost`، ثم `commit` يحرر القفل.
- **التسوية (بعد الاستدعاء)، idempotent:**
  1. القفل.
  2. `UPDATE ai_usage_events SET status = :final, cost_actual = …, cost_provisional = …, settled_at = now() WHERE id = :id AND status = 'pending'`.
  3. إن عاد صفر سطور فقد سُوّي السطر من قبل، حجزًا عالقًا. لا تُعاد التسوية ولا تتغير الحالة، والطلب يعيد `ai_provider_timeout` ولا يعرض النتيجة المتأخرة. يبقى تصحيح التكلفة فقط.
  4. التكلفة: `cost_actual` إن أعاد المزوّد الرموز، وإلا `cost_provisional = reserved_cost`، كما في عمود §6.1.
  5. التكلفة الفعلية لا تتجاوز المحجوزة إلا بخطأ في المحوّل. عندها تُسجَّل كما هي، ويفشل اختبار §9.7.
- **تسوية الحجز العالق:** سطر `pending` أقدم من المهلة + 60 ثانية يسوّيه الحجز التالي للمنظمة تحت القفل نفسه، وبالشرط نفسه `AND status = 'pending'`: الحالة `reservation_expired`، و`cost_provisional = reserved_cost`. إلى أن يُسوّى يبقى محسوبًا في `reserved`، فلا يتجاوز السقف أبدًا. لا تحرير صامت.
- **تصحيح التكلفة الاحترازية:**
  - إن وصلت لاحقًا رموز فعلية لسطر احترازي (نتيجة متأخرة بعد تسوية حجز عالق، أو مطابقة لاحقة مع فاتورة المزوّد) يُكتب `cost_actual` و`cost_corrected_at` تحت القفل، بشرط `cost_actual IS NULL`. فلا يُصحَّح السطر مرتين.
  - `cost_provisional` يبقى للأثر، والمحتسب يصبح `cost_actual`.
  - الحالة لا تتغير، والتكلفة تُحتسب في شهر `created_at` الأصلي.
- **السقف صفر:** يرفض كل طلب `max_cost` فيه أكبر من صفر. المحوّل `fake` بسعر صفر يعمل مع سقف صفر.
- **SQLite:** لا يطبق `FOR UPDATE`. لذلك اختبار التزامن على PostgreSQL (§9.7).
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
| `IORP_AI_DEFAULT_MONTHLY_CAP` | 0 | صفر يعني لا استدعاء بتكلفة حتى يُضبط سقف (§6.3) |
| `IORP_AI_MAX_OUTPUT_TOKENS` | 1024 (قرار تصميم) | حد المخرج، ويدخل في الحجز (§6.3) |
| `IORP_AI_COST_CURRENCY` | — | عملة التقدير |

**حد المعدل:** 10 طلبات توليد لكل مستخدم في الساعة (قرار تصميم)، بالمحدد القائم في الذاكرة. يكفي مع عملية واحدة (R-SEC-17).
- **المفتاح `(scope, user_id)`، لا `client_host`:** متحقق أن `check_rate_limit` اليوم يبني المفتاح من عنوان العميل (`backend/app/core/rate_limit.py:58-60`). هذا يناسب الدخول، حيث لا مستخدم بعد. أما هنا فالحد لكل مستخدم: خلف NAT واحد يشترك مستخدمون كثر في عنوان واحد، ومستخدم واحد قد يغيّر عنوانه.
- **قرار تصميم:** دالة في `core/rate_limit.py` تقبل المفتاح صراحة، بالنافذة والمخزن نفسيهما. AI-001 يستدعيها بـ `("ai_production_insights", str(user_id))`. `check_rate_limit` الحالية ومفاتيح الدخول لا تتغير.

## 8. الادعاءات المقيّدة والتحقق منها (`ai/domain/claims.py`)
**المبدأ:** النموذج لا يكتب نصًا يُعرض. يختار ما يستحق الذكر ويعيده ادعاءات مقيّدة. IORP يتحقق من كل ادعاء مقابل الحمل، ثم يكتب النص من قالب محلي. وجود الرقم في الحمل لا يكفي: يجب أن يطابق الادعاء المؤشر والفترة والمرجع والوحدة والقيمة معًا.

### 8.1 مخطط المخرج
```json
{"insights": [
  {"type": "highest_loss_order",
   "claims": [{"metric_key": "orders_loss.total_loss_pct", "period": "current",
               "ref": "Order 1", "value": "18.40", "unit": "pct"}]}
]}
```
- `type`: من `InsightType` الثابت (§8.2).
- **الادعاء** `{metric_key, period, ref, value, unit}`. الحقول الخمسة إلزامية، ولا حقل غيرها:
  - `metric_key`: من قائمة ثابتة تقابل حقول اللقطة في §3.1، مثل `cards.produced` و`loss.total_loss_pct` و`loss.waste_pct` و`loss.orders_missing_weights` و`orders_loss.total_loss_pct` و`downtime_by_category.hours` و`orders_by_status.count` و`attention_counts.open_downtime`. ومعها مفاتيح الاتجاه `<card>.direction` للبطاقات التي لها قيمة سابقة.
  - `period`: `current` أو `previous`. مفتاح الفترة نفسه (`3m`…) يأتي من الطلب لا من النموذج.
  - `ref`: `null`، أو «Order n»، أو قيمة من `DowntimeCategory` أو `ProductionOrderStatus`، بحسب المؤشر.
  - `value`: رقم عشري نصًا (لا float)، بمنزلتين على الأكثر. أو `up` / `down` / `flat` لمفاتيح الاتجاه.
  - `unit`: رمز من `UNITS`، أو `pct`، أو `hours`، أو `count`، أو `direction`.
- **الحدود (قرار تصميم):** 8 ملاحظات على الأكثر، و4 ادعاءات لكل ملاحظة.
- **لا نص حر في أي حقل.** حقل إضافي، أو نص خارج JSON، أو تجاوز الحدود: رفض (`schema_invalid`).

### 8.2 أنواع الملاحظات وقاعدة إسنادها
لكل نوع قالب AR/EN في ملفات اللغة، وقاعدة إسناد في `insight_types.py`. الاستنتاج مسموح فقط بقدر ما تثبته القاعدة.

| النوع | الادعاءات المطلوبة | قاعدة الإسناد |
|---|---|---|
| `period_value` | ادعاء واحد لبطاقة | المطابقة فقط |
| `trend` | البطاقة `current` و`previous`، و`<card>.direction` | الاتجاه = إشارة (الحالي − السابق)، و`flat` عند التساوي |
| `highest_loss_order` | `orders_loss.total_loss_pct` لـ «Order n» | قيمته الأعلى في `orders_loss`، ولا تعادل على الأعلى (E11) |
| `top_downtime_category` | `downtime_by_category.hours` لفئة | ساعاتها الأعلى، ولا تعادل |
| `loss_summary` | `loss.total_loss_pct`، واختياريًا `loss.waste_pct` | المطابقة. وإن كان `orders_missing_weights > 0` يضيف القالب جملة التغطية إلزاميًا |
| `coverage_gap` | `loss.orders_missing_weights` | القيمة أكبر من صفر |
| `no_activity` | لا ادعاءات | كل الأقسام المسموحة صفر أو فارغة |

### 8.3 التحقق وحالات الرفض
لكل ادعاء يبحث IORP عن المفتاح (`metric_key`، `period`، `ref`) في الحمل، ثم يقارن `value` بعد تقريب قيمة الحمل إلى منازل الادعاء، ويقارن `unit`. ثم يطبّق قاعدة إسناد النوع. أول فشل يرفض المخرج كله:

| `reject_reason` | الحالة | مثال |
|---|---|---|
| `schema_invalid` | ليس JSON، أو حقل ناقص أو زائد، أو نوع أو مؤشر غير معروف، أو تجاوز الحدود | نص حر بجانب JSON |
| `forbidden_section` | ادعاء على قسم قيمته `None` (لا صلاحية) | ادعاء توقف لمستخدم بـ `results:read` فقط |
| `metric_swap` | القيمة لا تطابق مؤشرها، وتطابق مؤشرًا آخر في الحمل | `loss.waste_pct` بقيمة `loss.total_loss_pct` |
| `unit_mismatch` | الوحدة لا تطابق وحدة المؤشر | `kg` لنسبة، أو `kg` واللوح بالـ `roll` |
| `period_swap` | قيمة الفترة السابقة نُسبت إلى الحالية أو العكس، أو `previous` لمؤشر بلا قيمة سابقة | |
| `ref_swap` | `ref` غير موجود، أو قيمة أمر أو فئة أو حالة نُسبت إلى غيرها | نسبة Order 3 باسم Order 1 |
| `value_mismatch` | القيمة لا تطابق شيئًا | رقم مختلق |
| `direction_mismatch` | الاتجاه عكس الفرق الفعلي | `up` والإنتاج نزل |
| `unsupported_inference` | الادعاءات صحيحة لكنها لا تثبت النوع | `highest_loss_order` لأمر ليس الأعلى أو مع تعادل؛ `no_activity` مع وجود بيانات |

- **التشخيص للسجل فقط:** إن لم تطابق القيمة مفتاحها، يبحث IORP عنها في مفاتيح الحمل الأخرى ليميّز التبديل من الاختلاق. أي سبب يعني الرفض نفسه.
- **النتيجة:** `ai_output_rejected` (422)، و`claims_check=failed`، و`reject_reason` أول سبب. لا يُصحَّح ولا يُعرض جزئيًا.
- **لا اشتقاق رقمي في v1:** لا فروق ولا نسب تغيّر من النموذج، والاتجاه وحده يُتحقق منه بالإشارة. إن احتاج الملخص فرقًا يضعه العقد في الحمل رقمًا جاهزًا (**مفتوح:** `change_pct` لكل بطاقة).

### 8.4 العرض من قالب محلي (`application/render.py`)
- النص يكتبه IORP من قالب كل نوع بلغة الطلب، بقيم الحمل التي طابقتها الادعاءات، وبتنسيق الأرقام المحلي لكل لغة.
- لا نص من النموذج يصل إلى المستخدم. فاللغة دائمًا لغة الطلب، ولا حقن في العرض.
- يُعرض نصًا عاديًا، لا HTML ولا Markdown منفّذ. لذلك لا يتوقف AI-001 على CSP (R-SEC-05).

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
3. **الكناري:** بيانات اصطناعية يُكتب فيها نص فريد `CANARY-<uuid>` في: اسم مركز العمل، و`product_type`، و`reason_code`، والملاحظات، و`correction_reason`، ورقم الأمر، ورقم الطلب. يتحقق الاختبار أن الكناري ومعرّفات السجلات لا تظهر في `json.dumps(snapshot)`. **والإثبات الإيجابي في `refs` يقتصر على معرّف الأمر ورقمه فقط (§5، N-08):** `refs` يحوي معرّفات الأوامر المرتبة ورقم كل منها (وفيه الكناري)، وكل `OrderRef` حقلان فقط `id` و`number`، فالربط يعمل. بقية النصوص (مركز العمل، والمنتج، والسبب، والملاحظات، ورقم الطلب) لا تظهر في `refs` ولا في اللقطة.
4. **المقياس:** لأوامر بأوزان معروفة يطابق `loss.total_loss_pct` القيمة المرجّحة المحسوبة يدويًا. وأمر بلا وزن يرفع `orders_missing_weights` ولا يدخل المجموع.
5. **الأعداد:** 12 توقفًا مفتوحًا تعطي `attention_counts.open_downtime == 12`، لا 10.
6. **قراءة فقط:** عدد الصفوف قبل `snapshot()` وبعده متساوٍ، ولا `commit`.

### 9.3 العزل: `tests/security/test_ai_isolation.py`
يستخدم مثبّت المنظمتين `isolated_tenants`. كان معرّفًا محليًا في `tests/test_tenant_isolation.py:30`، ونُقل في AI-001a إلى `tests/conftest.py` المشترك، فيتاح لكل اختبار دون استيراده من ملف اختبار آخر (N-07). مكانه في `tests/security/` يُدخله خطوة «tenant isolation» في CI (`ci.yml:70-71`) دون تعديل CI.
1. المنظمة B فيها بيانات بكناري وأرقام مميزة (مثل وزن 777.77). المنظمة A تولّد ملخصًا بالمحوّل `fake` الذي يحفظ آخر حمل. لا يظهر في الحمل كناري B ولا أرقامها ولا معرّفاتها.
2. `refs` لـ A لا تحوي أوامر B.
3. سطر الاستخدام بمنظمة A فقط. و`GET /ai/usage` من A لا يُظهر أي سطر لـ B.
4. تفعيل B لا يفعّل A، والعكس. و`PUT /ai/settings` من A لا يمس سطر B.
5. محاولة تمرير `organization_id` في الجسم أو الاستعلام تُتجاهل أو تُرفض، ولا تغيّر المنظمة.
6. **حارس:** يجد كل مسار يبدأ بـ `/api/v1/ai/`. إن أُضيف مسار جديد بمعامل معرّف دون تغطيته هنا يفشل الاختبار، على نمط `SWEPT` في `test_cross_tenant_sweep.py:27`.

### 9.4 الصلاحيات: `tests/ai/test_ai_permissions.py`
- `test_all_route_authorization.py` يغطي آليًا مسارات `settings` و`usage` فقط، لأن سياساتها ثابتة (`:80-90`). ويتحقق أن مسار التوليد يعلن سياسة `in_handler` (`:54-57`).
- وفوقه:
  1. **403 صريح لمسار التوليد** بلا `generate`: 403 `ai_forbidden`، وسطر `status=forbidden` بمنظمة الطالب ومستخدمه، و`payload_sha256` null، والمحوّل لم يُستدعَ (عدّاد استدعاءات `fake` = 0)، و`snapshot()` لم يُستدعَ.
  2. مع `generate` وبلا أي من القراءات الأربع: النتيجة نفسها.
  3. مع `generate` و`downtime_events:read` فقط: الحمل فيه `downtime_*` فقط، وبقية الأقسام `None`، و`orders_loss` فارغ.
  4. مع `generate` و`results:read` فقط: لا أقسام الأوامر والتوقفات.
  5. لا رمز `ai:*` ينتهي بـ `:read`، ولا رمز `ai:*` في أي دور مولّد غير مدير المنظمة (`system_roles.py`).
  6. `settings` و`usage` بلا صلاحيتهما: 403.

### 9.5 البوابات: `tests/ai/test_ai_gates.py`
في كل حالة رفض قبل الاستدعاء يتحقق الاختبار من ثلاثة أشياء: المحوّل لم يُستدعَ، وسطر السجل بالحالة والرمز في جدول §6.1، والحقول غير المتاحة بعدُ null (§6.2):
1. `IORP_AI_ENABLED=false`: 404 `ai_disabled`، ولا سطر.
2. المنظمة غير مفعّلة: 404 `ai_disabled`، `status=disabled`، و`payload_sha256` null.
3. بلا صلاحية: 403 `ai_forbidden`، `status=forbidden`.
4. حد المعدل: الطلب الحادي عشر في الساعة 429 `ai_rate_limited`، `status=rate_limited`. **المفتاح `(scope, user_id)`:** مستخدمان من العنوان نفسه لا يتشاركان الحد، ومستخدم واحد من عنوانين يتشارك حدًا واحدًا (§7.2).
5. السقف: 429 `ai_cost_cap_reached`، `status=cost_cap_reached`. `payload_sha256` مملوء، و`model` والرموز و`cost_actual` و`cost_provisional` null.
6. **بوابة السياسة:** إقلاع التطبيق بمزوّد غير `fake` و`IORP_AI_EXTERNAL_DATA_APPROVED=false` يفشل برسالة صريحة (اختبار على `Settings` والإقلاع).
7. المهلة: 504 `ai_provider_timeout`، و`cost_provisional = reserved_cost`، و`cost_actual` null. الخطأ: 502 `ai_provider_error`. في الحالتين استُدعي المحوّل مرة واحدة.

### 9.6 الادعاءات: `tests/ai/test_ai_claims.py`
1. **حالة لكل سبب رفض في §8.3**، بأوضاع `fake`: 422 `ai_output_rejected`، و`claims_check=failed`، و`reject_reason` الصحيح، ولا نص في الاستجابة. ومنها: تبديل المؤشر، والوحدة، والفترة، ومرجع الأمر، واتجاه التغير، والاستنتاج غير المسنود.
2. **النجاح:** النص يساوي حرفيًا ناتج القالب المحلي للحمل المثبّت، بالعربية والإنجليزية. كل «Order n» صار رقم الأمر، و`references` صحيحة.
3. **وحدات `claims.py`:** قيم `Decimal`، والتقريب إلى منازل الادعاء، والحدود، وقواعد الإسناد لكل نوع.

### 9.7 الميزانية تحت التزامن: `tests/ai/test_ai_cost_cap_concurrency.py`
اختبار PostgreSQL. يحمل علامة `RUN_POSTGRES_TESTS`، فتلتقطه خطوة postgres في CI دون تعديل (`ci.yml:124`). `fake` بسعر غير صفري، ووضع الانتظار على حاجز. الطلبات من خيوط بجلسات مستقلة.

**الثابت المطلوب في كل حالة:** بعد كل `commit`، المحتسب + المحجوز ≤ السقف (§6.3). يُفحص من جلسة مستقلة عند كل استدعاء لـ `fake`، وفي نهاية الاختبار.

1. **حجوزات متزامنة:** السقف = 3 × `max_cost`، و6 طلبات معًا. المطلوب: 3 استدعاءات بالضبط، و3 سطور `cost_cap_reached`، ولا سطر `pending` بعد التسوية.
2. **تداخل تسوية طلب سابق مع حجز طلب جديد:** السقف = 2 × `max_cost`. الطلب A `pending`. تسوية A (بتكلفة فعلية = نصف `max_cost`) وحجز B يبدآن معًا عند حاجز. يُشغَّل الترتيبان بالتحكم في من يأخذ القفل أولًا:
   - التسوية أولًا: B يُقبل، والمحتسب بعد B = ½ + 1 من `max_cost`؛
   - الحجز أولًا: B يُقبل على أساس حجز A الكامل، ثم تُسوّى A؛
   - في الترتيبين: لا قراءة لـ `spent` قبل تسوية A مع `reserved` بعدها. الثابت محفوظ.
3. **حجز يتجاوز السقف أثناء تسوية:** السقف = 1.5 × `max_cost`، وA `pending`. B يُرفض `cost_cap_reached` إن أخذ القفل قبل تسوية A، ويُقبل بعدها. لا ترتيب يسمح بتجاوز السقف.
4. **الحجز العالق:** سطر `pending` أقدم من المهلة + 60 ثانية يُحسب في `reserved` حتى يسوّيه الحجز التالي: `reservation_expired` و`cost_provisional = reserved_cost`.
5. **نتيجة متأخرة بعد تسوية العالق (idempotent):** تصل نتيجة A بعد أن صار `reservation_expired`. المطلوب:
   - `UPDATE … WHERE status = 'pending'` يعيد صفرًا؛
   - الحالة والتسوية لا تتغيران، والاستجابة `ai_provider_timeout`؛
   - يُكتب `cost_actual` و`cost_corrected_at` مرة واحدة، والمحتسب يصبح الفعلي.
   - وصول النتيجة نفسها مرة ثانية لا يغيّر شيئًا.
6. **التصحيح في شهره:** تصحيح سطر من شهر سابق لا يغيّر `spent` للشهر الجاري.
7. تكلفة فعلية أكبر من المحجوزة تُسقط الاختبار.

حساب الحجز والرفض دون تزامن يُختبر أيضًا على SQLite في `tests/ai/test_ai_gates.py`.

### 9.8 كناري السجل والـ logs: `tests/ai/test_ai_no_raw_retention.py`
**البيانات المشتركة:**
- كناري فريد `CANARY-<uuid>` في أرقام الأوامر: يدخل `refs` فقط؛
- قيم اصطناعية مميزة في الحمل، مثل وزن 913.57 ونسبة 47.31؛
- `CANARY-PROMPT` في الـ prompt المعبّأ، بـ `monkeypatch` لقالب الـ prompt.

**لكل سيناريو كناريه في المواضع المتاحة فعليًا فيه.** لا يُدّعى فحص موضع غير موجود في السيناريو:

| السيناريو | المواضع المتاحة فعليًا وكناريها |
|---|---|
| النجاح | الحمل والـ prompt وأرقام الأوامر. ومخرج **صالح بالمخطط** بقيم الحمل الاصطناعية المميزة: لا نص حر فيه، فلا مكان لـ `CANARY-OUT`، ويُكشف المخرج بنصه الخام كاملًا (`json.dumps(output)`) |
| رفض المخطط (`output_rejected`، `schema_invalid`) | ما سبق، ومخرج فيه حقل زائد ونص حر يحملان `CANARY-OUT` |
| خطأ المزود (`provider_error`) | الحمل والـ prompt وأرقام الأوامر، واستثناء من `fake` رسالته `CANARY-EXC` مع الحمل. لا مخرج |
| المهلة (`provider_timeout`) | الحمل والـ prompt وأرقام الأوامر، واستثناء المهلة الذي يرفعه `fake` برسالة `CANARY-EXC`. لا مخرج |
| رفض السقف (`cost_cap_reached`) | الحمل، والـ prompt المعبّأ (يُبنى لحساب `max_cost`)، وأرقام الأوامر. المحوّل لم يُستدعَ، فلا مخرج ولا استثناء |

في كل سيناريو، ومع `caplog` بمستوى DEBUG لكل الـ loggers، يثبت الاختبار غياب كل كناري متاح فيه:

| ما يجب أن يغيب | كيف يُكشف |
|---|---|
| الحمل | `json.dumps(payload)`، وقيمه الاصطناعية المميزة. البصمة وحدها حاضرة، و`payload_sha256` يطابقها |
| الـ prompt المعبّأ | `CANARY-PROMPT` |
| مخرج المزوّد | النص الخام كاملًا، و`CANARY-OUT` في رفض المخطط |
| جدول الربط وأرقام الأوامر الأصلية | كناري أرقام الأوامر، ومعرّفات الأوامر |
| تفاصيل استثناءات المزوّد | `CANARY-EXC`، ورسالة الاستثناء، والـ traceback |

**أين يُبحث:**
- كل أعمدة كل سطور `ai_usage_events`، محوّلة إلى نص؛
- كل سجلات `caplog`: الرسالة المنسّقة، و`exc_info`، و`stack_info`؛
- جسم الاستجابة في السيناريوهات الأربعة الفاشلة.

في النجاح تظهر أرقام الأوامر والقيم المميزة في الاستجابة فقط، داخل النص و`references`، وهذا مقصود.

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
- **اختبار PostgreSQL مخصص (N-09، يُنفَّذ في AI-001b):** متحقق أن CI لا ينفّذ downgrade عامًا: خطوة postgres تشغّل `alembic upgrade head` فقط (`ci.yml:122`). لذلك يضيف AI-001b اختبارًا بعلامة `RUN_POSTGRES_TESTS` (تلتقطه الخطوة نفسها، `ci.yml:124`). على قاعدة PostgreSQL معزولة يثبت أربعة أشياء:
  1. الترقية إلى الرأس الجديد تنشئ الجدولين؛
  2. التراجع بلا سطور ينجح ويحذفهما؛
  3. التراجع مع سطر في `ai_usage_events` يفشل برسالة صريحة؛
  4. بعد الفشل يبقى الجدول والسطر كما هما، فلا يُفقد سجل الاستخدام.
- **التراجع التشغيلي:** `IORP_AI_ENABLED=false` ثم إعادة تشغيل. لا يمس أي بيانات إنتاج.

## 12. معايير قبول AI-001
يُقبل AI-001 (حالة Reviewed) عند تحقق **كل** ما يلي، بأدلة في وصف الـ PR:

| # | المعيار | الدليل |
|---|---|---|
| AC-01 | العقد `core/interfaces/production_insights.py` مطابق لـ §3، وتسجّله production في `main.py` | الكود؛ §9.2 |
| AC-02 | **حدود التكامل مثبتة فعليًا:** b13 يمر، ويفشل عند إدخال استيراد ممنوع | §9.1 مع إثبات الفشل |
| AC-03 | قائمة السماح مثبتة: اختبار الحقول والأنواع والكناري يمر | §9.2 |
| AC-04 | **العزل مثبت فعليًا** بمنظمتين: الحمل والمراجع والسجل والإعدادات | §9.3 في خطوة tenant isolation في CI |
| AC-05 | **الصلاحيات مثبتة فعليًا:** كل قسم بصلاحيته، و403 صريح لمسار التوليد يثبت سطر `forbidden` وعدم الاستدعاء، ورموز `ai:*` خارج الأدوار المولّدة وخارج `_BUSINESS_READS` | §9.4، و`test_all_route_authorization.py` |
| AC-06 | البوابات الأربع، ومنها رفض الإقلاع دون اعتماد السياسة | §9.5 |
| AC-07 | النموذج يعيد ادعاءات مقيّدة فقط، والتحقق يرفض كل حالة في §8.3، والنص من القالب المحلي، ولا يُعرض شيء عند الرفض | §9.6 |
| AC-08 | لا حفظ للحمل ولا الـ prompt ولا المخرج ولا جدول الربط ولا تفاصيل الاستثناء، في القاعدة أو الـ logs، في السيناريوهات الخمسة ومنها رفض السقف | §9.8 |
| AC-09 | سطر لكل محاولة بالحالة والرمز في جدول §6.1. السقف حد صارم: كل انتقال تحت قفل واحد، وتسوية idempotent، وتكلفة فعلية مميزة عن الاحترازية | §9.5، §9.7 (خطوة postgres في CI) |
| AC-10 | التقييم بالمحوّل `fake` يحقق العتبات المعتمدة في [خطة التقييم](../evaluations/AI-001-evaluation-plan.md) | تقرير التقييم في وصف الـ PR |
| AC-11 | الواجهة AR/EN من ملفات اللغة، والمسودة بعلامة واضحة، والنص يُعرض نصًا عاديًا | لقطات الشاشة |
| AC-12 | لا اعتمادية جديدة، ولا مزوّد حقيقي، ولا طابور | `git diff` لملفات الاعتماديات فارغ |
| AC-13 | الترحيل يصعد وينزل على PostgreSQL، والـ downgrade يرفض مع وجود سطور ولا يفقد سجل الاستخدام | اختبار PostgreSQL المخصص في §11 (خطوة postgres في CI، `ci.yml:124`)، لأن خطوة migrations لا تنفّذ downgrade |

**التنفيذ في ثلاثة PRs متتالية** (قرار أحمد، 2026-12-20). لا يبدأ التالي قبل دمج السابق، وCodex يراجع كلًا منها:

| PR | النطاق | المعايير |
|---|---|---|
| AI-001a | العقد `core/interfaces/production_insights.py` وتسجيله، وحدود `app/ai` واختبار b13، والعزل بمنظمتين للعقد والمحوّل، والمحوّل `fake`، والتحقق الحتمي من الادعاءات | AC-01، AC-02، AC-03، وجزء العقد من AC-04 وAC-07 |
| AI-001b | الإعدادات لكل منظمة، وصلاحيات `ai:*`، وسجل الاستخدام، والحجز والتسوية، وحد المعدل، والترحيل مع اختبار التراجع، والكناري | AC-05، AC-06، AC-08، AC-09، AC-13، وجزء السجل والإعدادات من AC-04 |
| AI-001c | مسار الـ API، والواجهة AR/EN، وتشغيل خطة التقييم | AC-10، AC-11، وبقية AC-04 وAC-07 |

AC-12 (لا اعتمادية ولا مزوّد حقيقي ولا طابور) يُثبت في كل PR.

**لا يعني قبول AI-001 الإرسال إلى مزوّد حقيقي.** ذلك بعد اعتماد السياسة (§10) وبمهمة مستقلة.

## 13. القرارات المفتوحة لأحمد
1. سياسة البيانات والمزوّد، ومعها إرسال `orders_loss` (§5، §10).
2. السقف الشهري الافتراضي والعملة (§6).
3. مدة الاحتفاظ بسجل الاستخدام (§6).
4. ~~عتبات التقييم (خطة التقييم §4).~~ عمود `fake` معتمد (أحمد، 2026-12-29). عمود المزوّد الحقيقي ما زال مفتوحًا.
5. حد المعدل لكل مستخدم والمهلة (§7.2).
6. إضافة `change_pct` للبطاقات في الحمل (§8.3).
7. `IORP_AI_MAX_OUTPUT_TOKENS`، وحدود المخرج (8 ملاحظات × 4 ادعاءات) (§6.3، §8.1).
