"""Yetkazib berish API — /api/v1/delivery/...

Kassa (taxta, tarix): delivery.view. Buyurtma olish (operator), kuryerga berish, kuryerlar: delivery.manage.
Kuryerning o'zi: delivery.courier — faqat o'z buyurtmalari (/my).
"""
from __future__ import annotations

from datetime import date as date_cls
from typing import Optional

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.events import emit
from core.models import Branch, User
from modules.catalog.models import Product
from modules.pos.models import CashShift, Order, OrderItem, OrderStatus, OrderType, PayMethod

from . import services as svc
from .models import ACTIVE, Courier, CourierState, Delivery, Status, Transport

router = Router(tags=["delivery"])
NOT_FOUND = {"Delivery": "Buyurtma topilmadi.", "Courier": "Kuryer topilmadi.", "Branch": "Filial topilmadi.", "Product": "Taom topilmadi."}
PAY = {"cash": "Naqd", "card": "Karta", "click": "Click", "payme": "Payme"}
SRC = {"call": "Telefon", "pos": "Kassa", "telegram": "Telegram", "site": "Sayt", "app": "Ilova"}


def get_or_404(model, **kw):
    obj = model.objects.filter(**kw).first()
    if obj is None:
        raise HttpError(404, NOT_FOUND.get(model.__name__, "Topilmadi."))
    return obj


def _guard(request, perm: str = "delivery.view"):
    require_module(request, "delivery")
    require_perm(request, perm)


def _ids(request, branch_id: Optional[int]) -> list[int] | None:
    s = request.auth.branch_scope()
    if branch_id:
        if s is not None and branch_id not in s:
            raise HttpError(403, "Bu filial sizga biriktirilmagan.")
        return [branch_id]
    return sorted(s) if s is not None else None


def _in(qs, ids, f: str = "branch_id"):
    return qs if ids is None else qs.filter(**{f"{f}__in": ids})


def _own(request, branch_id) -> None:
    s = request.auth.branch_scope()
    if s is not None and branch_id not in s:
        raise HttpError(403, "Bu filial sizga biriktirilmagan.")


