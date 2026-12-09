from fastapi import HTTPException
from sqlalchemy import select
from app.commercial.infrastructure.contact_models import CustomerContact,CustomerSite
from app.core.contact_records import view
from app.core.location_fields import city_text


class CustomerDeliveryProvider:
    def matching_customer_ids(self, db, org, text):
        from app.commercial.infrastructure.models import Customer

        return list(db.scalars(select(Customer.id).where(
            Customer.organization_id == org,
            Customer.name_ar.icontains(text, autoescape=True) | Customer.name_en.icontains(text, autoescape=True),
        )))

    def localized_names(self, db, org, customer_ids, lang):
        from app.commercial.infrastructure.models import Customer

        rows = db.execute(select(Customer.id, Customer.name_ar, Customer.name_en).where(
            Customer.organization_id == org, Customer.id.in_(customer_ids),
        ))
        result = {}
        for customer_id, arabic, english in rows:
            preferred, fallback = (english, arabic) if lang == "en" else (arabic, english)
            if name := (preferred or "").strip() or (fallback or "").strip():
                result[customer_id] = name
        return result

    def customer_name(self, db, org, customer_id):
        from app.commercial.infrastructure.models import Customer

        from app.commercial.domain.customer_names import document_customer_name
        from app.core.request_language import current_lang

        row = db.scalar(select(Customer).where(Customer.organization_id == org, Customer.id == customer_id))
        return document_customer_name(row, current_lang()) if row else None

    def query(self,org,customer_id,kind):
        if kind not in ('contacts','sites'):raise HTTPException(404,'DIRECTORY_UNKNOWN')
        m=CustomerContact if kind=='contacts' else CustomerSite
        return m,select(m).where(m.organization_id==org,m.customer_id==customer_id,m.active.is_(True))

    def options(self,db,org,customer_id,kind,search=''):
        m,q=self.query(org,customer_id,kind)
        return [view(r) for r in db.scalars(q.where(m.name.icontains(search,autoescape=True)).order_by(m.is_default.desc(),m.name,m.id).limit(50))]

    def default(self,db,org,customer_id,kind):
        m,q=self.query(org,customer_id,kind)
        row=db.scalar(q.where(m.is_default.is_(True)).order_by(m.id).limit(1))
        return view(row) if row else None

    def resolve(self,db,org,customer_id,kind,record_id):
        m,q=self.query(org,customer_id,kind)
        row=db.scalar(q.where(m.id==record_id))
        if not row:raise HTTPException(422,'CUSTOMER_DELIVERY_RECORD_UNAVAILABLE')
        result=view(row)
        if kind=='sites': result['city']=city_text(row.city,row.city_other)
        return result

    def add(self,db,tenant,customer_id,kind,payload):
        """A contact or site added while preparing a shipment: never made the customer's default from there."""
        from app.commercial.infrastructure.models import Customer
        from app.commercial.application.customer_directory import save_record
        self.query(tenant.organization_id,customer_id,kind)
        customer=db.scalar(select(Customer).where(Customer.organization_id==tenant.organization_id,Customer.id==customer_id).with_for_update())
        if not customer:raise HTTPException(404,'CUSTOMER_NOT_FOUND')
        payload={key:value for key,value in dict(payload).items() if key not in ('is_default','active','version')}
        return save_record(db,tenant,customer,kind,payload)
