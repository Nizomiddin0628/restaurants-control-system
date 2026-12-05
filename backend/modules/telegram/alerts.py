"""
Rahbar uchun Telegram hisobot va ogohlantirishlar (v64, Dodo IS'dagi AIDA boti uslubida).

AIDA faqat Dodo IS'ga ulanadi, shuning uchun xuddi shu imkoniyatlar RestoPOS botining o'zida:
  • Ogohlantirishlar (voqea bo'lishi bilan): bekor qilingan chek, stop-list, mehmon shikoyati, kam qolgan xomashyo,
    tug'ilgan kunlar, ish yilligi.
  • Hisobotlar (jadval bo'yicha): kunlik hisobot, kuryerlar, tarmoq tushumi (o'tgan hafta bilan — LFL), asosiy ko'rsatkichlar.
  • So'rov bo'yicha: /tushum va /metrika — hozirgi holat.

Ulash (AIDA'dagidek): botda /hisobotlar → turini tanlash → filiallarni belgilash → «Qo'llash».
Shaxsiy chatda ham, guruhda ham ishlaydi (bot guruhga qo'shiladi, rahbar guruhda /hisobotlar yozadi).
Faqat panelga ulangan rahbar (core.dashboard.view) sozlay oladi; filiallar — uning o'z filiallari doirasida.
Panel: Telegram bot → «Rahbar hisobotlari» (kim, qaysi chatga, nima ulagan; o'chirish va namunani ko'rish).

Jadval ai_tick'dan (har 5 daqiqa) tick() orqali; har vaqt (slot) bir marta — AlertSub.sent da belgilanadi.
"""
from __future__ import annotations

import html
import logging
from datetime import date, datetime, time, timedelta

from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Avg, Count, Sum
from django.utils import timezone

from core.events import on

log = logging.getLogger("tgbot")

KINDS: list[dict] = [
    {"code": "cancel", "group": "alert", "icon": "❌", "title": "Bekor qilingan cheklar",
     "desc": "Chek bekor qilinsa yoki pul qaytarilsa: filial, tarkib, summa, kim va nima sababdan", "when": "darhol"},
    {"code": "stop", "group": "alert", "icon": "⛔", "title": "Stop-list",
     "desc": "Taom stop-listga qo'yilsa va qaytarilsa: qaysi taom, kim, qachon", "when": "darhol"},
    {"code": "complaint", "group": "alert", "icon": "⚠️", "title": "Mehmon shikoyati",
     "desc": "Mehmon 1–3 baho qoldirsa: baho, filial, stol, izoh", "when": "darhol"},
    {"code": "stock", "group": "alert", "icon": "📉", "title": "Kam qolgan xomashyo",
     "desc": "Ombordagi mahsulot belgilangan minimumdan kamaysa (har mahsulot kuniga bir marta) va zagotovka normadan kam chiqsa", "when": "darhol"},
    {"code": "birthday", "group": "alert", "icon": "🎂", "title": "Tug'ilgan kunlar",
     "desc": "Bugun tug'ilgan kuni bo'lgan xodimlar: ism, lavozim, filial, yoshi", "when": "har kuni 09:00", "slots": [(9, 0)]},
    {"code": "anniversary", "group": "alert", "icon": "🏅", "title": "Ish yilligi",
     "desc": "Xodimning ishga kirganiga yil to'lishidan 2 hafta va 1 kun oldin", "when": "har kuni 09:00", "slots": [(9, 0)]},
    {"code": "daily", "group": "report", "icon": "📋", "title": "Kunlik hisobot",
     "desc": "Kechagi kun: savdo, cheklar, o'rtacha chek, o'tgan haftaga nisbatan, bekor qilingan, chegirmalar, shikoyatlar, yetkazish",
     "when": "har kuni 09:00", "slots": [(9, 0)]},
    {"code": "couriers", "group": "report", "icon": "🛵", "title": "Kuryerlar hisoboti",
     "desc": "Kecha: har kuryer nechta yetkazdi, o'rtacha vaqt, va'dadan kechikkanlar", "when": "har kuni 09:05", "slots": [(9, 5)]},
    {"code": "revenue", "group": "report", "icon": "💰", "title": "Tarmoq tushumi",
     "desc": "Bugungi tushum filiallar bo'yicha va o'tgan haftaning shu kuni, shu soatigacha bilan solishtirish (LFL)",
     "when": "kuniga 2 marta: 15:00 va 23:00", "slots": [(15, 0), (23, 0)]},
    {"code": "metrics", "group": "report", "icon": "📊", "title": "Asosiy ko'rsatkichlar",
     "desc": "Bugun: savdo, cheklar, o'rtacha chek, kanallar ulushi, yetkazish vaqti, mehmonlar bahosi",
     "when": "kuniga 3 marta: 12:00, 17:00, 21:00", "slots": [(12, 0), (17, 0), (21, 0)]},
]
KIND = {k["code"]: k for k in KINDS}
CMD_MENU = ("/hisobotlar", "/reports", "📈 Hisobotlar")
CMD_REVENUE, CMD_METRICS = ("/tushum", "/revenue"), ("/metrika", "/metrics")
PERM = "core.dashboard.view"
WD = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
MON = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]


