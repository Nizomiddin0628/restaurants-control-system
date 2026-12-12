"""Kassa API — /api/v1/pos/... (planshet/telefon kassa ekrani, Mini App ham shu yo'llardan buyurtma beradi)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.events import emit
from core.models import Branch
from modules.catalog.models import Category, Product

from . import control
from .models import CashShift, EventKind, Order, OrderItem, OrderStatus, OrderType, PayMethod
from .offline import SyncIn

router = Router(tags=["pos"])


def _guard(request, perm: str):
    require_module(request, "pos")
    require_perm(request, perm)


class ItemIn(Schema):
    product_id: int
    qty: int = 1
    modifiers: list[dict] = []
    note: str = ""


class OrderIn(Schema):
    items: list[ItemIn]
    type: str = OrderType.TAKEAWAY
    branch_id: Optional[int] = None
    table_no: str = ""
    customer_phone: str = ""
    customer_name: str = ""
    note: str = ""
    discount: int = 0
    discount_reason: str = ""
    source: str = "pos"
    client_id: str = ""             # v66: qurilma bergan yagona belgi (qayta yuborilsa ikki marta yozilmaydi)


class PayIn(Schema):
    payment_method: str
    discount: Optional[int] = None
    discount_reason: str = ""


class CancelIn(Schema):
    reason: str = ""


class ShiftOpenIn(Schema):
    branch_id: Optional[int] = None
    cash_start: int = 0


class ShiftCloseIn(Schema):
    cash_end: Optional[int] = None          # berilmasa — kupyuralar yig'indisi
    counted: dict = {}                      # {"200000": 3, ...}
    card_terminal: Optional[int] = None
    left_amount: Optional[int] = None       # kassada keyingi smenaga qoldiriladi
    handed_to: Optional[str] = None         # kimga topshirildi (user id)
    diff_reason: str = ""
    note: str = ""


class MoveIn(Schema):
    kind: str          # in | out
    amount: int
    reason: str


class ItemOut(Schema):
    id: int
    product_id: Optional[int] = None
    name: str
    qty: int
    price: int
    cost: int
    modifiers: list = []
    note: str
    line_total: int


class OrderOut(Schema):
    id: int
    number: int
    type: str
    status: str
    table_no: str
    customer_phone: str
    customer_name: str
    note: str
    subtotal: int
    discount: int
    total: int
    cost_total: int
    payment_method: str
    paid_at: Optional[datetime] = None
    created_at: datetime
    cashier: Optional[str] = None
    branch_id: Optional[int] = None
    source: str
    discount_reason: str = ""
    cancel_reason: str = ""
    items: list[ItemOut] = []

    @staticmethod
    def resolve_cashier(obj):
        return obj.cashier.full_name if obj.cashier_id else None


class ShiftOut(Schema):
    id: int
    branch_id: Optional[int] = None
    opened_at: datetime
    closed_at: Optional[datetime] = None
    cash_start: int
    cash_end: Optional[int] = None
    note: str
    opened_by: Optional[str] = None
    closed_by: Optional[str] = None
    branch: Optional[str] = None
    counted: dict = {}
    card_terminal: Optional[int] = None
    left_amount: Optional[int] = None
    handed_amount: Optional[int] = None
    handed_to: Optional[str] = None
    diff_reason: str = ""
    accepted_at: Optional[datetime] = None
    totals: dict = {}

    @staticmethod
    def resolve_opened_by(obj):
        return obj.opened_by.full_name if obj.opened_by_id else None

    @staticmethod
    def resolve_closed_by(obj):
        return obj.closed_by.full_name if obj.closed_by_id else None

    @staticmethod
    def resolve_branch(obj):
        return obj.branch.name if obj.branch_id else None

    @staticmethod
    def resolve_handed_to(obj):
        return (obj.handed_to.full_name or obj.handed_to.phone) if obj.handed_to_id else None

    @staticmethod
    def resolve_totals(obj):
        return obj.totals()


# ------------------------------------------------------------------ menyu (kassa uchun)
@router.get("/menu", auth=auth)
def menu(request):
    """Kassa uchun faol taomlar (stop-listdagilar belgilanadi), kategoriya bo'yicha."""
    _guard(request, "pos.sell")
    cats = []
    for c in Category.objects.filter(deleted_at__isnull=True, is_active=True):
        prods = [{"id": p.id, "name": p.name, "price": p.price, "cost": p.cost, "image": p.image_src,
                  "in_stop_list": p.in_stop_list, "tags": p.tags}
                 for p in c.products.filter(deleted_at__isnull=True, is_active=True)]
        if prods:
            cats.append({"id": c.id, "name": c.name, "products": prods})
    from .kiosk import aggregators
    return {"categories": cats, "payment_methods": [{"code": m.value, "label": m.label} for m in PayMethod],
            "order_types": [{"code": t.value, "label": t.label} for t in OrderType],
            "aggregators": aggregators(request.tenant), "discount_reason_required": control.conf(request.tenant)["discount_reason_required"],
            "server_time": timezone.now().isoformat()}


