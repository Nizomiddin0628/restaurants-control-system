"""Mehmonlar fikri — umumiy mantiq: fikrni qabul qilish, xabar, QR, ko'rsatkichlar."""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.utils import timezone

from core.models import User

from .models import ASPECTS, LOW, Feedback, QrPoint, Source, Status

log = logging.getLogger("guest")
STARS = "★★★★★"


def conf(tenant) -> dict:
    return ((getattr(tenant, "settings", None) or {}).get("modules") or {}).get("guest") or {}


def clean_phone(v: str) -> str:
    d = re.sub(r"\D", "", v or "")
    if len(d) == 9:
        d = "998" + d
    return ("+" + d)[:20] if 9 <= len(d) <= 15 else ""


def clean_aspects(raw: dict | None) -> dict:
    out = {}
    for code, _ in ASPECTS:
        try:
            v = int((raw or {}).get(code) or 0)
        except (TypeError, ValueError):
            v = 0
        if 1 <= v <= 5:
            out[code] = v
    return out


def submit(tenant, *, rating: int, point: QrPoint | None = None, branch=None, aspects: dict | None = None, comment: str = "",
           name: str = "", phone: str = "", source: str = Source.QR, user: User | None = None, place: str = "") -> Feedback:
    rating = max(1, min(5, int(rating)))
    fb = Feedback.objects.create(
        branch=point.branch if point else branch, point=point, place=(point.label if point else place)[:60], rating=rating,
        aspects=clean_aspects(aspects), comment=(comment or "").strip()[:2000], name=(name or "").strip()[:80], phone=clean_phone(phone),
        source=source, status=Status.NEW if rating <= LOW else Status.DONE, created_by=user)
    if fb.is_complaint and conf(tenant).get("notify_low", True) is not False:
        notify(tenant, fb)
    if fb.is_complaint:
        from core.events import emit
        emit("guest.complaint", {"feedback_id": fb.pk, "rating": fb.rating, "branch_id": fb.branch_id}, tenant=tenant)
    return fb


def notify(tenant, fb: Feedback) -> int:
    """Past baho — egasi, bosh menejer va shu filial menejeriga Telegram xabar."""
    sent = 0
    try:
        from integrations.telegram import send_message
        qs = User.objects.filter(is_active=True, telegram_id__isnull=False, memberships__is_active=True)
        who = set(qs.filter(memberships__role__code__in=["owner", "general_manager"]))
        if fb.branch_id:
            who |= set(qs.filter(memberships__role__code="manager", memberships__branches=fb.branch_id))
        text = (f"⚠️ Mehmon past baho qoldirdi: {STARS[:fb.rating]} ({fb.rating}/5)\n"
                f"{fb.branch.name if fb.branch else ''}{' · ' + fb.place if fb.place else ''}\n"
                + (f"«{fb.comment[:300]}»\n" if fb.comment else "")
                + (f"Aloqa: {fb.name} {fb.phone}\n".replace("  ", " ") if fb.phone else "")
                + "Panel → Mehmonlar fikri → Shikoyatlar")
        for u in who:
            sent += bool(send_message(u.telegram_id, text))
    except Exception:  # xabar ketmasa ham fikr saqlanadi
        log.exception("mehmon fikri: xabar yuborilmadi")
    return sent


def qr_svg(text: str, scale: int = 4) -> str:
    import segno
    return segno.make_qr(text, error="m").svg_inline(scale=scale, border=1, dark="#0B1220", light="#FFFFFF")


def point_url(request, p: QrPoint) -> str:
    return request.build_absolute_uri(f"/f/{p.token}/")


def stats(qs, days: int) -> dict:
    """Ko'rsatkichlar: o'rtacha baho, taqsimot, yo'nalishlar, kunlar bo'yicha."""
    today = timezone.localdate()
    since = today - timedelta(days=days - 1)
    cur = qs.filter(created_at__date__gte=since)
    prev = qs.filter(created_at__date__lt=since, created_at__date__gte=since - timedelta(days=days))
    agg = cur.aggregate(n=Count("id"), avg=Avg("rating"), five=Count("id", filter=Q(rating=5)), low=Count("id", filter=Q(rating__lte=LOW)),
                        with_text=Count("id", filter=~Q(comment="")))
    n = agg["n"] or 0
    pavg = prev.aggregate(a=Avg("rating"))["a"]
    dist = {r["rating"]: r["c"] for r in cur.values("rating").annotate(c=Count("id"))}
    sums = {c: [0, 0] for c, _ in ASPECTS}
    for a in cur.exclude(aspects={}).values_list("aspects", flat=True):
        for c, v in (a or {}).items():
            if c in sums and isinstance(v, int):
                sums[c][0] += v
                sums[c][1] += 1
    by_day = {r["d"]: r for r in cur.values(d=_day()).annotate(c=Count("id"), a=Avg("rating"), low=Count("id", filter=Q(rating__lte=LOW)))}
    span = min(days, 30)
    days_out = []
    for i in range(span - 1, -1, -1):
        d = today - timedelta(days=i)
        r = by_day.get(d)
        days_out.append({"date": d.isoformat(), "count": r["c"] if r else 0, "avg": round(r["a"], 1) if r else None, "low": r["low"] if r else 0})
    complaints = qs.filter(rating__lte=LOW)
    done = complaints.filter(status=Status.DONE, resolved_at__isnull=False, created_at__date__gte=since)
    hours = [max(0, (x.resolved_at - x.created_at).total_seconds() / 3600) for x in done.only("created_at", "resolved_at")]
    return {
        "count": n, "avg": round(agg["avg"], 2) if agg["avg"] else None, "prev_avg": round(pavg, 2) if pavg else None,
        "five_pct": round(100 * (agg["five"] or 0) / n) if n else 0, "low": agg["low"] or 0, "low_pct": round(100 * (agg["low"] or 0) / n) if n else 0,
        "with_text": agg["with_text"] or 0,
        "open": complaints.exclude(status=Status.DONE).count(), "new": complaints.filter(status=Status.NEW).count(),
        "resolve_hours": round(sum(hours) / len(hours), 1) if hours else None,
        "dist": [{"rating": r, "count": dist.get(r, 0), "pct": round(100 * dist.get(r, 0) / n) if n else 0} for r in (5, 4, 3, 2, 1)],
        "aspects": [{"code": c, "label": lbl, "avg": round(sums[c][0] / sums[c][1], 1) if sums[c][1] else None, "count": sums[c][1]} for c, lbl in ASPECTS],
        "days": days_out,
    }


def _day():
    from django.db.models.functions import TruncDate
    return TruncDate("created_at")