# ------------------------------------------------------------------ yordamchilar
def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


def money(v) -> str:
    return f"{int(v or 0):,}".replace(",", " ")


def mln(v) -> str:
    v = int(v or 0)
    return (f"{v / 1_000_000:.1f}".replace(".", ",").replace(",0", "") + " mln") if abs(v) >= 1_000_000 else money(v)


def pct(cur: float, prev: float) -> str:
    if not prev:
        return "—"
    p = round(100 * (cur - prev) / prev, 1)
    return f"{'▲' if p > 0 else '▼' if p < 0 else '•'} {'+' if p > 0 else ''}{str(p).replace('.', ',')}%"


def day_label(d: date) -> str:
    return f"{d.day} {MON[d.month]}, {WD[d.weekday()]}"


def _tenant():
    return getattr(connection, "tenant", None)


def _on(tenant, mod: str) -> bool:
    try:
        return bool(tenant and tenant.module_enabled(mod))
    except Exception:
        return False


def _branches(ids: list[int] | None = None):
    from core.models import Branch
    qs = Branch.objects.filter(deleted_at__isnull=True).order_by("id")
    return qs.filter(pk__in=ids) if ids else qs


def _scope_text(ids: list[int] | None) -> str:
    if not ids:
        return "barcha filiallar"
    names = [b.name for b in _branches(ids)]
    return ", ".join(names) if len(names) <= 3 else f"{len(names)} ta filial"


def _bf(qs, ids, field: str = "branch_id"):
    return qs.filter(**{f"{field}__in": ids}) if ids else qs


def _at(d: date, h: int, m: int = 0) -> datetime:
    return timezone.make_aware(datetime.combine(d, time(h, m)))


# ------------------------------------------------------------------ hisobot matnlari
def _paid(d0: datetime, d1: datetime, ids):
    from modules.pos.models import Order, OrderStatus
    return _bf(Order.objects.filter(status=OrderStatus.PAID, paid_at__gte=d0, paid_at__lt=d1), ids)


def _sum(qs) -> tuple[int, int]:
    r = qs.aggregate(s=Sum("total"), n=Count("id"))
    return int(r["s"] or 0), int(r["n"] or 0)


