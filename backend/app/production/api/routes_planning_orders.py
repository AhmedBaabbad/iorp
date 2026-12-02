from uuid import UUID
from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from app.dependencies import get_current_tenant, get_db, get_customer_lookup, require_permission
from app.production.domain import permissions as P
from app.production.api.planning_schemas import (
    AllocationInput, AllocationQuantityUpdate, EligibleDemandItem, EligibleOrder, PlanningOrderCreate, PlanningOrderRead, PlanningPreviewRequest, ReleaseRequest,
)
from app.production.application.allocation_service import AllocationLifecycleService, demand_quantity_summary
from app.production.api.order_views import permission_check, with_lifecycle
from app.production.application.planning_order_service import PlanningOrderService
from app.production.application.services import ProductionOrderService
from app.production.domain.compatibility import AllocationError, DemandItemCompatibilityChecker


class PlanningRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def handle(request):
            try:
                return await handler(request)
            except AllocationError as exc:
                return JSONResponse(status_code=exc.status, content={"detail": {"code": exc.code, **exc.detail}})
            except RequestValidationError:
                return JSONResponse(status_code=400, content={"detail": {"code": "INVALID_ALLOCATION_REQUEST"}})
        return handle


router = APIRouter(route_class=PlanningRoute, tags=["production-planning"])


def compatibility_checker():
    return DemandItemCompatibilityChecker()


@router.post("/planning/create-production-order", status_code=201, response_model=PlanningOrderRead,
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE)), Depends(require_permission(P.ORDERS_CREATE))])
def create(payload: PlanningOrderCreate, db=Depends(get_db), tenant=Depends(get_current_tenant),
           customers=Depends(get_customer_lookup), checker=Depends(compatibility_checker), can=Depends(permission_check)):
    order = PlanningOrderService(db, tenant, checker).create_order_from_planning(payload)
    return with_lifecycle(order, db, tenant, customers, can)


@router.post("/planning/preview-production-order",
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE))])
def preview(payload: PlanningPreviewRequest, db=Depends(get_db), tenant=Depends(get_current_tenant),
            customers=Depends(get_customer_lookup), checker=Depends(compatibility_checker)):
    """How the selected allocations would be arranged into order lines; writes nothing."""
    result = PlanningOrderService(db, tenant, checker).preview(payload.allocations)
    for line in result["lines"]:
        for entry in line["allocations"]:
            customer = customers.get_customer_summary(db, entry["customer_id"], tenant.organization_id)
            entry["customer_name"] = customer.customer_name if customer else None
    return result


@router.get("/planning/eligible-orders", response_model=list[EligibleOrder],
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE))])
def eligible_orders(demand_item_id: UUID, db=Depends(get_db), tenant=Depends(get_current_tenant), checker=Depends(compatibility_checker)):
    """Open production orders (draft, released, in progress, on hold) this demand item may be added to."""
    return PlanningOrderService(db, tenant, checker).eligible_orders(demand_item_id)


@router.get("/orders/{order_id}/eligible-demand-items", response_model=list[EligibleDemandItem],
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE))])
def eligible_demand_items(order_id: UUID, search: str = Query(default="", max_length=60), limit: int = Query(default=20, ge=1, le=50),
                          db=Depends(get_db), tenant=Depends(get_current_tenant), customers=Depends(get_customer_lookup),
                          checker=Depends(compatibility_checker)):
    """Demand items this open order may take, searched on the server (demand number or customer), at most `limit`."""
    return PlanningOrderService(db, tenant, checker).eligible_demand_items(order_id, customers, search.strip(), limit)


@router.post("/orders/{order_id}/allocations", response_model=PlanningOrderRead,
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE))])
def add_allocation(order_id: UUID, payload: AllocationInput, db=Depends(get_db), tenant=Depends(get_current_tenant),
                   customers=Depends(get_customer_lookup), checker=Depends(compatibility_checker), can=Depends(permission_check)):
    order = PlanningOrderService(db, tenant, checker).add_allocation(order_id, payload)
    return with_lifecycle(order, db, tenant, customers, can)


@router.patch("/allocations/{allocation_id}", response_model=PlanningOrderRead,
    dependencies=[Depends(require_permission(P.PLANNING_ALLOCATE))])
def change_allocation(allocation_id: UUID, payload: AllocationQuantityUpdate, db=Depends(get_db), tenant=Depends(get_current_tenant),
                      customers=Depends(get_customer_lookup), can=Depends(permission_check)):
    order = PlanningOrderService(db, tenant).change_allocation(allocation_id, payload.allocated_quantity)
    return with_lifecycle(order, db, tenant, customers, can)


@router.post("/allocations/{allocation_id}/complete", response_model=PlanningOrderRead,
    dependencies=[Depends(require_permission(P.ORDERS_MANAGE_ITEMS))])
def complete_allocation(allocation_id: UUID, db=Depends(get_db), tenant=Depends(get_current_tenant),
                        customers=Depends(get_customer_lookup), can=Depends(permission_check)):
    """Confirms an item of an open order as finished; final (it is not reopened)."""
    allocation = AllocationLifecycleService(db, tenant).complete_allocation(allocation_id)
    order = ProductionOrderService(db).get_production_order(tenant, allocation.production_order_id)
    return with_lifecycle(order, db, tenant, customers, can)


@router.get("/orders/{order_id}", response_model=PlanningOrderRead,
    dependencies=[Depends(require_permission(P.ORDERS_READ))])
def detail(order_id: UUID, db=Depends(get_db), tenant=Depends(get_current_tenant), customers=Depends(get_customer_lookup), can=Depends(permission_check)):
    order = ProductionOrderService(db).get_production_order(tenant, order_id)
    if order is None:
        raise AllocationError("PRODUCTION_ORDER_NOT_FOUND", 404)
    return with_lifecycle(order, db, tenant, customers, can)


@router.post("/allocations/{allocation_id}/release",
    dependencies=[Depends(require_permission(P.PLANNING_RELEASE_ALLOCATION))])
def release_allocation(allocation_id: UUID, payload: ReleaseRequest, db=Depends(get_db), tenant=Depends(get_current_tenant)):
    allocation = AllocationLifecycleService(db, tenant).release_allocation(allocation_id, payload.reason)
    return {
        "allocation": dict(id=allocation.id, production_order_id=allocation.production_order_id,
            production_order_number=allocation.production_order_number, production_demand_id=allocation.production_demand_id,
            production_demand_item_id=allocation.production_demand_item_id, allocated_quantity=allocation.allocated_quantity,
            unit=allocation.unit, status=allocation.status, created_at=allocation.created_at, created_by_user_id=allocation.created_by_user_id,
            released_at=allocation.released_at, released_by_user_id=allocation.released_by_user_id, release_reason=allocation.release_reason),
        "demand": demand_quantity_summary(allocation.demand),
    }
