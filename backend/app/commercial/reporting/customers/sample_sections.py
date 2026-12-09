from app.commercial.domain.customer_names import document_customer_name
from app.core.interfaces.specification_columns import specification_columns
from app.core.specifications import format_spec_value
"""Read-only commercial sample sections, bounded by the report's authorized customer set."""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from app.commercial.infrastructure.models import Customer, Sample, SampleEvaluation, SampleItem
from app.core.interfaces.product_catalog import products
from app.core.reporting.contracts import TableSection
from app.core.units import SYMBOLS
from . import providers
from .queries import LIMIT, bounded


LABELS = {
    'requested': 'مطلوبة', 'in_preparation': 'قيد التحضير', 'delivered': 'تم التسليم',
    'evaluated': 'تم التقييم', 'cancelled': 'ملغاة', 'pending': 'قيد الانتظار',
    'accepted': 'مقبولة', 'rejected': 'مرفوضة', 'needs_modification': 'يحتاج تعديل',
    'partially_accepted': 'مقبولة جزئيًا', 'revised': 'عُدِّل ببند آخر',
    'proceed_to_quote': 'الانتقال لعرض سعر', 'revise_sample': 'مراجعة العينة',
    'close_request': 'إغلاق الطلب', 'further_review': 'مراجعة إضافية',
}