def daily_text(d: date, ids: list[int] | None = None) -> str | None:
    """Kechagi kun (d) bo'yicha restoran hisoboti."""
    tenant = _tenant()
    if not _on(tenant, "pos"):
        return None
    a, b = _at(d, 0), _at(d + timedelta(days=1), 0)
    s, n = _sum(_paid(a, b, ids))
    ps, pn = _sum(_paid(a - timedelta(days=7), b - timedelta(days=7), ids))
    lines = [f"📋 <b>Kunlik hisobot · {day_label(d)}</b>", f"<i>{esc(_scope_text(ids))}</i>", "",
             f"💰 Savdo: <b>{money(s)}</b> so'm  {pct(s, ps)} o'tgan haftaga",
             f"🧾 Cheklar: <b>{n}</b>  {pct(n, pn)} · o'rtacha chek {money(s // n if n else 0)} so'm"]
    brs = list(_branches(ids))
    if len(brs) > 1:
        for br in brs:
            bs, bn = _sum(_paid(a, b, [br.pk]))
            bps, _ = _sum(_paid(a - timedelta(days=7), b - timedelta(days=7), [br.pk]))
            lines.append(f"   • {esc(br.name)}: {mln(bs)} ({bn} chek) {pct(bs, bps)}")
    try:
        from modules.pos.models import OrderEvent
        ev = _bf(OrderEvent.objects.filter(at__gte=a, at__lt=b), ids)
        c = ev.filter(kind__in=["cancel", "refund"]).aggregate(n=Count("id"), s=Sum("amount"))
        dsc = ev.filter(kind="discount").aggregate(n=Count("id"), s=Sum("amount"))
        lines.append(f"❌ Bekor va qaytarilgan: {c['n'] or 0} ta · {money(c['s'])} so'm")
        lines.append(f"🏷 Qo'lda chegirma: {dsc['n'] or 0} ta · {money(dsc['s'])} so'm")
    except Exception:
        log.debug("daily: events", exc_info=True)
    if _on(tenant, "guest"):
        try:
            from modules.guest.models import LOW, Feedback
            fb = _bf(Feedback.objects.filter(created_at__gte=a, created_at__lt=b), ids)
            r = fb.aggregate(avg=Avg("rating"), n=Count("id"))
            low = fb.filter(rating__lte=LOW).count()
            if r["n"]:
                lines.append(f"⭐ Mehmonlar bahosi: {str(round(r['avg'], 2)).replace('.', ',')} ({r['n']} ta fikr) · shikoyat {low}")
        except Exception:
            log.debug("daily: guest", exc_info=True)
    if _on(tenant, "delivery"):
        try:
            from modules.delivery.models import Delivery
            dl = list(_bf(Delivery.objects.filter(delivered_at__gte=a, delivered_at__lt=b), ids).values_list("created_at", "delivered_at", "promised_at"))
            if dl:
                avg = sum((x[1] - x[0]).total_seconds() for x in dl) / len(dl) / 60
                late = sum(1 for x in dl if x[2] and x[1] > x[2])
                lines.append(f"🛵 Yetkazish: {len(dl)} ta · o'rtacha {round(avg)} daq · kechikkan {late}")
        except Exception:
            log.debug("daily: delivery", exc_info=True)
    return "\n".join(lines)


def couriers_text(d: date, ids: list[int] | None = None) -> str | None:
    if not _on(_tenant(), "delivery"):
        return None
    from modules.delivery.models import Delivery
    a, b = _at(d, 0), _at(d + timedelta(days=1), 0)
    rows: dict = {}
    for name, c0, c1, prom in _bf(Delivery.objects.filter(delivered_at__gte=a, delivered_at__lt=b, courier__isnull=False), ids) \
            .values_list("courier__name", "created_at", "delivered_at", "promised_at"):
        r = rows.setdefault(name, [0, 0.0, 0])
        r[0] += 1
        r[1] += (c1 - c0).total_seconds() / 60
        r[2] += 1 if prom and c1 > prom else 0
    if not rows:
        return None
    total = sum(r[0] for r in rows.values())
    lines = [f"🛵 <b>Kuryerlar · {day_label(d)}</b>", f"<i>{esc(_scope_text(ids))}</i> · jami {total} ta yetkazish", ""]
    for name, (k, mins, late) in sorted(rows.items(), key=lambda x: -x[1][0]):
        lines.append(f"• <b>{esc(name)}</b> — {k} ta · o'rtacha {round(mins / k)} daq" + (f" · ⏰ kechikkan {late}" if late else ""))
    worst = max(rows.items(), key=lambda x: (x[1][2] / x[1][0], x[1][2]))
    if worst[1][2]:
        lines += ["", f"Diqqat: <b>{esc(worst[0])}</b> — {worst[1][2]} ta buyurtma va'da qilingan vaqtdan kech yetkazilgan."]
    return "\n".join(lines)


def revenue_text(now: datetime | None = None, ids: list[int] | None = None) -> str | None:
    """Tarmoq tushumi: bugun hozirgacha va o'tgan haftaning shu kuni shu vaqtgacha (LFL)."""
    if not _on(_tenant(), "pos"):
        return None
    now = timezone.localtime(now or timezone.now())
    a = _at(now.date(), 0)
    wa, wn = a - timedelta(days=7), now - timedelta(days=7)
    s, n = _sum(_paid(a, now, ids))
    ps, _ = _sum(_paid(wa, wn, ids))
    lines = [f"💰 <b>Tarmoq tushumi · {now:%H:%M}</b>", f"<i>{day_label(now.date())} · {esc(_scope_text(ids))}</i>", "",
             f"Jami: <b>{money(s)}</b> so'm · {n} chek", f"O'tgan {WD[now.weekday()]} shu vaqtgacha: {money(ps)} so'm · LFL {pct(s, ps)}"]
    brs = list(_branches(ids))
    if len(brs) > 1:
        lines.append("")
        for br in brs:
            bs, bn = _sum(_paid(a, now, [br.pk]))
            bps, _ = _sum(_paid(wa, wn, [br.pk]))
            lines.append(f"• {esc(br.name)}: <b>{mln(bs)}</b> ({bn} chek) · {pct(bs, bps)}")
    return "\n".join(lines)


