from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.deps import current_user, get_ctx, get_db
from api.serialize import order_out, service_out
from platform_core.access import permissions_of
from platform_core.catalog import accepting_jobs
from platform_core.credits import balance, grant, owner_for_user
from platform_core.errors import PlatformError
from platform_core.models import Order, OrderLine, Service, User
from platform_core.payments import DemoCheckout
from platform_core.runtime import AppContext
from platform_core.audit import audit

router = APIRouter(prefix="/api", tags=["catalog"])


class OrderLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    service_code: str
    quantity: int = Field(ge=1, le=100)


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[OrderLineIn] = Field(min_length=1, max_length=20)


@router.get("/public/catalog")
def public_catalog(ctx: AppContext = Depends(get_ctx)):
    """Service list for the welcome page. No sign-in required."""
    config = ctx.read_config()
    services = []
    for item in config.services:
        if not item.enabled:
            continue
        services.append(
            {
                "code": item.code,
                "display_name": item.display_name,
                "description": " ".join(item.description.split()),
                "price": item.price,
                "estimated_minutes": item.estimated_minutes,
                "ai": item.ai,
                "actions": list(item.actions),
                "input": item.input,
            }
        )
    services.sort(key=lambda row: row["display_name"])
    delivery = config.delivery
    app = delivery.consumer_app
    return {
        "product_name": "Standard Genetics Reporting",
        "tagline": "Partners run analyses in the portal; customers open finished reports in the app.",
        "services": services,
        "delivery": {
            "partner_contact_email": delivery.partner_contact_email,
            "partner_contact_note": " ".join(delivery.partner_contact_note.split()),
            "consumer_app": {
                "label": app.label,
                "landing_url": app.landing_url,
                "ios_url": app.ios_url,
                "android_url": app.android_url,
            },
            "checkout": config.features.checkout,
        },
    }


@router.get("/catalog")
def catalog(
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),
    ctx: AppContext = Depends(get_ctx),
):
    rows = db.scalars(select(Service).where(Service.active_in_config.is_(True), Service.enabled.is_(True))).all()
    rows.sort(key=lambda item: item.display_name)
    descriptions = {item.code: " ".join(item.description.split()) for item in ctx.read_config().services}
    payload = []
    for row in rows:
        item = service_out(row)
        item["description"] = descriptions.get(row.code, "")
        payload.append(item)
    return {"services": payload}


@router.get("/wallet")
def wallet(user: User = Depends(current_user), db: Session = Depends(get_db)):
    owner_type, owner_id = owner_for_user(user)
    services = db.scalars(select(Service).where(Service.active_in_config.is_(True))).all()
    services.sort(key=lambda item: item.display_name)
    return {
        "owner_type": owner_type,
        "owner_id": owner_id,
        "balances": [
            {
                "service_code": service.code,
                "display_name": service.display_name,
                "balance": balance(db, owner_type, owner_id, service.code),
                "accepting_jobs": accepting_jobs(service),
            }
            for service in services
        ],
    }


@router.post("/orders")
def create_order(
    payload: OrderIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    ctx: AppContext = Depends(get_ctx),
):
    if "orders.create" not in permissions_of(user):
        raise PlatformError(403, "You do not have permission for this action.")
    mode = ctx.config.features.checkout
    if mode == "off":
        raise PlatformError(
            501,
            "Self-serve purchase is not ready yet. Reach out to an admin for more runs.",
        )
    if mode != "demo":
        raise PlatformError(501, "A payment provider is not configured.")
    codes = [line.service_code for line in payload.lines]
    if len(codes) != len(set(codes)):
        raise PlatformError(400, "List each service once on an order.")
    owner_type, owner_id = owner_for_user(user)
    priced: list[tuple[Service, int]] = []
    total = 0
    for line in payload.lines:
        service = db.get(Service, line.service_code)
        if service is None or not service.active_in_config or not service.enabled:
            raise PlatformError(404, f"Service '{line.service_code}' is not for sale.")
        priced.append((service, line.quantity))
        total += service.price * line.quantity
    reference = DemoCheckout().charge(total)
    order = Order(
        owner_type=owner_type,
        owner_id=owner_id,
        created_by_user_id=user.id,
        status="completed",
        total_amount=total,
        payment_reference=reference,
    )
    db.add(order)
    db.flush()
    line_rows: list[OrderLine] = []
    for service, quantity in priced:
        row = OrderLine(order_id=order.id, service_code=service.code, quantity=quantity, unit_price=service.price)
        db.add(row)
        line_rows.append(row)
        grant(
            db,
            owner_type=owner_type,
            owner_id=owner_id,
            service_code=service.code,
            quantity=quantity,
            actor_id=user.id,
            note=f"Order {order.id}",
        )
    audit(
        db,
        actor_id=user.id,
        action="order.create",
        entity_type="order",
        entity_id=order.id,
        detail={"total_amount": total},
    )
    return order_out(order, line_rows)


@router.get("/orders")
def list_orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    owner_type, owner_id = owner_for_user(user)
    orders = db.scalars(
        select(Order)
        .where(Order.owner_type == owner_type, Order.owner_id == owner_id)
        .order_by(Order.created_at.desc())
        .limit(100)
    ).all()
    payload = []
    for order in orders:
        lines = db.scalars(select(OrderLine).where(OrderLine.order_id == order.id)).all()
        payload.append(order_out(order, lines))
    return {"orders": payload}
