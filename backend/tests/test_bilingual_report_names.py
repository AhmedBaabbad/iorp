"""Actual HTML report builds use document language, independently of the UI context."""
import pytest
from uuid import UUID

from app.commercial.infrastructure.models import Customer
from app.quality.infrastructure.models import NonConformanceReport, QualityCertificate
from app.core.reporting.service import ReportingService
from app.core.request_language import current_lang, language
from tests.procurement.test_procurement import proc
from tests.procurement.test_purchase_orders import order
from tests.shipping.test_shipments import go, ship
from tests.commercial.test_quotation_document import doc_env, create_quote, settle
from tests.commercial.test_customer_reports import env, reports_env, result_env
from tests.quality.test_quality_certificates import cq
from tests.quality.test_quality_specifications import sq
from tests.quality.test_quality_inspections import q
from tests.quality.test_ncr import ncr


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


def test_return_document_uses_live_customer_in_document_language(ship):
    shipment = ship.create()
    for action, data in (("ready", {}), ("dispatch", {}), ("deliver", {"received_by_name": "Receiver"})):
        response = go(ship, shipment, action, **data)
        assert response.status_code == 200, response.text
    returned = ship.client.post("/api/v1/shipping/returns", json={
        "shipment_id": shipment["id"], "reason": "quality_defect",
        "lines": [{"shipment_line_id": shipment["lines"][0]["id"], "quantity": "1"}],
    })
    assert returned.status_code == 201, returned.text
    ship.customer.name_en = "Live return customer"
    ship.customer.name_ar = "عميل المرتجع"
    ship.db.commit()
    service = ReportingService(ship.db, ship.ctx.tenant, lambda _: True, "Reviewer")
    for lang, name, other in (("en", "Live return customer", "عميل المرتجع"), ("ar", "عميل المرتجع", "Live return customer")):
        content, _ = service.generate("shipping.return_note", {"return_id": returned.json()["id"], "lang": lang}, "html")
        text = content.decode() if isinstance(content, bytes) else content
        assert name in text and other not in text and "UCIC Company" not in text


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


@pytest.mark.parametrize("document", ["certificate", "ncr"])
def test_quality_documents_use_live_bilingual_customer(document, request):
    env = request.getfixturevalue("cq" if document == "certificate" else "ncr")
    if document == "certificate":
        record = env.draft(env.measured_check())
        model, identity = QualityCertificate, "certificate_id"
    else:
        record = env.create()
        model, identity = NonConformanceReport, "report_id"
    customer = Customer(organization_id=env.ctx.tenant.organization_id, customer_code="QUALITY-BILINGUAL",
                        name="Saved customer", name_ar="عميل الجودة", name_en="Quality customer")
    env.db.add(customer)
    env.db.flush()
    row = env.db.get(model, UUID(record["id"]))
    row.customer_id = customer.id
    row.customer_name = "Saved customer"
    env.db.commit()
    service = ReportingService(env.db, env.ctx.tenant, lambda _: True, "Reviewer")
    for lang, selected, other in (("en", "Quality customer", "عميل الجودة"), ("ar", "عميل الجودة", "Quality customer")):
        content, _ = service.generate(f"quality.{document}", {identity: record["id"], "lang": lang}, "html")
        text = content.decode() if isinstance(content, bytes) else content
        assert selected in text and other not in text and "Saved customer" not in text


def _bilingual_customer(e, code="BILINGUAL-CUSTOMER"):
    customer = Customer(organization_id=e.ctx.tenant.organization_id, customer_code=code, name="عميل ثنائي",
                        name_ar="عميل ثنائي", name_en="Bilingual customer", sales_owner_user_id=e.user.id)
    e.db.add(customer)
    e.db.commit()
    return customer


def test_customer_reports_print_customer_names_in_the_document_language(reports_env):
    _bilingual_customer(reports_env)
    service = ReportingService(reports_env.db, reports_env.ctx.tenant, lambda _: True, "Reviewer")
    for lang, selected, other in (("en", "Bilingual customer", "عميل ثنائي"), ("ar", "عميل ثنائي", "Bilingual customer")):
        content, _ = service.generate("customers.directory", {"lang": lang}, "html")
        text = content.decode() if isinstance(content, bytes) else content
        assert selected in text and other not in text


def test_customer_summary_for_other_modules_follows_the_request_language(reports_env):
    from app.commercial.infrastructure.lookups import CommercialCustomerLookup
    customer = _bilingual_customer(reports_env, "SUMMARY-CUSTOMER")
    lookup = CommercialCustomerLookup()
    for lang, expected in (("en", "Bilingual customer"), ("ar", "عميل ثنائي")):
        with language(lang):
            summary = lookup.get_customer_summary(reports_env.db, customer.id, customer.organization_id)
            assert summary.customer_name == expected


def test_activity_log_names_customers_in_the_viewer_language(reports_env):
    from app.foundation.infrastructure.models import TenantActivityLog
    customer = _bilingual_customer(reports_env, "AUDIT-CUSTOMER")
    reports_env.db.add(TenantActivityLog(organization_id=customer.organization_id, action="customer.updated", entity_type="customer",
                                         entity_id=customer.id, entity_name="Stored snapshot"))
    reports_env.db.commit()
    reports_env.ctx.auth_user.permissions.update({"foundation:activity_log:read"})
    for lang, expected in (("en", "Bilingual customer"), ("ar", "عميل ثنائي")):
        response = reports_env.client.get("/api/v1/admin/activity-log?entity_type=customer", headers={"X-IORP-Language": lang})
        assert response.status_code == 200, response.text
        names = [row["entity_name"] for row in response.json()["items"] if row["entity_id"] == str(customer.id)]
        assert names == [expected]