def metrics_text(now: datetime | None = None, ids: list[int] | None = None) -> str | None:
    tenant = _tenant()
    if not _on(tenant, "pos"):
        return None
    now = timezone.localtime(now or timezone.now())
    a = _at(now.date(), 0)
    qs = _paid(a, now, ids)
    s, n = _sum(qs)
    lines = [f"📊 <b>Asosiy ko'rsatkichlar · {now:%H:%M}</b>", f"<i>{day_label(now.date())} · {esc(_scope_text(ids))}</i>", "",
             f"💰 Savdo: <b>{money(s)}</b> so'm", f"🧾 Cheklar: <b>{n}</b> · o'rtacha chek {money(s // n if n else 0)} so'm"]
    if n:
        by = dict(qs.order_by().values("type").annotate(x=Sum("total")).values_list("type", "x"))
        names = {"dine_in": "zal", "takeaway": "olib ketish", "delivery": "yetkazish"}
        lines.append("📦 Kanallar: " + ", ".join(f"{names.get(k, k)} {round(100 * (v or 0) / s)}%" for k, v in sorted(by.items(), key=lambda x: -(x[1] or 0)) if s))
        cost = qs.aggregate(c=Sum("cost_total"))["c"] or 0
        if cost:
            lines.append(f"🥘 Food cost: {str(round(100 * cost / s, 1)).replace('.', ',')}%")
    if _on(tenant, "delivery"):
        try:
            from modules.delivery.models import Delivery
            dl = list(_bf(Delivery.objects.filter(delivered_at__gte=a, delivered_at__lte=now), ids).values_list("created_at", "delivered_at", "promised_at"))
            way = _bf(Delivery.objects.filter(delivered_at__isnull=True, created_at__gte=a).exclude(status__in=["done", "cancelled"]), ids).count()
            if dl or way:
                avg = round(sum((x[1] - x[0]).total_seconds() for x in dl) / len(dl) / 60) if dl else 0
                late = sum(1 for x in dl if x[2] and x[1] > x[2])
                lines.append(f"🛵 Yetkazish: {len(dl)} ta yetkazildi (o'rtacha {avg} daq, kechikkan {late}) · hozir yo'lda/oshxonada {way}")
        except Exception:
            log.debug("metrics: delivery", exc_info=True)
    if _on(tenant, "guest"):
        try:
            from modules.guest.models import LOW, Feedback
            fb = _bf(Feedback.objects.filter(created_at__gte=a, created_at__lte=now), ids)
            r = fb.aggregate(avg=Avg("rating"), n=Count("id"))
            if r["n"]:
                lines.append(f"⭐ Mehmonlar bahosi: {str(round(r['avg'], 2)).replace('.', ',')} ({r['n']} ta) · shikoyat {fb.filter(rating__lte=LOW).count()}")
        except Exception:
            log.debug("metrics: guest", exc_info=True)
    return "\n".join(lines)


def birthday_text(d: date, ids: list[int] | None = None) -> str | None:
    if not _on(_tenant(), "hr"):
        return None
    from modules.hr.models import Employee
    emps = [e for e in _bf(Employee.objects.filter(is_active=True, birth_date__month=d.month, birth_date__day=d.day)
                           .select_related("user", "position", "branch"), ids)]
    if not emps:
        return None
    lines = [f"🎂 <b>Bugun tug'ilgan kun · {day_label(d)}</b>", ""]
    for e in emps:
        age = d.year - e.birth_date.year
        lines.append(f"• <b>{esc(e)}</b> — {esc(e.position.name if e.position else 'xodim')}"
                     + (f", {esc(e.branch.name)}" if e.branch else "") + f" · {age} yosh")
    lines += ["", "Tabriklashni unutmang 🎉"]
    return "\n".join(lines)