# ------------------------------------------------------------------ smena
@router.get("/shift", response=Optional[ShiftOut], auth=auth)
def current_shift(request, branch_id: Optional[int] = None):
    _guard(request, "pos.sell")
    qs = CashShift.objects.filter(closed_at__isnull=True)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    return qs.first()


@router.post("/shift/open", response=ShiftOut, auth=auth)
def open_shift(request, data: ShiftOpenIn):
    _guard(request, "pos.shift")
    if CashShift.objects.filter(closed_at__isnull=True, branch_id=data.branch_id).exists():
        raise HttpError(400, "Bu filialda ochiq smena bor — avval uni yoping.")
    s = CashShift.objects.create(branch_id=data.branch_id, opened_by=request.auth, cash_start=data.cash_start)
    record(request, "shift_open", s)
    emit("pos.shift_opened", {"shift_id": s.pk}, tenant=request.tenant)
    return s


@router.post("/shift/{sid}/close", response=ShiftOut, auth=auth)
def close_shift(request, sid: int, data: ShiftCloseIn):
    """Kassa topshirish: naqd sanaladi (kupyuralar), terminal solishtiriladi, qoldiq va topshiriladigan summa, qabul qiluvchi."""
    from . import handover
    _guard(request, "pos.shift")
    s = get_object_or_404(CashShift, pk=sid, closed_at__isnull=True)
    open_n = s.orders.filter(status=OrderStatus.OPEN).count()
    if open_n:
        raise HttpError(400, f"{open_n} ta ochiq buyurtma bor — avval ularni to'lang yoki bekor qiling.")
    counted = {str(k): max(0, int(v or 0)) for k, v in (data.counted or {}).items() if str(k).isdigit() and int(v or 0) > 0}
    cash_end = data.cash_end if data.cash_end is not None else handover.counted_sum(counted)
    if cash_end is None or cash_end < 0:
        raise HttpError(400, "Kassadagi naqd pulni sanab yozing")
    expected = s.totals()["expected_cash"]
    if cash_end != expected and len(data.diff_reason.strip()) < 3:
        raise HttpError(400, f"Naqd farqi bor ({cash_end - expected:+,} so'm) — sababini yozing".replace(",", " "))
    left = max(0, min(int(data.left_amount or 0), cash_end))
    receiver = None
    if data.handed_to:
        from core.models import User
        receiver = User.objects.filter(pk=data.handed_to, is_active=True).first()
        if receiver is None:
            raise HttpError(400, "Qabul qiluvchi topilmadi")
    s.closed_at, s.closed_by, s.cash_end, s.note = timezone.now(), request.auth, cash_end, data.note[:200]
    s.counted, s.card_terminal, s.left_amount, s.handed_amount = counted, data.card_terminal, left, cash_end - left
    s.handed_to, s.diff_reason = receiver, data.diff_reason.strip()[:200]
    s.save()
    record(request, "shift_close", s, after=s.totals())
    emit("pos.shift_closed", {"shift_id": s.pk, **s.totals()}, tenant=request.tenant)
    handover.notify(request.tenant, s)
    return s


