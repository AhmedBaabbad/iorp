"""Actual HTML report builds use document language, independently of the UI context."""
import pytest
from app.core.reporting.service import ReportingService
from app.core.request_language import current_lang, language
from tests.procurement.test_procurement import proc
from tests.procurement.test_purchase_orders import order
from tests.shipping.test_shipments import ship
from tests.commercial.test_quotation_document import doc_env, create_quote, settle
from tests.commercial.test_customer_reports import env, reports_env, result_env
from tests.quality.test_quality_certificates import cq
from tests.quality.test_quality_specifications import sq
from tests.quality.test_quality_inspections import q


def bilingual(e):
    e.user.full_name='اسم عربي'
    e.user.full_name_en='English Display Name'
    e.db.commit()


def assert_languages(e, key, params):
    bilingual(e)
    for lang, expected in [('en','English Display Name'),('ar','اسم عربي')]:
        ui='ar' if lang=='en' else 'en'
        with language(ui):
            content,_=ReportingService(e.db,e.ctx.tenant,lambda _:True,'Obsolete snapshot').generate(key,{**params,'lang':lang},'html')
            text=content.decode() if isinstance(content,bytes) else content
            assert expected in text
            assert 'Obsolete snapshot' not in text
            assert current_lang()==ui


@pytest.mark.parametrize('key',['production.orders_summary','quality.checks_summary','quality.corrective_actions','customers.directory'])
def test_summary_report_families_use_document_language(proc,key):
    assert_languages(proc,key,{})


def test_purchase_order_and_receipt_documents_use_document_language(proc):
    supplier,material=proc.supplier(),proc.material()
    po=order(proc,supplier,material)
    receipt=proc.receipt(supplier,material)
    response=proc.client.post(f"/api/v1/procurement/receipts/{receipt['id']}/receive")
    assert response.status_code == 200, response.text
    assert_languages(proc,'procurement.purchase_order',{'order_id':po['id']})
    assert_languages(proc,'procurement.goods_receipt',{'receipt_id':receipt['id']})


def test_delivery_note_uses_document_language(ship):
    row=ship.create()
    assert_languages(ship,'shipping.delivery_note',{'shipment_id':row['id']})


def test_quotation_uses_document_language(doc_env):
    settle(doc_env)
    quote=create_quote(doc_env)
    assert_languages(doc_env,'customers.quotation',{'quote_id':quote['id']})


def test_certificate_inspector_prefers_live_localized_name_over_snapshot(cq):
    check=cq.measured_check()
    certificate=cq.draft(check)
    assert_languages(cq,'quality.certificate',{'certificate_id':certificate['id']})
    response=cq.client.get('/api/v1/quality/quality-certificates/'+certificate['id'],headers={'X-IORP-Language':'en'})
    assert response.status_code == 200, response.text
    assert response.json()['inspector_name']=='English Display Name'