def anniversary_text(d: date, ids: list[int] | None = None) -> str | None:
    if not _on(_tenant(), "hr"):
        return None
    from modules.hr.models import Employee
    out = []
    for ahead in (14, 1):
        t = d + timedelta(days=ahead)
        for e in _bf(Employee.objects.filter(is_active=True, hire_date__month=t.month, hire_date__day=t.day, hire_date__year__lt=t.year)
                     .select_related("user", "position", "branch"), ids):
            yrs = t.year - e.hire_date.year
            out.append(f"• <b>{esc(e)}</b> — {esc(e.position.name if e.position else 'xodim')}" + (f", {esc(e.branch.name)}" if e.branch else "")
                       + f" · {t.day} {MON[t.month]} kuni <b>{yrs} yil</b> ({'2 haftadan' if ahead == 14 else 'ertaga'})")
    if not out:
        return None
    return "\n".join(["🏅 <b>Ish yilligi yaqinlashmoqda</b>", "", *out, "", "Jamoa oldida tabriklash va sovg'a tayyorlash vaqti."])


def build(kind: str, ids: list[int] | None = None, now: datetime | None = None) -> str | None:
    """Jadvaldagi hisobot matni. Kunlik va kuryerlar — kechagi kun, qolgani — bugun."""
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    if kind == "daily":
        return daily_text(today - timedelta(days=1), ids)
    if kind == "couriers":
        return couriers_text(today - timedelta(days=1), ids)
    if kind == "revenue":
        return revenue_text(now, ids)
    if kind == "metrics":
        return metrics_text(now, ids)
    if kind == "birthday":
        return birthday_text(today, ids)
    if kind == "anniversary":
        return anniversary_text(today, ids)
    return None


# ------------------------------------------------------------------ yuborish
def _subs(kind: str, branch_id: int | None = None):
    from .models import AlertSub
    for s in AlertSub.objects.filter(kind=kind, enabled=True):
        if branch_id is None or not s.branch_ids or branch_id in s.branch_ids:
            yield s


DEMO_CHAT = -2_000_000_000_000        # namuna restoran chatlari: bundan kichik id Telegram'da bo'lmaydi — xabar yuborilmaydi


def _send(sub, text: str, markup: dict | None = None) -> bool:
    from integrations.telegram import send_message

    from .models import AlertSub
    ok = True if sub.chat_id <= DEMO_CHAT else send_message(sub.chat_id, text, reply_markup=markup)
    if ok:
        AlertSub.objects.filter(pk=sub.pk).update(last_sent_at=timezone.now())
    return ok


def push(kind: str, branch_id: int | None, text: str) -> int:
    """Voqea ogohlantirishi: shu turga ulangan va filiali mos chatlarga. Tranzaksiya tugagach yuboriladi."""
    subs = list(_subs(kind, branch_id))
    if not subs:
        return 0

    def go():
        for s in subs:
            try:
                _send(s, text)
            except Exception:
                log.exception("alert push %s", kind)
    transaction.on_commit(go)
    return len(subs)


def tick(tenant, now: datetime | None = None) -> int:
    """ai_tick'dan har 5 daqiqada: vaqti kelgan jadvaldagi hisobotlarni yuboradi (har vaqt bir marta, 3 soat ichida)."""
    from .models import AlertSub
    now = timezone.localtime(now or timezone.now())
    sent = 0
    for sub in AlertSub.objects.filter(enabled=True, kind__in=[k for k, v in KIND.items() if v.get("slots")]):
        for h, m in KIND[sub.kind]["slots"]:
            at = _at(now.date(), h, m)
            key = f"{now:%Y-%m-%d}T{h:02d}{m:02d}"
            if not (at <= now < at + timedelta(hours=3)) or key in (sub.sent or {}):
                continue
            text = None
            try:
                text = build(sub.kind, sub.branch_ids or None, now)
            except Exception:
                log.exception("alert build %s", sub.kind)
            if text and _send(sub, text):
                sent += 1
            marks = dict(sub.sent or {})
            marks[key] = now.isoformat(timespec="minutes")
            sub.sent = dict(sorted(marks.items())[-12:])
            AlertSub.objects.filter(pk=sub.pk).update(sent=sub.sent)
    return sent


