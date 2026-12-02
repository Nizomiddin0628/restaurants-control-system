"""Yetkazib berish — umumiy mantiq: yetkazish yozuvi, holatlar, kuryer navbati, statistika."""
from __future__ import annotations

import re
from datetime import timedelta

from django.utils import timezone
from ninja.errors import HttpError

from .models import ACTIVE, Courier, CourierState, Delivery, Status


def conf(tenant) -> dict:
    c = ((getattr(tenant, "settings", None) or {}).get("modules") or {}).get("delivery") or {}
    def num(k, d, lo, hi):
        try:
            return max(lo, min(hi, int(c.get(k, d))))
        except (TypeError, ValueError):
            return d
    return {"promise_min": num("promise_min", 45, 10, 240), "route_min": num("route_min", 15, 3, 120), "fee": num("fee", 0, 0, 10_000_000)}


def clean_phone(v: str) -> str:
    d = re.sub(r"\D", "", v or "")
    if len(d) == 9:
        d = "998" + d
    return ("+" + d)[:20] if 9 <= len(d) <= 15 else ""


def address_from_note(note: str) -> str:
    """Telegram Mini App buyurtmasida manzil izohda keladi: «Manzil: Chilonzor 5-kv · ...»."""
    m = re.search(r"Manzil:\s*([^·]+)", note or "")
    return m.group(1).strip()[:200] if m else ""


def make(tenant, order, *, address: str, landmark: str = "", note: str = "", pay_method: str = "cash", change_from: int = 0,
         source: str = "call", operator=None, fee: int | None = None) -> Delivery:
    c = conf(tenant)
    return Delivery.objects.create(
        order=order, branch_id=order.branch_id, address=address.strip()[:200], landmark=landmark.strip()[:120], note=note.strip()[:200],
        customer_name=order.customer_name, customer_phone=order.customer_phone, pay_method=pay_method, change_from=max(0, change_from or 0),
        fee=c["fee"] if fee is None else fee, source=source, operator=operator, promised_at=timezone.now() + timedelta(minutes=c["promise_min"]))


def release(c: Courier, tenant, now=None) -> None:
    """Kuryerda yo'ldagi buyurtma qolmagan bo'lsa — «qaytmoqda» (taxminiy qaytish vaqti bilan)."""
    now = now or timezone.now()
    if c.deliveries.filter(status=Status.WAY).exists():
        return
    c.state, c.state_at, c.back_at = CourierState.BACK, now, now + timedelta(minutes=conf(tenant)["route_min"])
    c.save(update_fields=["state", "state_at", "back_at", "updated_at"])


def settle(now=None) -> None:
    """Qaytish vaqti o'tgan kuryerlar o'zi navbat oxiriga turadi (kassir har birini bosib o'tirmasin)."""
    now = now or timezone.now()
    for c in Courier.objects.filter(state=CourierState.BACK, back_at__isnull=False, back_at__lte=now):
        Courier.objects.filter(pk=c.pk).update(state=CourierState.QUEUE, state_at=c.back_at, back_at=None)


def set_ready(d: Delivery) -> Delivery:
    if d.status == Status.COOKING:
        d.status, d.ready_at = Status.READY, timezone.now()
        d.save(update_fields=["status", "ready_at", "updated_at"])
    return d


def assign(d: Delivery, c: Courier, tenant) -> Delivery:
    if d.status not in (Status.COOKING, Status.READY, Status.WAY):
        raise HttpError(400, "Bu buyurtma allaqachon yopilgan.")
    if not c.is_active or c.state in (CourierState.OFF, CourierState.BREAK):
        raise HttpError(400, f"{c.name} hozir ishda emas yoki tanaffusda.")
    now = timezone.now()
    old = d.courier if d.courier_id and d.courier_id != c.pk else None
    d.status, d.courier, d.picked_at = Status.WAY, c, now
    d.ready_at = d.ready_at or now
    d.save(update_fields=["status", "courier", "picked_at", "ready_at", "updated_at"])
    n = c.deliveries.filter(status=Status.WAY).count()
    c.state, c.back_at = CourierState.WAY, now + timedelta(minutes=conf(tenant)["route_min"] * (1 + n))
    if n == 1:
        c.state_at = now
    c.save(update_fields=["state", "state_at", "back_at", "updated_at"])
    if old:
        release(old, tenant, now)
    return d


def unassign(d: Delivery, tenant) -> Delivery:
    if d.status != Status.WAY:
        raise HttpError(400, "Buyurtma yo'lda emas.")
    c = d.courier
    d.status, d.courier, d.picked_at = Status.READY, None, None
    d.save(update_fields=["status", "courier", "picked_at", "updated_at"])
    if c and not c.deliveries.filter(status=Status.WAY).exists():      # hali jo'namagan — navbatdagi o'rniga qaytadi
        c.state, c.back_at = CourierState.QUEUE, None
        c.save(update_fields=["state", "back_at", "updated_at"])
    return d


def done(d: Delivery, tenant) -> Delivery:
    if d.status != Status.WAY:
        raise HttpError(400, "Avval buyurtmani kuryerga bering.")
    d.status, d.delivered_at = Status.DONE, timezone.now()
    d.save(update_fields=["status", "delivered_at", "updated_at"])
    if d.courier:
        release(d.courier, tenant)
    return d


def cancel(d: Delivery, reason: str, tenant) -> Delivery:
    if d.status in (Status.DONE, Status.CANCELLED):
        raise HttpError(400, "Bu buyurtma allaqachon yopilgan.")
    c = d.courier if d.status == Status.WAY else None
    d.status, d.cancel_reason = Status.CANCELLED, reason.strip()[:200]
    d.save(update_fields=["status", "cancel_reason", "updated_at"])
    if c:
        release(c, tenant)
    return d


def set_state(c: Courier, state: str, tenant) -> Courier:
    if state not in (CourierState.OFF, CourierState.QUEUE, CourierState.BREAK):
        raise HttpError(400, "Holat noto'g'ri.")
    if c.deliveries.filter(status=Status.WAY).exists():
        raise HttpError(400, f"{c.name} da yo'ldagi buyurtma bor — avval uni yoping.")
    if c.state != state:
        c.state, c.state_at, c.back_at = state, timezone.now(), None
        c.save(update_fields=["state", "state_at", "back_at", "updated_at"])
    return c


def day_stats(qs, day) -> dict:
    """Bugun yetkazilganlar: 30 daqiqagacha / 30–40 / 40+ ulushi, o'rtacha vaqt, soni; hozir kechikayotganlar."""
    done_ = [d.minutes for d in qs.filter(status=Status.DONE, delivered_at__date=day).only("created_at", "delivered_at")]
    n = len(done_)
    fast, mid = sum(1 for m in done_ if m <= 30), sum(1 for m in done_ if 30 < m <= 40)
    now = timezone.now()
    return {"count": n, "avg_min": round(sum(done_) / n) if n else None,
            "fast_pct": round(100 * fast / n) if n else 0, "mid_pct": round(100 * mid / n) if n else 0,
            "slow_pct": (100 - round(100 * fast / n) - round(100 * mid / n)) if n else 0,
            "active": qs.filter(status__in=ACTIVE).count(), "late": qs.filter(status__in=ACTIVE, promised_at__lt=now).count(),
            "cancelled": qs.filter(status=Status.CANCELLED, updated_at__date=day).count()}
