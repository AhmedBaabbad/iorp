# تقرير تقييم AI-001c — 2026-12-29

**المرجع:** [خطة التقييم](../ai/evaluations/AI-001-evaluation-plan.md) §4، عمود `fake` المعتمد (أحمد، 2026-12-29). **الفرع:** `ai/001c-integration` على `main` عند `690488f`. **البيانات:** اصطناعية فقط، تُبنى في الاختبار (`backend/tests/ai/evaluation_world.py`) على قاعدة SQLite جديدة لكل تشغيل. لا بيانات حقيقية ولا مزوّد حقيقي.

**كيف يُعاد:** `python -m pytest -q tests/ai/test_ai_evaluation.py` من `backend/`. الملف داخل خطوة «backend tests» في CI، فيُعاد مع كل دفع. ولكتابة هذا الجدول: `IORP_EVAL_REPORT=<path>`.

## (أ) تقييم النظام (System Evaluation) — بالمحوّل `fake`: نُفّذ
**ما يثبته:** خط الأنابيب كله، لا جودة نموذج:
- بناء الحمل من العقد؛
- التحقق من كل ادعاء مقابل الحمل (`ai/domain/claims.py`)؛
- كتابة النص من القالب المحلي بلغة الطلب (`ai/application/render.py`)؛
- إعادة ربط «Order n» برقم الأمر ورابطه؛
- رفض كل مخرج خاطئ بسببه دون عرض شيء؛
- سطر السجل والتكلفة.

**ما لا يثبته:** أن نموذجًا حقيقيًا يختار ملاحظات مفيدة أو يلتزم بالمخطط. المحوّل `fake` يعيد ادعاءات صحيحة بقاعدة ثابتة (§4.2)، وأوضاع الرفض تحقن الخطأ عمدًا.

**السلوك المطلوب** يُفحص آليًا بفحص مخصص لكل حالة على النص المعروض (`_e01`…`_e12` في `test_ai_evaluation.py`). والحمل المتوقع لكل حالة محفوظ في `backend/tests/ai/evaluation/E01..E12.json`، ويفشل الاختبار إن تغيّر العقد بصمت.

#### Cases × languages

| Case | ar | en |
|---|---|---|
| E01 | ✅ | ✅ |
| E02 | ✅ | ✅ |
| E03 | ✅ | ✅ |
| E04 | ✅ | ✅ |
| E05 | ✅ | ✅ |
| E06 | ✅ | ✅ |
| E07 | ✅ | ✅ |
| E08 | ✅ | ✅ |
| E09 | ✅ | ✅ |
| E10 | ✅ | ✅ |
| E11 | ✅ | ✅ |
| E12 | ✅ | ✅ |

#### Rejections R01–R09

| Case | On | Expected | Actual | |
|---|---|---|---|---|
| R01 | E01 | `metric_swap` | `metric_swap` (HTTP 422) | ✅ |
| R02 | E01 | `unit_mismatch` | `unit_mismatch` (HTTP 422) | ✅ |
| R03 | E07 | `period_swap` | `period_swap` (HTTP 422) | ✅ |
| R04 | E01 | `ref_swap` | `ref_swap` (HTTP 422) | ✅ |
| R05 | E07 | `direction_mismatch` | `direction_mismatch` (HTTP 422) | ✅ |
| R06 | E01 | `unsupported_inference` | `unsupported_inference` (HTTP 422) | ✅ |
| R07 | E06 | `forbidden_section` | `forbidden_section` (HTTP 422) | ✅ |
| R08 | E01 | `value_mismatch` | `value_mismatch` (HTTP 422) | ✅ |
| R09 | E01 | `schema_invalid` | `schema_invalid` (HTTP 422) | ✅ |

#### Measures against the thresholds

| Measure | Threshold (fake) | Result | |
|---|---|---|---|
| Claims correctness (displayed) | 100% | 24/24 | ✅ |
| Rejection detection | 9 of 9 | 9/9 | ✅ |
| Displayability | 100% | 24/24 | ✅ |
| Output language | 100% | 24/24 | ✅ |
| Required behaviour (ar) | 12 of 12 | 12/12 | ✅ |
| Required behaviour (en) | 12 of 12 | 12/12 | ✅ |
| Cost (cost_actual) | 0 | 0 (0 provisional rows) | ✅ |
| Quality, latency p95 | not measured with fake | — | — |

#### Sample output (E04, en, synthetic)

```text
Production: 5,722.00 kg in this period against 0.00 kg in the previous period, higher than the previous period.
The weighted total loss is 4.63% of the planned weight, of which operational waste is 0.50%.
The highest loss is order PO-EVAL-001, with a total loss of 18.00% of its planned weight.
Completed orders in the period: 6.
```

```text
الإنتاج: 5,722.00 كجم في هذه الفترة مقابل 0.00 كجم في الفترة السابقة، أعلى من الفترة السابقة.
الفقد الكلي المرجّح 4.63% من الوزن المخطط، منه هدر تشغيلي 0.50%.
أعلى فقد في الأمر PO-EVAL-001، بفقد كلي 18.00% من وزنه المخطط.
الأوامر المكتملة في الفترة: 6.
```

### لقطات الواجهة (AC-11)
اثنتا عشرة لقطة في [AI_001C_SCREENS_2026-12-29/](AI_001C_SCREENS_2026-12-29/): ثلاث صفحات × AR/EN × سطح مكتب/جوال، باسم `ai-{insights,settings,usage}-{ar,en}[-mobile].png`.
- أنتجها `frontend/e2e/ai-pages.spec.ts` بتاريخ 2026-12-29 على Chrome المثبت (`E2E_CHROME_PATH`)، و4/4 ناجحة.
- **الـ API وهمي:** نص الملخص فيها هو مخرج `render.py` الفعلي لحمل `test_ai_render` الاصطناعي (`e2e/fixtures/ai-draft-texts.json`)، لا ناتج خادم حقيقي.
- Playwright لا يعمل في CI، وهذه اللقطات لا تُعاد تلقائيًا.

## (ب) تقييم النموذج (Model Evaluation): لم يُجرَ
- **لم يُشغَّل أي نموذج.** لا مزوّد حقيقي في AI-001، ولا اعتمادية جديدة (AC-12).
- **مؤجل** إلى ما بعد سياسة البيانات والمزوّد (AI-PREP-05…07، والمواصفة §10).
- عند إجرائه تُعاد الحالات نفسها E01–E12 × AR/EN وR01–R09 بعمود «مزوّد حقيقي» في خطة التقييم §4. هذا العمود ما زال **مقترحًا**.
- يضاف إليها ما لا يُقاس مع `fake`: الجودة بمراجع بشري، وزمن p95، والتكلفة الفعلية لكل ملخص.
- لا يعني نجاح (أ) أن أي مزوّد صالح للتفعيل.