# ------------------------------------------------------------------ voqealar → ogohlantirish
@on("pos.order_cancelled")
def on_cancel(payload: dict) -> None:
    from modules.pos.models import Order
    o = Order.objects.select_related("branch", "cancelled_by").filter(pk=payload.get("order_id")).first()
    if o is None:
        return
    at = timezone.localtime(o.cancelled_at or timezone.now())
    items = ", ".join(f"{i.name} ×{i.qty}" for i in o.items.all()[:8])
    refund = bool(o.paid_at)
    who = o.cancelled_by.full_name if o.cancelled_by_id else "tizim"
    text = (f"{'↩️ <b>Pul qaytarildi</b>' if refund else '❌ <b>Chek bekor qilindi</b>'} · #{o.number}\n"
            f"{esc(o.branch.name if o.branch else '')} · {at:%H:%M}\n"
            f"{esc(items) or '—'}\n"
            f"Summa: <b>{money(o.total)}</b> so'm\n"
            f"Kim: {esc(who)}" + (f" · sabab: «{esc(o.cancel_reason)}»" if o.cancel_reason else ""))
    push("cancel", o.branch_id, text)


@on("catalog.stop_changed")
def on_stop(payload: dict) -> None:
    now = timezone.localtime()
    text = ((f"⛔ <b>Stop-listga qo'yildi:</b> {esc(payload.get('name'))}" if payload.get("on") else
             f"✅ <b>Stop-listdan chiqdi:</b> {esc(payload.get('name'))}")
            + f"\n{now:%H:%M}" + (f" · {esc(payload.get('by'))}" if payload.get("by") else ""))
    push("stop", None, text)


@on("guest.complaint")
def on_complaint(payload: dict) -> None:
    from modules.guest.models import Feedback
    fb = Feedback.objects.select_related("branch").filter(pk=payload.get("feedback_id")).first()
    if fb is None:
        return
    at = timezone.localtime(fb.created_at)
    text = (f"⚠️ <b>Mehmon shikoyati</b> · {'★' * fb.rating}{'☆' * (5 - fb.rating)} ({fb.rating}/5)\n"
            f"{esc(fb.branch.name if fb.branch else '')}{' · ' + esc(fb.place) if fb.place else ''} · {at:%d.%m %H:%M}\n"
            + (f"«{esc(fb.comment[:300])}»\n" if fb.comment else "")
            + "Panel → Mehmonlar fikri → Shikoyatlar")
    push("complaint", fb.branch_id, text)


@on("inventory.low_stock")
def on_low_stock(payload: dict) -> None:
    t = _tenant()
    key = f"al:low:{getattr(t, 'schema_name', '')}:{payload.get('ingredient_id')}:{timezone.localdate():%Y%m%d}"
    if not cache.add(key, 1, 26 * 3600):
        return
    text = (f"📉 <b>Kam qoldi:</b> {esc(payload.get('product_name'))} — {esc(payload.get('qty'))}"
            + (f" (minimum {esc(payload.get('min'))})" if payload.get("min") else "") + "\nOmbor → Xarid rejasi")
    push("stock", payload.get("branch_id"), text)


@on("inventory.low_yield")
def on_low_yield(payload: dict) -> None:
    """v67: zagotovka partiyasi normadan kam chiqdi (oshpaz sababini yozgan)."""
    y = payload.get("yield")
    text = (f"⚖️ <b>Zagotovka kam chiqdi:</b> {esc(payload.get('semi'))} — {y:g}% (norma {payload.get('norm', 0):g}%)"
            + f"\nPartiya #{esc(payload.get('number'))}" + (f" · {esc(payload.get('cook'))}" if payload.get("cook") else "")
            + (f"\nSababi: «{esc(payload.get('note'))}»" if payload.get("note") else "")
            + "\nPanel → Ishlab chiqarish → Chiqim nazorati")
    push("stock", payload.get("branch_id"), text)


# ------------------------------------------------------------------ bot: /hisobotlar, /tushum, /metrika
def _call(method: str, data: dict) -> dict:
    from integrations.telegram import call
    return call(method, data)


def _staff(from_id) -> object | None:
    from core.models import User
    u = User.objects.filter(telegram_id=from_id, is_active=True).first() if from_id else None
    return u if u is not None and u.has_perm_code(PERM) else None


def _allowed(u) -> list:
    sc = u.branch_scope()
    return list(_branches(sorted(sc)) if sc is not None else _branches())