def _min(a, b) -> int:
    return int((a - b).total_seconds() // 60)


def _d(d: Delivery, now=None) -> dict:
    now = now or timezone.now()
    o = d.order
    return {"id": d.pk, "number": o.number, "status": d.status, "status_label": d.get_status_display(),
            "branch": {"id": d.branch_id, "name": d.branch.name} if d.branch else None,
            "address": d.address, "landmark": d.landmark, "name": d.customer_name, "phone": d.customer_phone, "note": d.note,
            "items": [{"name": i.name, "qty": i.qty} for i in o.items.all()], "total": o.total + d.fee, "fee": d.fee,
            "pay_method": d.pay_method, "pay_label": PAY.get(d.pay_method, d.pay_method), "change_from": d.change_from,
            "paid": o.status == OrderStatus.PAID, "source": d.source, "source_label": SRC.get(d.source, d.source),
            "created_at": d.created_at.isoformat(), "promised_at": d.promised_at.isoformat(),
            "age_min": _min(now, d.created_at), "left_min": _min(d.promised_at, now),
            "ready_at": d.ready_at.isoformat() if d.ready_at else None, "picked_at": d.picked_at.isoformat() if d.picked_at else None,
            "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None, "minutes": d.minutes,
            "courier": {"id": d.courier_id, "name": d.courier.name} if d.courier else None, "cancel_reason": d.cancel_reason}


def _c(c: Courier, now, way: dict | None = None, done: dict | None = None) -> dict:
    return {"id": c.pk, "name": c.name, "phone": c.phone, "branch_id": c.branch_id, "branch": c.branch.name, "transport": c.transport,
            "transport_label": c.get_transport_display(), "is_active": c.is_active, "state": c.state, "state_label": c.get_state_display(),
            "since_min": max(0, _min(now, c.state_at)), "back_min": _min(c.back_at, now) if c.back_at else None,
            "orders": (way or {}).get(c.pk, []), "done_today": (done or {}).get(c.pk, 0), "user_id": str(c.user_id) if c.user_id else None}


def _qs():
    return Delivery.objects.select_related("order", "branch", "courier").prefetch_related("order__items")


def _branches(request) -> list[Branch]:
    qs = Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")
    s = request.auth.branch_scope()
    return list(qs if s is None else qs.filter(pk__in=s))


# ------------------------------------------------------------------ kassa taxtasi
@router.get("/meta", auth=auth)
def meta(request):
    _guard(request)
    u = request.auth
    return {"can": {"manage": u.has_perm_code("delivery.manage"), "pay": u.has_perm_code("pos.sell")},
            "branches": [{"id": b.pk, "name": b.name} for b in _branches(request)],
            "transports": [{"code": k, "label": v} for k, v in Transport.choices],
            "pay": [{"code": k, "label": v} for k, v in PAY.items()], "settings": svc.conf(request.tenant)}


@router.get("/board", auth=auth)
def board(request, branch_id: Optional[int] = None):
    _guard(request)
    svc.settle()
    ids = _ids(request, branch_id)
    now, today = timezone.now(), timezone.localdate()
    qs = _in(_qs(), ids)
    active = list(qs.filter(status__in=ACTIVE))
    way: dict = {}
    for d in active:
        if d.status == Status.WAY and d.courier_id:
            way.setdefault(d.courier_id, []).append(d.order.number)
    done = {r["courier_id"]: r["n"] for r in qs.filter(status=Status.DONE, delivered_at__date=today).values("courier_id").annotate(n=Count("id"))}
    couriers = [_c(c, now, way, done) for c in _in(Courier.objects.filter(is_active=True).select_related("branch"), ids)]
    unclosed = qs.filter(status=Status.DONE, order__status=OrderStatus.OPEN).order_by("-delivered_at")[:30]
    return {"now": now.isoformat(), "stats": svc.day_stats(_in(Delivery.objects.all(), ids), today),
            "orders": [_d(d, now) for d in active], "couriers": couriers, "unclosed": [_d(d, now) for d in unclosed]}


@router.get("/history", auth=auth)
def history(request, branch_id: Optional[int] = None, day: Optional[date_cls] = None, q: str = ""):
    _guard(request)
    day = day or timezone.localdate()
    qs = _in(_qs(), _ids(request, branch_id)).filter(status__in=[Status.DONE, Status.CANCELLED]).filter(
        Q(delivered_at__date=day) | Q(status=Status.CANCELLED, updated_at__date=day)).order_by("-delivered_at", "-updated_at")
    q = q.strip()
    if q:
        qs = qs.filter(Q(address__icontains=q) | Q(customer_phone__icontains=q) | Q(customer_name__icontains=q) | Q(courier__name__icontains=q)
                       | Q(order__number__icontains=q))
    now = timezone.now()
    by: dict = {}
    for d in qs:
        if d.status == Status.DONE and d.courier:
            r = by.setdefault(d.courier_id, {"name": d.courier.name, "count": 0, "sum": 0})
            r["count"] += 1
            r["sum"] += d.minutes or 0
    return {"day": day.isoformat(), "stats": svc.day_stats(_in(Delivery.objects.all(), _ids(request, branch_id)), day),
            "rows": [_d(d, now) for d in qs[:200]],
            "couriers": sorted([{"name": r["name"], "count": r["count"], "avg_min": round(r["sum"] / r["count"])} for r in by.values()], key=lambda x: -x["count"])}


# ------------------------------------------------------------------ operator: buyurtma olish
@router.get("/customer", auth=auth)
def customer(request, phone: str):
    """Telefon bo'yicha: ismi va oldingi manzillari (operator qayta so'ramasin)."""
    _guard(request, "delivery.manage")
    p = svc.clean_phone(phone)
    if not p:
        return {"phone": "", "name": "", "addresses": [], "orders": 0}
    rows = list(Delivery.objects.filter(customer_phone=p).order_by("-created_at").values("address", "landmark", "customer_name")[:40])
    seen, addr = set(), []
    for r in rows:
        k = r["address"].lower()
        if k not in seen and len(addr) < 4:
            seen.add(k)
            addr.append({"address": r["address"], "landmark": r["landmark"]})
    name = next((r["customer_name"] for r in rows if r["customer_name"]), "")
    if not name and request.tenant.module_enabled("crm"):
        from modules.crm.models import Customer
        c = Customer.objects.filter(phone=p).first()
        name = c.name if c else ""
    return {"phone": p, "name": name, "addresses": addr, "orders": len(rows)}


class ItemIn(Schema):
    product_id: int
    qty: int = 1


class OrderIn(Schema):
    branch_id: int
    phone: str
    name: str = ""
    address: str
    landmark: str = ""
    note: str = ""
    pay_method: str = "cash"
    change_from: int = 0
    items: list[ItemIn]


@router.post("/orders", auth=auth)
def create(request, data: OrderIn):
    """Operator telefon orqali buyurtma oladi: kassada ochiq buyurtma + yetkazish yozuvi; oshxona ekraniga o'zi tushadi."""
    _guard(request, "delivery.manage")
    _own(request, data.branch_id)
    b = get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    phone = svc.clean_phone(data.phone)
    if not phone:
        raise HttpError(400, "Mijoz telefonini to'liq yozing.")
    if len(data.address.strip()) < 5:
        raise HttpError(400, "Manzilni yozing: ko'cha, uy, mo'ljal.")
    if not data.items:
        raise HttpError(400, "Buyurtma bo'sh — taom tanlang.")
    if data.pay_method not in PAY:
        raise HttpError(400, "To'lov usuli noto'g'ri.")
    with transaction.atomic():
        shift = CashShift.objects.filter(closed_at__isnull=True, branch=b).first()
        o = Order.objects.create(branch=b, shift=shift, type=OrderType.DELIVERY, customer_phone=phone, customer_name=data.name.strip()[:80],
                                 note=data.note.strip()[:200], cashier=request.auth, source="call")
        for it in data.items:
            p = get_or_404(Product, pk=it.product_id, deleted_at__isnull=True)
            if p.in_stop_list:
                raise HttpError(400, f"«{p.name.get('uz')}» hozir yo'q (stop-list).")
            OrderItem.objects.create(order=o, product=p, name=p.name.get("uz") or str(p), qty=max(1, min(99, it.qty)), price=p.price, cost=p.cost)
        o.recalc()
        o.save()
        d = svc.make(request.tenant, o, address=data.address, landmark=data.landmark, note=data.note, pay_method=data.pay_method,
                     change_from=data.change_from, source="call", operator=request.auth)
        record(request, "create", d)
        emit("pos.order_created", {"order_id": o.pk, "number": o.number, "total": o.total, "_tenant": request.tenant}, tenant=request.tenant)
    return _d(_qs().get(pk=d.pk))


# ------------------------------------------------------------------ harakatlar
def _delivery(request, did: int) -> Delivery:
    d = _qs().filter(pk=did).first()
    if d is None:
        raise HttpError(404, NOT_FOUND["Delivery"])
    if d.branch_id:
        _own(request, d.branch_id)
    return d


def _out(did: int) -> dict:
    return _d(_qs().get(pk=did))


@router.post("/orders/{int:did}/ready", auth=auth)
def ready(request, did: int):
    _guard(request, "delivery.manage")
    svc.set_ready(_delivery(request, did))
    return _out(did)


class AssignIn(Schema):
    courier_id: int


@router.post("/orders/{int:did}/assign", auth=auth)
def assign(request, did: int, data: AssignIn):
    _guard(request, "delivery.manage")
    d = _delivery(request, did)
    c = get_or_404(Courier, pk=data.courier_id)
    _own(request, c.branch_id)
    with transaction.atomic():
        svc.assign(d, c, request.tenant)
    return _out(did)


@router.post("/orders/{int:did}/unassign", auth=auth)
def unassign(request, did: int):
    _guard(request, "delivery.manage")
    svc.unassign(_delivery(request, did), request.tenant)
    return _out(did)


@router.post("/orders/{int:did}/done", auth=auth)
def done(request, did: int):
    _guard(request, "delivery.manage")
    svc.done(_delivery(request, did), request.tenant)
    return _out(did)


class CancelIn(Schema):
    reason: str = ""


@router.post("/orders/{int:did}/cancel", auth=auth)
def cancel(request, did: int, data: CancelIn):
    """Yetkazish bekor qilinadi; kassadagi buyurtma ham (hali to'lanmagan bo'lsa) bekor bo'ladi."""
    _guard(request, "delivery.manage")
    d = _delivery(request, did)
    if len(data.reason.strip()) < 3:
        raise HttpError(400, "Bekor qilish sababini yozing.")
    with transaction.atomic():
        svc.cancel(d, data.reason, request.tenant)
        o = d.order
        if o.status == OrderStatus.OPEN:
            o.status, o.cancelled_at, o.cancel_reason = OrderStatus.CANCELLED, timezone.now(), data.reason.strip()[:200]
            o.save()
            emit("pos.order_cancelled", {"order_id": o.pk, "number": o.number, "_tenant": request.tenant}, tenant=request.tenant)
        record(request, "cancel", d, after={"reason": data.reason})
    return _out(did)


class CloseIn(Schema):
    payment_method: str


@router.post("/orders/{int:did}/close", auth=auth)
def close(request, did: int, data: CloseIn):
    """Chekni yopish: to'lov kassadagi oddiy yo'l bilan belgilanadi (ombor, moliya, bonus — hammasi odatdagidek)."""
    _guard(request, "delivery.manage")
    d = _delivery(request, did)
    if d.order.status != OrderStatus.OPEN:
        raise HttpError(400, "Bu chek allaqachon yopilgan.")
    if data.payment_method not in PayMethod.values:
        raise HttpError(400, "To'lov usuli noto'g'ri.")
    from modules.pos.api import PayIn, pay_order
    pay_order(request, d.order_id, PayIn(payment_method=data.payment_method))
    return _out(did)


# ------------------------------------------------------------------ kuryerlar
@router.get("/couriers", auth=auth)
def couriers(request, branch_id: Optional[int] = None):
    _guard(request)
    now = timezone.now()
    return [_c(c, now) for c in _in(Courier.objects.select_related("branch"), _ids(request, branch_id)).order_by("-is_active", "name")]


class CourierIn(Schema):
    name: str
    phone: str = ""
    branch_id: int
    transport: str = "moto"
    is_active: bool = True


def _save_courier(request, c: Courier, data: CourierIn) -> Courier:
    _own(request, data.branch_id)
    name = data.name.strip()[:80]
    if len(name) < 2:
        raise HttpError(400, "Kuryer ismini yozing.")
    c.name, c.branch = name, get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    c.phone = svc.clean_phone(data.phone)
    c.transport = data.transport if data.transport in Transport.values else Transport.MOTO
    if not data.is_active and c.pk and c.deliveries.filter(status=Status.WAY).exists():
        raise HttpError(400, f"{c.name} da yo'ldagi buyurtma bor — avval uni yoping.")
    c.is_active = data.is_active
    if not c.is_active:
        c.state = CourierState.OFF
    # telefon raqami xodimniki bilan bir xil bo'lsa — o'sha xodimga bog'lanadi (kuryer o'z sahifasini ko'radi)
    if c.phone and not c.user_id:
        u = User.objects.filter(phone=c.phone, is_active=True).first()
        if u and not Courier.objects.filter(user=u).exclude(pk=c.pk).exists():
            c.user = u
    c.save()
    return c


@router.post("/couriers", auth=auth)
def courier_add(request, data: CourierIn):
    _guard(request, "delivery.manage")
    c = _save_courier(request, Courier(), data)
    record(request, "create", c)
    return _c(Courier.objects.select_related("branch").get(pk=c.pk), timezone.now())


@router.put("/couriers/{int:cid}", auth=auth)
def courier_edit(request, cid: int, data: CourierIn):
    _guard(request, "delivery.manage")
    c = get_or_404(Courier, pk=cid)
    _own(request, c.branch_id)
    _save_courier(request, c, data)
    return _c(Courier.objects.select_related("branch").get(pk=c.pk), timezone.now())


class StateIn(Schema):
    state: str


@router.post("/couriers/{int:cid}/state", auth=auth)
def courier_state(request, cid: int, data: StateIn):
    _guard(request, "delivery.manage")
    c = get_or_404(Courier, pk=cid)
    _own(request, c.branch_id)
    svc.set_state(c, data.state, request.tenant)
    return _c(Courier.objects.select_related("branch").get(pk=c.pk), timezone.now())


# ------------------------------------------------------------------ kuryerning o'zi
def _me(request) -> Courier:
    require_module(request, "delivery")
    require_perm(request, "delivery.courier")
    c = Courier.objects.select_related("branch").filter(user=request.auth, is_active=True).first()
    if c is None:
        raise HttpError(404, "Siz kuryerlar ro'yxatida yo'qsiz. Rahbarga ayting — telefon raqamingiz bilan qo'shadi.")
    return c


def _my(c: Courier) -> dict:
    svc.settle()
    c.refresh_from_db()
    now, today = timezone.now(), timezone.localdate()
    mine = _qs().filter(courier=c)
    ahead = Courier.objects.filter(branch_id=c.branch_id, is_active=True, state=CourierState.QUEUE, state_at__lt=c.state_at).count() if c.state == CourierState.QUEUE else None
    done_ = list(mine.filter(status=Status.DONE, delivered_at__date=today).order_by("-delivered_at"))
    return {"courier": _c(c, now), "queue_pos": ahead + 1 if ahead is not None else None,
            "orders": [_d(d, now) for d in mine.filter(status=Status.WAY).order_by("promised_at")],
            "done": [_d(d, now) for d in done_[:20]], "done_count": len(done_),
            "avg_min": round(sum(d.minutes or 0 for d in done_) / len(done_)) if done_ else None}


@router.get("/my", auth=auth)
def my(request):
    require_module(request, "delivery")
    require_perm(request, "delivery.courier")
    c = Courier.objects.select_related("branch").filter(user=request.auth, is_active=True).first()
    if c is None:                      # rahbar ochsa yoki kuryer hali ro'yxatga qo'shilmagan bo'lsa — xato emas, tushuntirish
        return {"courier": None, "queue_pos": None, "orders": [], "done": [], "done_count": 0, "avg_min": None}
    return _my(c)


@router.post("/my/state", auth=auth)
def my_state(request, data: StateIn):
    c = _me(request)
    svc.set_state(c, data.state, request.tenant)
    return _my(c)


@router.post("/my/orders/{int:did}/done", auth=auth)
def my_done(request, did: int):
    c = _me(request)
    d = _qs().filter(pk=did, courier=c).first()
    if d is None:
        raise HttpError(404, "Bu buyurtma sizda emas.")
    svc.done(d, request.tenant)
    return _my(c)