@router.post("/shift/{sid}/move", response=ShiftOut, auth=auth)
def cash_move(request, sid: int, data: MoveIn):
    """Smena davomida kassaga kirim yoki chiqim (xarajat, inkassatsiya, maydalash)."""
    from .models import CashMove
    _guard(request, "pos.shift")
    s = get_object_or_404(CashShift, pk=sid, closed_at__isnull=True)
    if data.kind not in ("in", "out") or data.amount <= 0:
        raise HttpError(400, "Summani to'g'ri kiriting")
    if len(data.reason.strip()) < 3:
        raise HttpError(400, "Sababini yozing (masalan: non uchun, inkassatsiya)")
    if data.kind == "out" and data.amount > s.totals()["expected_cash"]:
        raise HttpError(400, "Kassada buncha naqd yo'q")
    CashMove.objects.create(shift=s, kind=data.kind, amount=data.amount, reason=data.reason.strip()[:160], user=request.auth)
    record(request, "cash_move", s, after={"kind": data.kind, "amount": data.amount, "reason": data.reason})
    return s


@router.get("/shift/{sid}/report", auth=auth)
def shift_report(request, sid: int):
    """Z-hisobot: jami, to'lov turlari, kassirlar, soatlar, kirim/chiqim, farq."""
    from django.db.models import Count
    from django.db.models.functions import ExtractHour

    from . import handover
    _guard(request, "pos.sell")
    s = get_object_or_404(CashShift, pk=sid)
    paid = s.orders.filter(status=OrderStatus.PAID)
    return {
        "shift": ShiftOut.from_orm(s).dict(), "denoms": handover.DENOMS,
        "cashiers": [{"name": r["cashier__full_name"] or "—", "orders": r["n"], "total": int(r["t"] or 0)}
                     for r in paid.values("cashier__full_name").annotate(n=Count("id"), t=Sum("total")).order_by("-t")],
        "by_type": [{"type": dict(OrderType.choices).get(r["type"], r["type"]), "orders": r["n"], "total": int(r["t"] or 0)}
                    for r in paid.values("type").annotate(n=Count("id"), t=Sum("total")).order_by("-t")],
        "hours": [{"hour": r["h"], "total": int(r["t"] or 0)} for r in paid.annotate(h=ExtractHour("paid_at")).values("h").annotate(t=Sum("total")).order_by("h")],
        "moves": [{"kind": x.kind, "amount": x.amount, "reason": x.reason, "at": x.created_at.isoformat(), "user": x.user.full_name if x.user_id else ""}
                  for x in s.moves.select_related("user")],
        "open_orders": s.orders.filter(status=OrderStatus.OPEN).count(),
        "text": handover.z_text(s, request.tenant.name) if s.closed_at else "",
    }


@router.post("/shift/{sid}/accept", response=ShiftOut, auth=auth)
def accept_shift(request, sid: int):
    from . import handover
    s = get_object_or_404(CashShift, pk=sid)
    if not handover.accept(s, request.auth):
        raise HttpError(400, "Bu topshiriq sizga emas yoki allaqachon qabul qilingan")
    return s


@router.get("/shift-helpers", auth=auth)
def shift_helpers(request, branch_id: Optional[int] = None):
    """Smena ochish/yopish uchun: oldingi smenadan qoldiq, kimga topshirish mumkin (rahbar/kassirlar), oxirgi smenalar."""
    from core.models import User

    from .handover import DENOMS
    _guard(request, "pos.shift")
    last = CashShift.objects.filter(closed_at__isnull=False, branch_id=branch_id).first() if branch_id else CashShift.objects.filter(closed_at__isnull=False).first()
    people = [u for u in User.objects.filter(is_active=True, memberships__is_active=True).distinct().order_by("full_name")
              if u.pk != request.auth.pk and (u.has_perm_code("pos.shift") or u.access_level() >= 60)]
    pending = CashShift.objects.filter(handed_to=request.auth, accepted_at__isnull=True, closed_at__isnull=False)[:5]
    return {"left_from_last": (last.left_amount if last and last.left_amount is not None else None),
            "last_closed_by": (last.closed_by.full_name if last and last.closed_by_id else None),
            "receivers": [{"id": str(u.pk), "name": u.full_name or u.phone, "role": ", ".join(mm.role.name for mm in u.memberships.filter(is_active=True).select_related("role"))[:60]}
                          for u in people[:40]],
            "to_accept": [ShiftOut.from_orm(x).dict() for x in pending],
            "recent": [ShiftOut.from_orm(x).dict() for x in CashShift.objects.filter(closed_at__isnull=False).select_related("opened_by", "closed_by", "handed_to", "branch")[:8]],
            "denoms": DENOMS}


