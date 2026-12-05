"""v66: internet uzilganda kassa ishlashda davom etadi.

Kassa (brauzer yoki Windows dasturi) internet yo'qligida chekni o'zida saqlaydi va internet qaytgach shu yerga yuboradi.
Har chekda qurilma bergan yagona `client_id` bor — bir chek ikki marta kelsa ham bitta yoziladi.

Narx: chek qaysi narxda sotilgan bo'lsa, shu narx yoziladi (kassada eski menyu turgan bo'lishi mumkin).
Narx hozirgidan arzon bo'lsa — farq «Yo'qotishlar nazorati»ga chegirma bo'lib tushadi (sababi: «Oflayn: eski narxda»).
Stop-list tekshirilmaydi — taom allaqachon sotilgan. Ombor, moliya, bonus — odatdagi `pos.order_paid` hodisasi orqali.
Oshxona ekraniga va zal xaritasiga oflayn chek tushmaydi (u allaqachon tayyorlangan va berilgan).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from django.db import transaction
from django.utils import timezone
from ninja import Schema

from core.audit import record
from core.events import emit
from core.models import Branch
from modules.catalog.models import Product

from . import control
from .models import CashShift, EventKind, Order, OrderItem, OrderStatus, OrderType, PayMethod

MAX_AGE = timedelta(days=7)          # bundan eski chek qabul qilinmaydi (qurilma soati xato bo'lishi mumkin)
SOURCES = {"pos", "uzum", "yandex"}   # oflayn kassadan keladigan manbalar


class OffItem(Schema):
    product_id: Optional[int] = None
    name: str = ""
    qty: int = 1
    price: Optional[int] = None


class OffOrder(Schema):
    client_id: str
    created_at: datetime
    items: list[OffItem]
    payment_method: str
    type: str = OrderType.TAKEAWAY
    branch_id: Optional[int] = None
    shift_id: Optional[int] = None
    table_no: str = ""
    customer_phone: str = ""
    note: str = ""
    discount: int = 0
    discount_reason: str = ""
    source: str = "pos"
    local_no: str = ""
    total: int = 0
    cashier_id: Optional[str] = None


class SyncIn(Schema):
    orders: list[OffOrder]


def _when(dt: datetime) -> datetime:
    now = timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return max(now - MAX_AGE, min(dt, now))


def _shift(d: OffOrder) -> Optional[CashShift]:
    if d.shift_id:
        s = CashShift.objects.filter(pk=d.shift_id).first()
        if s and (not d.branch_id or s.branch_id in (None, d.branch_id)):
            return s
    qs = CashShift.objects.filter(closed_at__isnull=True)
    return (qs.filter(branch_id=d.branch_id).first() if d.branch_id else None) or qs.first()


def _paid_event(o: Order, tenant, offline: bool = True) -> None:
    emit("pos.order_paid", {
        "order_id": o.pk, "number": o.number, "total": o.total, "cost_total": o.cost_total,
        "payment_method": o.payment_method, "branch_id": o.branch_id, "customer_phone": o.customer_phone, "offline": offline,
        "items": [{"product_id": i.product_id, "name": i.name, "qty": i.qty, "price": i.price} for i in o.items.all()],
        "_tenant": tenant,
    }, tenant=tenant)


def sync_one(request, d: OffOrder) -> dict:
    cid = (d.client_id or "").strip()[:40]
    out = {"client_id": cid, "local_no": d.local_no}
    if len(cid) < 8:
        return {**out, "ok": False, "error": "Chek belgisi noto'g'ri"}
    if d.payment_method not in PayMethod.values:
        return {**out, "ok": False, "error": "Noto'g'ri to'lov usuli"}
    tenant = request.tenant
    # chekni boshqa kassir urgan bo'lsa (u chiqib ketgan) — faqat rahbar uning nomidan yuboradi, aks holda o'sha kassir kirguncha kutadi
    cashier = request.auth
    if d.cashier_id and str(d.cashier_id) != str(request.auth.pk):
        from core.models import User
        if not (request.auth.has_perm_code("pos.shift") or request.auth.access_level() >= 60):
            return {**out, "ok": False, "retry": True, "error": "Bu chekni boshqa kassir urgan — u yoki rahbar kirganda yuboriladi"}
        try:
            cashier = User.objects.filter(pk=d.cashier_id).first() or request.auth
        except Exception:                    # noto'g'ri belgi
            cashier = request.auth
    with transaction.atomic():
        ex = Order.objects.select_for_update().filter(client_id=cid).first()
        if ex:
            # internet so'rov o'rtasida uzilgan: chek yaratilgan, lekin to'lov yozilmay qolgan
            if ex.status == OrderStatus.OPEN:
                ex.status, ex.payment_method, ex.paid_at = OrderStatus.PAID, d.payment_method, _when(d.created_at)
                ex.save()
                record(request, "pay", ex, after={"total": ex.total, "method": ex.payment_method, "offline": True})
                _paid_event(ex, tenant)
            return {**out, "ok": True, "dup": True, "id": ex.pk, "number": ex.number}
        lines = [it for it in d.items if it.qty > 0 and (it.product_id or it.name.strip())]
        if not lines:
            return {**out, "ok": False, "error": "Chek bo'sh"}
        at = _when(d.created_at)
        shift = _shift(d)
        branch_id = d.branch_id or (shift.branch_id if shift else None) \
            or Branch.objects.filter(deleted_at__isnull=True, is_active=True).values_list("id", flat=True).first()
        kind = d.type if d.type in (OrderType.DINE_IN, OrderType.TAKEAWAY) else OrderType.TAKEAWAY
        note = " · ".join(x for x in [f"Oflayn chek {d.local_no}".strip(), d.note.strip()] if x)[:200]
        o = Order(client_id=cid, branch_id=branch_id, shift=shift, type=kind, table_no=d.table_no[:12],
                  customer_phone=d.customer_phone[:20], note=note, cashier=cashier,
                  source=d.source if d.source in SOURCES else "pos", discount=max(0, int(d.discount or 0)))
        if o.discount:
            o.discount_by, o.discount_reason = cashier, (d.discount_reason or "").strip()[:160]
        o.save()
        under = 0
        for it in lines:
            p = Product.objects.filter(pk=it.product_id).first() if it.product_id else None
            qty = max(1, min(int(it.qty), 999))
            price = int(it.price) if it.price is not None and it.price >= 0 else (p.price if p else 0)
            if p and price < p.price:
                under += (p.price - price) * qty
            name = (p.name.get("uz") if p and isinstance(p.name, dict) else "") or it.name.strip() or "Taom"
            OrderItem.objects.create(order=o, product=p, name=name[:160], qty=qty, price=price, cost=p.cost if p else 0)
        o.recalc()
        o.status, o.payment_method, o.paid_at = OrderStatus.PAID, d.payment_method, at
        o.save()
        Order.objects.filter(pk=o.pk).update(created_at=at)
        if o.discount:
            control.log_event(o, EventKind.DISCOUNT, min(o.discount, o.subtotal), user=cashier, at=at, tenant=tenant,
                              note=o.discount_reason or "Oflayn chek · sababi yozilmagan")
        if under:
            control.log_event(o, EventKind.DISCOUNT, under, user=cashier, at=at, tenant=tenant, note="Oflayn: eski narxda sotildi")
        record(request, "pay", o, after={"total": o.total, "method": o.payment_method, "offline": True})
        emit("pos.order_created", {"order_id": o.pk, "number": o.number, "total": o.total, "offline": True, "_tenant": tenant}, tenant=tenant)
        _paid_event(o, tenant)
    return {**out, "ok": True, "id": o.pk, "number": o.number, "total": o.total}