def build_sample_sections(db, tenant, params, selected, customers, tz):
    ar = params.lang == 'ar'
    tr = lambda a, e: a if ar else e
    code = lambda v: str(getattr(v, 'value', v)) if v is not None else ''
    label = lambda v: LABELS.get(code(v), code(v)) if ar else code(v).replace('_', ' ').capitalize()
    unit = lambda v: SYMBOLS.get(v, (v or '—', v or '—'))[0 if ar else 1]
    def day(v):
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).astimezone(tz).date().isoformat()
    def readable(v):
        if v is None: return '—'
        if isinstance(v, bool): return tr('نعم', 'Yes') if v else tr('لا', 'No')
        if isinstance(v, dict) and set(v) == {'min', 'max'}: return format_spec_value(v)
        if isinstance(v, dict): return '\n'.join(f'{k}: {readable(x)}' for k,x in v.items())
        if isinstance(v, list): return '\n'.join(readable(x) for x in v)
        return str(v)

    names = {c.id: document_customer_name(c, params.lang) for c in customers}
    query = select(Sample).join(Customer, Sample.customer_id == Customer.id).where(
        Customer.organization_id == tenant.organization_id, Sample.customer_id.in_(names))
    if params.date_from:
        query = query.where(Sample.request_date >= datetime.combine(params.date_from, time.min, tzinfo=tz).astimezone(timezone.utc))
    if params.date_to:
        query = query.where(Sample.request_date < datetime.combine(params.date_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc))
    if getattr(params, 'product', None): query = query.where(Sample.items.any(SampleItem.product_type == params.product))
    if getattr(params, 'sample_status', None): query = query.where(Sample.status == params.sample_status)
    if getattr(params, 'sample_outcome', None): query = query.where(Sample.final_outcome == params.sample_outcome)
    samples = bounded(db.scalars(query.order_by(Sample.request_date, Sample.id).limit(LIMIT + 1)))
    # One row per sample item (SAMPLES-002): each item has its own product, specification, quantity and outcome.
    items = [(s, i) for s in samples for i in s.items]
    definitions = products(db, tenant.organization_id, {i.product_type for _s, i in items})
    item_code = lambda s, i: f'{s.sample_code} / {i.line_no}'
    sections = []
    def table(key, title, columns, rows, note=None, cards=None):
        if key in selected:
            sections.append(TableSection(key=key, title=tr(*title), columns=[tr(*c) for c in columns],
                rows=[[readable(v) for v in row] for row in bounded(rows)], note=note, cards=cards or []))
    customer = ('العميل','Customer')
    sample_col = ('العينة','Sample')
    counts = Counter(code(s.status) for s in samples)
    totals = defaultdict(Decimal)
    for s, i in items:
        if s.is_sample_requested and i.quantity is not None:
            totals[i.unit] += i.quantity
    cards = [(tr('عدد العينات','Sample count'), str(len(samples)))]
    cards += [(label(k), str(v)) for k,v in sorted(counts.items())]
    cards += [(tr('النتيجة النهائية: ','Final outcome: ')+label(k), str(v)) for k,v in sorted(Counter(code(s.final_outcome) for s in samples).items())]
    cards += [(tr('الكمية المطلوبة','Requested quantity')+' ('+unit(k)+')', str(v)) for k,v in sorted(totals.items(), key=lambda x:x[0] or '')]
    table('samples', ('عينات العملاء','Customer samples'),
        [customer,sample_col,('المنتج','Product'),('تاريخ الطلب','Request date'),('الحالة','Status'),('نتيجة البند','Item outcome'),
         ('النتيجة النهائية للعينة','Final sample outcome'),('الكمية المطلوبة','Requested quantity'),('الوحدة','Unit')],
        [(names[s.customer_id],item_code(s, i),definitions[i.product_type].name(params.lang) if i.product_type in definitions else i.product_type,
          day(s.request_date),label(s.status),label(i.outcome),label(s.final_outcome),
          i.quantity if s.is_sample_requested else None,unit(i.unit) if s.is_sample_requested else '—') for s, i in items],
        tr('النطاق حسب تاريخ طلب العينة. صف لكل بند؛ النتيجة النهائية محسوبة من نتائج البنود. الكميات المطلوبة تشمل الملغاة وليست كميات مسلّمة؛ لا تجمع الوحدات المختلفة.',
           'Period uses sample request date. One row per item; the final outcome is worked out from the items. Requested quantities include cancelled samples and are not delivered quantities; different units are never combined.'), cards)
    if 'sample_properties' in selected:
        columns = specification_columns([i for _s, i in items], definitions, params.lang)
        rows = [(names[s.customer_id], item_code(s, i), *columns.rows[n]) for n, (s, i) in enumerate(items)]
        headers = [customer, sample_col, *[(h, h) for h in columns.headers]]
        if params.audience == 'internal':
            headers.append(('ملاحظات داخلية', 'Internal notes'))
            rows = [(*row, s.notes or '') for row, (s, _i) in zip(rows, items)]
        table('sample_properties', ('مواصفات العينات', 'Sample properties'), headers, rows)
        sections[-1].specification_columns = len(columns.headers)
    if 'sample_evaluations' in selected and params.audience == 'internal':
        by_id = {s.id:s for s in samples}
        evaluations = bounded(db.scalars(select(SampleEvaluation).join(Sample, Sample.id == SampleEvaluation.sample_id)
            .join(Customer, Customer.id == Sample.customer_id).where(Customer.organization_id == tenant.organization_id,
                SampleEvaluation.sample_id.in_(by_id)).order_by(SampleEvaluation.evaluation_date, SampleEvaluation.id).limit(LIMIT + 1)))
        users = providers.identity_factory(db,tenant).user_names([e.evaluated_by_user_id for e in evaluations])
        lines = {i.id: i.line_no for _s, i in items}
        table('sample_evaluations',('تقييمات العينات','Sample evaluations'),
            [customer,sample_col,('تاريخ التقييم','Evaluation date'),('النتيجة','Result'),('الإجراء التالي','Next action'),('قُيّمت بواسطة','Evaluated by'),('التعليقات','Comments')],
            [(names[by_id[e.sample_id].customer_id],f'{by_id[e.sample_id].sample_code} / {lines.get(e.sample_item_id, "—")}',day(e.evaluation_date),label(e.result_status),label(e.next_action),users.get(e.evaluated_by_user_id),e.comments) for e in evaluations],
            tr('جميع تقييمات العينات المطابقة لنطاق تاريخ الطلب، حتى لو كان تاريخ التقييم خارج الفترة.',
               'All evaluations of samples matching the request-date period, including evaluations outside that period.'))
    return sections