@router.get("/shifts", response=list[ShiftOut], auth=auth)
def list_shifts(request, limit: int = 30):
    _guard(request, "pos.shift")
    return CashShift.objects.select_related("opened_by")[:max(1, min(limit, 200))]


# ------------------------------------------------------------------ buyurtmalar
def clean_modifiers(product: Product, mods: list) -> list[dict]:
    """v73: qo'shimchalar (modifikator) narxi BAZADAN olinadi. Ilgari kassa yuborgan narx o'zicha yozilardi —
    manfiy narxli «qo'shimcha» bilan chek summasini chegirma nazoratisiz kamaytirish mumkin edi.
    id bo'lsa — shu taomning faol qo'shimchasi; id'siz (erkin matn) bo'lsa — faqat nomi qoladi, narxi 0."""
    mods = [m for m in (mods or []) if isinstance(m, dict)][:20]
    ids = {int(m["id"]) for m in mods if str(m.get("id") or "").isdigit()}
    known = {}
    if ids:
        for g in product.modifier_groups.filter(is_active=True).prefetch_related("options"):
            for opt in g.options.all():
                if opt.is_active and opt.pk in ids:
                    known[opt.pk] = {"id": opt.pk, "name": (opt.name.get("uz") if isinstance(opt.name, dict) else str(opt.name)) or "", "price": max(0, int(opt.price or 0))}
    out = []
    for m in mods:
        if str(m.get("id") or "").isdigit():
            if int(m["id"]) in known:
                out.append(known[int(m["id"])])
        elif str(m.get("name") or "").strip():
            out.append({"name": str(m["name"]).strip()[:60], "price": 0})
    return out


def _build_items(order: Order, items: list[ItemIn]) -> None:
    order.items.all().delete()
    for it in items[:200]:
        p = get_object_or_404(Product, pk=it.product_id, deleted_at__isnull=True)
        if p.in_stop_list:
            raise HttpError(400, f"«{p.name.get('uz')}» stop-listda.")
        OrderItem.objects.create(order=order, product=p, name=p.name.get("uz") or str(p), qty=max(1, min(int(it.qty), 1000)),
                                 price=p.price, cost=p.cost, modifiers=clean_modifiers(p, it.modifiers), note=(it.note or "")[:120])
    order.recalc()
    order.save()


def _order_type(v: str) -> str:
    return v if v in OrderType.values else OrderType.TAKEAWAY


def _manual_discount(request, o: Order, new: int, reason: str, *, at=None) -> None:
    """Qo'lda chegirma oshirilsa: sabab (sozlama bo'yicha shart), kim berdi va nazorat yozuvi."""
    new = max(0, int(new or 0))
    delta = new - (o.discount or 0)
    if delta <= 0:
        return
    reason = (reason or "").strip()
    if not reason and control.conf(request.tenant)["discount_reason_required"]:
        raise HttpError(400, "Chegirma sababini yozing (masalan: «doimiy mijoz», «kech qoldi», «taom sovuq»).")
    o.discount_by, o.discount_reason = request.auth, reason[:160]


