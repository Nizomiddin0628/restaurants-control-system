"""Kassa nazorati (v63): pulga ta'sir qiladigan har harakat yoziladi — kim, qaysi chekda, qancha.

  • qo'lda chegirma (promo-kod va bonus — marketing, bu yerga kirmaydi);
  • oshxonaga ketgan buyurtmadan taomni o'chirish;
  • chekni bekor qilish (to'lanmagan) va pul qaytarish (to'langan chek bekor qilindi).

Katta chegirma, pul qaytarish va katta summadagi o'chirish — egasi va filial rahbariga Telegram xabar.
«Yo'qotishlar nazorati» hisoboti (finance/control.py) shu yozuvlardan o'qiydi.
"""
from __future__ import annotations

import logging

from django.utils import timezone

from core.models import User

from .models import EventKind, Order, OrderEvent

log = logging.getLogger(__name__)

DEFAULTS = {
    "discount_reason_required": True,   # qo'lda chegirmaga sabab yozish shart
    "alert_discount_percent": 20,       # chek summasining shuncha foizidan katta chegirma — xabar (0 — o'chiq)
    "alert_refund": True,               # to'langan chek bekor qilinsa (pul qaytarilsa) — xabar
    "alert_void_amount": 50000,         # oshxonaga ketgan taom shuncha so'mdan ko'p o'chirilsa — xabar (0 — o'chiq)
}


def conf(tenant) -> dict:
    try:
        raw = ((tenant.settings or {}).get("modules", {}) or {}).get("pos", {}) or {}
    except Exception:
        raw = {}
    return {k: raw.get(k, v) for k, v in DEFAULTS.items()}


def money(v: int) -> str:
    return f"{int(v):,}".replace(",", " ") + " so'm"


def _user(u):
    return u if getattr(u, "pk", None) and isinstance(u, User) else None


def log_event(order: Order, kind: str, amount: int, *, user=None, cost: int = 0, note: str = "", tenant=None, at=None) -> OrderEvent | None:
    if amount <= 0 and kind in (EventKind.DISCOUNT, EventKind.VOID):
        return None
    ev = OrderEvent.objects.create(order=order, branch_id=order.branch_id, kind=kind, amount=max(0, int(amount)), cost=max(0, int(cost)),
                                   note=(note or "")[:200], user=_user(user), at=at or timezone.now())
    if tenant is not None:
        try:
            alert(tenant, ev)
        except Exception:
            log.exception("kassa nazorati: xabar yuborilmadi")
    return ev


def items_snapshot(order: Order) -> dict:
    """Taom → (nomi, soni, bitta narxi, bitta tannarxi). O'chirilganini topish uchun o'zgartirishdan oldin olinadi."""
    out: dict = {}
    for i in order.items.all():
        key = i.product_id or f"n:{i.name}"
        name, qty, price, cost = out.get(key, (i.name, 0, 0, 0))
        unit = i.line_total // max(i.qty, 1)
        out[key] = (name, qty + i.qty, unit or price, i.cost or cost)
    return out


def voided(before: dict, after: dict) -> tuple[int, int, str]:
    """Oldin bor bo'lib, keyin kamaygan taomlar: (savdo summasi, tannarx, «2 × Osh, 1 × Choy»)."""
    amount = cost = 0
    parts = []
    for key, (name, qty, price, c) in before.items():
        left = after.get(key, (name, 0, price, c))[1]
        gone = qty - left
        if gone > 0:
            amount += gone * price
            cost += gone * c
            parts.append(f"{gone} × {name}")
    return amount, cost, ", ".join(parts)


def recipients(branch_id) -> list[User]:
    qs = User.objects.filter(is_active=True, telegram_id__isnull=False, memberships__is_active=True)
    who = set(qs.filter(memberships__role__code__in=["owner", "general_manager"]))
    if branch_id:
        who |= set(qs.filter(memberships__role__code="manager", memberships__branches=branch_id))
    return list(who)


def alert(tenant, ev: OrderEvent) -> int:
    c = conf(tenant)
    o = ev.order
    who = (ev.user.full_name or ev.user.phone) if ev.user_id else "tizim"
    where = o.branch.name if o.branch_id else ""
    text = ""
    if ev.kind == EventKind.REFUND and c["alert_refund"]:
        text = f"↩️ Pul qaytarildi — chek #{o.number}, {money(ev.amount)}\n{who}{' · ' + where if where else ''}\nSabab: {o.cancel_reason or '—'}"
    elif ev.kind == EventKind.DISCOUNT and c["alert_discount_percent"]:
        base = o.subtotal or 0
        pct = 100 * ev.amount / base if base else 0
        if pct >= float(c["alert_discount_percent"]):
            text = f"🏷 Katta chegirma — chek #{o.number}: −{money(ev.amount)} ({pct:.0f}%)\n{who}{' · ' + where if where else ''}\nSabab: {ev.note or '—'}"
    elif ev.kind == EventKind.VOID and c["alert_void_amount"] and ev.amount >= int(c["alert_void_amount"]):
        text = f"🗑 Oshxonaga ketgan taom o'chirildi — chek #{o.number}, {money(ev.amount)}\n{who}{' · ' + where if where else ''}\n{ev.note}"
    if not text:
        return 0
    sent = 0
    from integrations.telegram import send_message
    for u in recipients(o.branch_id):
        if ev.user_id and u.pk == ev.user_id:
            continue
        sent += bool(send_message(u.telegram_id, text + "\nPanel → Moliya → Yo'qotishlar nazorati"))
    return sent