def _menu(chat_id: int) -> tuple[str, dict]:
    from .models import AlertSub
    subs = {s.kind: s for s in AlertSub.objects.filter(chat_id=chat_id)}
    rows = []
    for k in KINDS:
        s = subs.get(k["code"])
        on = bool(s and s.enabled)
        rows.append([{"text": f"{'✅' if on else '◻️'} {k['icon']} {k['title']}" + (f" · {_scope_text(s.branch_ids)}" if on and s.branch_ids else ""),
                      "callback_data": f"al:k:{k['code']}"}])
    tail = []
    if any(s.enabled for s in subs.values()):
        tail.append({"text": "🔕 Hammasini o'chirish", "callback_data": "al:off"})
    tail.append({"text": "✖️ Yopish", "callback_data": "al:x"})
    rows.append(tail)
    text = ("📈 <b>Hisobot va ogohlantirishlar</b>\n"
            "Qaysilari shu chatga kelsin? Tanlang — keyin filiallarni belgilaysiz.\n\n"
            "🔔 <b>Ogohlantirishlar</b> — voqea bo'lishi bilan: bekor qilingan chek, stop-list, shikoyat, kam qolgan xomashyo, "
            "tug'ilgan kun va ish yilligi.\n"
            "📋 <b>Hisobotlar</b> — jadval bo'yicha: kunlik, kuryerlar, tarmoq tushumi, asosiy ko'rsatkichlar.\n\n"
            "Hozirgi holatni so'rash: /tushum — tarmoq tushumi, /metrika — asosiy ko'rsatkichlar.")
    return text, {"inline_keyboard": rows}


def _sel_key(chat_id, code) -> str:
    return f"al:sel:{getattr(_tenant(), 'schema_name', '')}:{chat_id}:{code}"


def _kind_screen(chat_id: int, code: str, u) -> tuple[str, dict]:
    from .models import AlertSub
    k = KIND[code]
    brs = _allowed(u)
    s = AlertSub.objects.filter(chat_id=chat_id, kind=code).first()
    sel = cache.get(_sel_key(chat_id, code))
    if sel is None:
        sel = (s.branch_ids or [b.pk for b in brs]) if s and s.enabled else [b.pk for b in brs]
        cache.set(_sel_key(chat_id, code), sel, 3600)
    rows = [[{"text": f"{'✅' if b.pk in sel else '◻️'} {b.name}", "callback_data": f"al:b:{code}:{b.pk}"}] for b in brs]
    if len(brs) > 1:
        rows.append([{"text": "Barcha filiallar", "callback_data": f"al:ba:{code}"}])
    act = [{"text": "✅ Qo'llash", "callback_data": f"al:ok:{code}"}]
    if s and s.enabled:
        act.append({"text": "🔕 O'chirish", "callback_data": f"al:del:{code}"})
    rows += [act, [{"text": "‹ Orqaga", "callback_data": "al:m"}]]
    state = "✅ Hozir ulangan" if s and s.enabled else "◻️ Hali ulanmagan"
    return (f"{k['icon']} <b>{k['title']}</b>\n{k['desc']}\n🕘 {k['when']}\n{state}\n\nQaysi filiallar bo'yicha? Belgilang va «Qo'llash»ni bosing."), \
        {"inline_keyboard": rows}


def _edit(chat_id, mid, text: str, kb: dict | None) -> None:
    data = {"chat_id": chat_id, "message_id": mid, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True}
    if kb:
        data["reply_markup"] = kb
    _call("editMessageText", data)


def _reply(chat_id, text: str, kb: dict | None = None) -> None:
    from integrations.telegram import send_message
    send_message(chat_id, text, reply_markup=kb)