@router.post("/orders", response=OrderOut, auth=auth)
def create_order(request, data: OrderIn):
    with transaction.atomic():
        _guard(request, "pos.sell")
        if not data.items:
            raise HttpError(400, "Buyurtma bo'sh.")
        cid = (data.client_id or "").strip()[:40] or None
        if cid:
            ex = Order.objects.filter(client_id=cid).first()
            if ex:                       # javob yo'lda yo'qolgan va kassa qayta yuborgan — o'sha chek qaytadi
                return ex
        shift = CashShift.objects.filter(closed_at__isnull=True, branch_id=data.branch_id).first() \
            or CashShift.objects.filter(closed_at__isnull=True).first()
        branch_id = data.branch_id or (shift.branch_id if shift else None) \
            or Branch.objects.filter(deleted_at__isnull=True, is_active=True).values_list("id", flat=True).first()
        o = Order(branch_id=branch_id, shift=shift, type=_order_type(data.type), table_no=data.table_no[:12],
                  customer_phone=data.customer_phone[:20], customer_name=data.customer_name[:80], note=data.note[:200],
                  cashier=request.auth, source=data.source[:12] or "pos", client_id=cid)
        _manual_discount(request, o, data.discount, data.discount_reason)
        o.discount = max(0, data.discount)
        o.save()
        _build_items(o, data.items)
        if o.discount:
            control.log_event(o, EventKind.DISCOUNT, min(o.discount, o.subtotal), user=request.auth, note=o.discount_reason, tenant=request.tenant)
        emit("pos.order_created", {"order_id": o.pk, "number": o.number, "total": o.total,
                                   "_tenant": request.tenant}, tenant=request.tenant)
        return o


@router.get("/orders", response=list[OrderOut], auth=auth)
def list_orders(request, status: Optional[str] = None, branch_id: Optional[int] = None, today: bool = False, limit: int = 100,
                source: Optional[str] = None):
    _guard(request, "pos.sell")
    qs = Order.objects.prefetch_related("items").select_related("cashier")
    if status:
        qs = qs.filter(status=status)
    if source:
        qs = qs.filter(source__in=[x for x in source.split(",") if x])
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    if today:
        qs = qs.filter(created_at__date=timezone.localdate())
    return qs[:max(1, min(limit, 500))]


@router.get("/orders/{oid}", response=OrderOut, auth=auth)
def get_order(request, oid: int):
    _guard(request, "pos.sell")
    return get_object_or_404(Order.objects.prefetch_related("items"), pk=oid)


@router.put("/orders/{oid}", response=OrderOut, auth=auth)
def update_order(request, oid: int, data: OrderIn):
    """Ochiq chekni o'zgartirish. Oshxonaga ketgan taom kamaysa — nazoratga «o'chirildi» deb yoziladi."""
    with transaction.atomic():
        _guard(request, "pos.sell")
        o = get_object_or_404(Order.objects.select_for_update(), pk=oid, status=OrderStatus.OPEN)
        before, old_discount = control.items_snapshot(o), o.discount
        _manual_discount(request, o, data.discount, data.discount_reason)
        o.type, o.table_no, o.note, o.discount = _order_type(data.type), data.table_no[:12], data.note[:200], max(0, data.discount)
        o.customer_phone, o.customer_name = data.customer_phone[:20], data.customer_name[:80]
        _build_items(o, data.items)
        amount, cost, what = control.voided(before, control.items_snapshot(o))
        if amount:
            control.log_event(o, EventKind.VOID, amount, cost=cost, user=request.auth, note=what, tenant=request.tenant)
        if o.discount > old_discount:
            control.log_event(o, EventKind.DISCOUNT, o.discount - old_discount, user=request.auth, note=o.discount_reason, tenant=request.tenant)
        return o


