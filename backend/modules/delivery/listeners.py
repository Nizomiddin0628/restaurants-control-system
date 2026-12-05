"""Hodisalar: kassa/sayt/Telegram'dan «yetkazib berish» turidagi buyurtma tushsa — yetkazish yozuvi ochiladi;
oshxona «tayyor» desa — holat «tayyor»; kassada buyurtma bekor qilinsa — yetkazish ham bekor."""
from __future__ import annotations

from core.events import on


@on("pos.order_created")
def delivery_from_order(payload: dict) -> None:
    from modules.pos.models import Order

    from . import services as svc
    from .models import Delivery
    o = Order.objects.filter(pk=payload.get("order_id"), type="delivery").first()
    # v66: Uzum Tezkor / Yandex Eats buyurtmasini ularning o'z kuryeri olib ketadi
    if o is None or o.source in ("uzum", "yandex") or Delivery.objects.filter(order=o).exists():
        return
    svc.make(payload.get("_tenant"), o, address=svc.address_from_note(o.note) or "Manzil aniqlanmagan — mijozga qo'ng'iroq qiling",
             note=o.note if "Manzil:" not in (o.note or "") else "", source=o.source or "pos")


@on("kds.ticket_ready")
def delivery_ready(payload: dict) -> None:
    from modules.kds.models import Ticket

    from . import services as svc
    from .models import Delivery
    t = Ticket.objects.filter(pk=payload.get("ticket_id")).first()
    if t is None:
        return
    d = Delivery.objects.filter(order_id=t.order_id, status="cooking").first()
    if d and not Ticket.objects.filter(order_id=t.order_id).exclude(status__in=["ready", "served"]).exists():
        svc.set_ready(d)


@on("pos.order_cancelled")
def delivery_cancelled(payload: dict) -> None:
    from .models import Delivery, Status
    d = Delivery.objects.filter(order_id=payload.get("order_id")).exclude(status__in=[Status.DONE, Status.CANCELLED]).first()
    if d:
        from . import services as svc
        svc.cancel(d, "Kassada bekor qilindi", payload.get("_tenant"))