def handle_callback(tenant, cq: dict) -> None:
    from .models import AlertSub
    msg = cq.get("message") or {}
    chat = msg.get("chat") or {}
    chat_id, mid = chat.get("id"), msg.get("message_id")
    data = (cq.get("data") or "")[3:]
    u = _staff((cq.get("from") or {}).get("id"))
    if u is None:
        _call("answerCallbackQuery", {"callback_query_id": cq.get("id"), "text": "Bu sozlama faqat rahbarlar uchun.", "show_alert": True})
        return
    note = ""
    parts = data.split(":")
    title = (chat.get("title") or u.full_name or "")[:120]
    if parts[0] == "m":
        _edit(chat_id, mid, *_menu(chat_id))
    elif parts[0] == "x":
        _call("deleteMessage", {"chat_id": chat_id, "message_id": mid})
    elif parts[0] == "off":
        n = AlertSub.objects.filter(chat_id=chat_id, enabled=True).update(enabled=False)
        note = f"{n} tasi o'chirildi"
        _edit(chat_id, mid, *_menu(chat_id))
    elif parts[0] == "k" and parts[1] in KIND:
        _edit(chat_id, mid, *_kind_screen(chat_id, parts[1], u))
    elif parts[0] in ("b", "ba") and parts[1] in KIND:
        code, allowed = parts[1], [b.pk for b in _allowed(u)]
        sel = cache.get(_sel_key(chat_id, code)) or []
        if parts[0] == "ba":
            sel = allowed
        else:
            bid = int(parts[2]) if parts[2].isdigit() else 0
            if bid in allowed:
                sel = [x for x in sel if x != bid] if bid in sel else [*sel, bid]
        cache.set(_sel_key(chat_id, code), sel, 3600)
        _edit(chat_id, mid, *_kind_screen(chat_id, code, u))
    elif parts[0] == "ok" and parts[1] in KIND:
        code, allowed = parts[1], [b.pk for b in _allowed(u)]
        sel = [x for x in (cache.get(_sel_key(chat_id, code)) or []) if x in allowed]
        if not sel:
            _call("answerCallbackQuery", {"callback_query_id": cq.get("id"), "text": "Kamida bitta filialni belgilang", "show_alert": True})
            return
        everything = u.branch_scope() is None and set(sel) == {b.pk for b in _branches()}
        AlertSub.objects.update_or_create(chat_id=chat_id, kind=code, defaults={
            "branch_ids": [] if everything else sorted(sel), "enabled": True, "user": u, "chat_title": title})
        cache.delete(_sel_key(chat_id, code))
        k = KIND[code]
        _edit(chat_id, mid, f"✅ <b>Ulandi:</b> {k['icon']} {k['title']}\n{_scope_text([] if everything else sel)} · {k['when']}",
              {"inline_keyboard": [[{"text": "‹ Boshqa hisobotlar", "callback_data": "al:m"}]]})
        if k["group"] == "report":                 # AIDA'dagidek: darhol hozirgi holat namunasi
            text = build(code, None if everything else sel)
            if text:
                _reply(chat_id, "<i>Namuna — hozirgi holat:</i>\n\n" + text)
        note = "Ulandi"
    elif parts[0] == "del" and parts[1] in KIND:
        AlertSub.objects.filter(chat_id=chat_id, kind=parts[1]).update(enabled=False)
        cache.delete(_sel_key(chat_id, parts[1]))
        note = "O'chirildi"
        _edit(chat_id, mid, *_menu(chat_id))
    _call("answerCallbackQuery", {"callback_query_id": cq.get("id"), **({"text": note} if note else {})})


def maybe_handle(tenant, upd: dict) -> bool:
    """Webhook'dan: «al:» tugmalari va /hisobotlar, /tushum, /metrika buyruqlari (shaxsiy chat va guruh)."""
    cq = upd.get("callback_query")
    if cq:
        if not str(cq.get("data") or "").startswith("al:"):
            return False
        handle_callback(tenant, cq)
        return True
    msg = upd.get("message") or {}
    text = (msg.get("text") or "").strip()
    cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else text
    if cmd not in (*CMD_MENU, *CMD_REVENUE, *CMD_METRICS):
        return False
    chat = msg.get("chat") or {}
    u = _staff((msg.get("from") or {}).get("id"))
    if u is None:
        _reply(chat.get("id"), "📈 Hisobotlar faqat rahbarlar uchun. Avval shu botda telefon raqamingizni ulang (/start), "
                               "keyin /hisobotlar yozing.")
        return True
    sc = u.branch_scope()
    ids = sorted(sc) if sc is not None else None
    if cmd in CMD_MENU:
        _reply(chat.get("id"), *_menu(chat.get("id")))
    elif cmd in CMD_REVENUE:
        _reply(chat.get("id"), revenue_text(None, ids) or "Kassa moduli yoqilmagan.")
    else:
        _reply(chat.get("id"), metrics_text(None, ids) or "Kassa moduli yoqilmagan.")
    return True