@router.post("/orders/{oid}/pay", response=OrderOut, auth=auth)
def pay_order(request, oid: int, data: PayIn):
    with transaction.atomic():
        """To'lov: naqd/karta/Click/Payme. Hodisa → ombor yechiladi, moliya savdoni oladi."""
        _guard(request, "pos.sell")
        # v73: qulf — ikki marta bosilgan «To'lash» (yoki ayni paytda kelgan Payme/Click) omborni ikki marta yechmaydi
        o = get_object_or_404(Order.objects.select_for_update(), pk=oid, status=OrderStatus.OPEN)
        if data.payment_method not in PayMethod.values:
            raise HttpError(400, "Noto'g'ri to'lov usuli.")
        if data.discount is not None:
            old = o.discount
            _manual_discount(request, o, data.discount, data.discount_reason)
            o.discount = max(0, data.discount)
            o.recalc()
            if o.discount > old:
                control.log_event(o, EventKind.DISCOUNT, o.discount - old, user=request.auth, note=o.discount_reason, tenant=request.tenant)
        o.status, o.payment_method, o.paid_at = OrderStatus.PAID, data.payment_method, timezone.now()
        o.save()
        record(request, "pay", o, after={"total": o.total, "method": o.payment_method})
        emit("pos.order_paid", {
            "order_id": o.pk, "number": o.number, "total": o.total, "cost_total": o.cost_total,
            "payment_method": o.payment_method, "branch_id": o.branch_id, "customer_phone": o.customer_phone,
            "items": [{"product_id": i.product_id, "name": i.name, "qty": i.qty, "price": i.price} for i in o.items.all()],
            "_tenant": request.tenant,
        }, tenant=request.tenant)
        return o


def mark_cancelled(o: Order, reason: str, *, user=None, tenant=None) -> Order:
    """Bekor qilish yagona joyda: kim, sabab, nazorat yozuvi (to'langan bo'lsa — pul qaytarildi)."""
    was_paid = o.status == OrderStatus.PAID
    o.status, o.cancelled_at, o.cancel_reason = OrderStatus.CANCELLED, timezone.now(), (reason or "").strip()[:200]
    o.cancelled_by = user if getattr(user, "pk", None) else None
    o.save()
    if was_paid:
        control.log_event(o, EventKind.REFUND, o.total, cost=o.cost_total, user=user, note=o.cancel_reason, tenant=tenant)
    else:
        control.log_event(o, EventKind.CANCEL, o.subtotal or o.total, cost=o.cost_total, user=user, note=o.cancel_reason, tenant=tenant)
    return o


@router.post("/orders/{oid}/cancel", response=OrderOut, auth=auth)
def cancel_order(request, oid: int, data: CancelIn):
    _guard(request, "pos.sell")
    if len((data.reason or "").strip()) < 3:
        raise HttpError(400, "Bekor qilish sababini yozing.")
    with transaction.atomic():
        o = get_object_or_404(Order.objects.select_for_update(), pk=oid)
        if o.status == OrderStatus.CANCELLED:
            raise HttpError(400, "Chek allaqachon bekor qilingan.")
        if o.status == OrderStatus.PAID and not request.auth.has_perm_code("pos.refund"):
            raise HttpError(403, "To'langan buyurtmani bekor qilish uchun `pos.refund` ruxsati kerak.")
        mark_cancelled(o, data.reason, user=request.auth, tenant=request.tenant)
        record(request, "cancel", o, after={"reason": data.reason})
        emit("pos.order_cancelled", {"order_id": o.pk, "number": o.number}, tenant=request.tenant)
    return o


@router.get("/summary", auth=auth)
def summary(request, branch_id: Optional[int] = None):
    """Bugungi savdo — kassa ekranining yuqori qatori va dashboard uchun."""
    _guard(request, "pos.sell")
    qs = Order.objects.filter(status=OrderStatus.PAID, paid_at__date=timezone.localdate())
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    agg = qs.aggregate(total=Sum("total"), cost=Sum("cost_total"))
    n = qs.count()
    total = int(agg["total"] or 0)
    return {"orders": n, "total": total, "avg_check": int(total / n) if n else 0, "cost": int(agg["cost"] or 0),
            "gross_profit": total - int(agg["cost"] or 0), "open_orders": Order.objects.filter(status=OrderStatus.OPEN).count(),
            "by_method": {r["payment_method"]: int(r["s"]) for r in qs.values("payment_method").annotate(s=Sum("total"))}}


# ------------------------------------------------------------------ v66: internetsiz kassa
@router.post("/offline/sync", auth=auth)
def offline_sync(request, data: SyncIn):
    """Internet yo'qligida kassada urilgan cheklar. Har chek alohida: biri xato bo'lsa, qolganlari yoziladi."""
    import logging

    from . import offline
    _guard(request, "pos.sell")
    res = []
    for d in data.orders[:200]:
        try:
            res.append(offline.sync_one(request, d))
        except Exception:
            logging.getLogger(__name__).exception("oflayn chek yozilmadi")
            res.append({"client_id": d.client_id, "local_no": d.local_no, "ok": False, "retry": True, "error": "Serverda xato — keyinroq qayta yuboriladi"})
    return {"results": res, "synced": sum(1 for r in res if r.get("ok"))}


# ------------------------------------------------------------------ v66: kiosk (rahbar boshqaradi)
class KioskIn(Schema):
    branch_id: int
    name: str = ""


class KioskPatch(Schema):
    name: Optional[str] = None
    is_active: Optional[bool] = None


def _kiosk_guard(request):
    require_module(request, "pos")
    # kassir emas — filial/smena menejeri va egasi (pos.* ichida pos.view_all bor)
    if not (request.auth.has_perm_code("pos.view_all") or request.auth.access_level() >= 60):
        raise HttpError(403, "Kiosklarni faqat rahbar boshqaradi")


@router.get("/kiosks", auth=auth)
def kiosks(request):
    from core.models import Device

    from .kiosk import aggregators, kiosk_out
    _kiosk_guard(request)
    base = request.build_absolute_uri("/").rstrip("/")
    rows = [kiosk_out(d, base) for d in Device.objects.select_related("branch").filter(kind="kiosk").order_by("-is_active", "branch__name", "name")]
    today = Order.objects.filter(source="kiosk", created_at__date=timezone.localdate())
    return {"kiosks": rows, "aggregators": aggregators(request.tenant),
            "today": {"orders": today.count(), "paid": today.filter(status=OrderStatus.PAID).count(),
                      "total": int(today.filter(status=OrderStatus.PAID).aggregate(s=Sum("total"))["s"] or 0),
                      "waiting": today.filter(status=OrderStatus.OPEN).count()},
            "branches": [{"id": b.id, "name": b.name} for b in Branch.objects.filter(deleted_at__isnull=True, is_active=True)],
            "server_url": base,
            "desktop_url": "https://github.com/Nizomiddin0628/restaurants-control-system/releases/latest/download/RestoPOS-Kassa-Setup.exe"}


@router.post("/kiosks", auth=auth)
def kiosk_create(request, data: KioskIn):
    from core.models import Device

    from .kiosk import kiosk_out
    _kiosk_guard(request)
    b = get_object_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    n = Device.objects.filter(kind="kiosk", branch=b).count() + 1
    d = Device.objects.create(branch=b, kind="kiosk", name=(data.name.strip() or f"Kiosk {n}")[:80])
    record(request, "kiosk_create", d, after={"branch": b.name, "name": d.name})
    return kiosk_out(d, request.build_absolute_uri("/").rstrip("/"))


@router.patch("/kiosks/{kid}", auth=auth)
def kiosk_update(request, kid: str, data: KioskPatch):
    from core.models import Device

    from .kiosk import kiosk_out
    _kiosk_guard(request)
    d = get_object_or_404(Device, pk=kid, kind="kiosk")
    if data.name is not None and data.name.strip():
        d.name = data.name.strip()[:80]
    if data.is_active is not None:
        d.is_active = data.is_active
    d.save()
    return kiosk_out(d, request.build_absolute_uri("/").rstrip("/"))


@router.post("/kiosks/{kid}/token", auth=auth)
def kiosk_new_token(request, kid: str):
    """Havola boshqa joyga tarqalib ketgan bo'lsa — yangisi beriladi, eskisi ishlamay qoladi."""
    import secrets

    from core.models import Device

    from .kiosk import kiosk_out
    _kiosk_guard(request)
    d = get_object_or_404(Device, pk=kid, kind="kiosk")
    d.token = secrets.token_urlsafe(24)
    d.save(update_fields=["token", "updated_at"])
    record(request, "kiosk_token", d)
    return kiosk_out(d, request.build_absolute_uri("/").rstrip("/"))


@router.delete("/kiosks/{kid}", auth=auth)
def kiosk_delete(request, kid: str):
    from core.models import Device
    _kiosk_guard(request)
    d = get_object_or_404(Device, pk=kid, kind="kiosk")
    record(request, "kiosk_delete", d, before={"name": d.name})
    d.delete()
    return {"ok": True}


# ------------------------------------------------------------------ v66: kiosk ekrani (mehmon, kirishsiz — maxfiy havola bilan)
class KioskItem(Schema):
    product_id: int
    qty: int = 1


class KioskOrderIn(Schema):
    items: list[KioskItem]
    type: str = OrderType.TAKEAWAY
    phone: str = ""
    lang: str = "uz"


def _kiosk(request, token: str):
    from .kiosk import kiosk_device
    require_module(request, "pos")
    d = kiosk_device(token)
    if d is None:
        raise HttpError(404, "Kiosk o'chirilgan yoki havola eskirgan — rahbardan yangi havola so'rang")
    return d


@router.get("/kiosk/{token}/menu", auth=None)
def kiosk_menu(request, token: str):
    from modules.cms.models import SiteSettings

    from .kiosk import menu_for_kiosk
    d = _kiosk(request, token)
    type(d).objects.filter(pk=d.pk).update(last_seen_at=timezone.now())
    site = SiteSettings.get() if request.tenant.module_enabled("cms") else None
    return {"restaurant": (site.title if site and site.title else request.tenant.name), "branch": d.branch.name, "kiosk": d.name,
            "logo": site.logo.url if site and site.logo else None, "languages": (site.languages if site and site.languages else ["uz", "ru"]),
            "categories": menu_for_kiosk(), "crm": request.tenant.module_enabled("crm")}


@router.post("/kiosk/{token}/order", auth=None)
def kiosk_order(request, token: str, data: KioskOrderIn):
    """Mehmon buyurtmasi → kassada «to'lov kutmoqda». Narx bazadan olinadi (ekranga ishonilmaydi)."""
    from core.ratelimit import hit
    d = _kiosk(request, token)
    if not hit(f"kiosk:{d.pk}", 30, 60):
        raise HttpError(429, "Biroz kuting va qayta urinib ko'ring")
    items = [i for i in data.items if i.qty > 0][:40]
    if not items:
        raise HttpError(400, "Savat bo'sh")
    kind = data.type if data.type in (OrderType.DINE_IN, OrderType.TAKEAWAY) else OrderType.TAKEAWAY
    phone = "".join(ch for ch in data.phone if ch.isdigit())
    phone = ("+998" + phone[-9:]) if len(phone) >= 9 else ""
    with transaction.atomic():
        shift = CashShift.objects.filter(closed_at__isnull=True, branch_id=d.branch_id).first()
        o = Order.objects.create(branch_id=d.branch_id, shift=shift, type=kind, source="kiosk", customer_phone=phone, note=f"Kiosk: {d.name}"[:200])
        for it in items:
            p = Product.objects.filter(pk=it.product_id, deleted_at__isnull=True, is_active=True).first()
            if p is None or p.in_stop_list:
                raise HttpError(400, "Taomlardan biri hozir tugagan — savatni yangilang")
            OrderItem.objects.create(order=o, product=p, name=p.name.get("uz") or str(p), qty=min(it.qty, 20), price=p.price, cost=p.cost)
        o.recalc()
        o.save()
        type(d).objects.filter(pk=d.pk).update(last_seen_at=timezone.now())
        emit("pos.order_created", {"order_id": o.pk, "number": o.number, "total": o.total, "source": "kiosk", "_tenant": request.tenant}, tenant=request.tenant)
    return {"ok": True, "number": o.number, "total": o.total, "type": kind}
