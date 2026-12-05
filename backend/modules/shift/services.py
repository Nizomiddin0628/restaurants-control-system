"""Smena boshqaruvi — umumiy mantiq: bugungi smena holati, joylar, soatlar bo'yicha qamrov, topshirish ko'rsatkichlari.

Asosiy ma'lumot HR modulida (ShiftPlan — reja, Attendance — keldi/ketdi). Bu yerda ular smena menejeri ko'zi bilan yig'iladi.
Boshqa modullar (kassa, yetkazish, mehmonlar, vazifalar, chek-listlar) faqat yoqilgan bo'lsa va o'qish uchun ishlatiladi.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from core.models import User
from modules.hr.models import Attendance, Employee, ShiftPlan

from .models import Absence, Break, Duty, Handover, HandoverStatus, Station, StationKind

log = logging.getLogger("shift")

DEFAULT_TEMPLATES = [
    {"code": "morning", "name": "Ertalabki", "start": "08:00", "end": "16:00"},
    {"code": "day", "name": "Kunduzgi", "start": "10:00", "end": "19:00"},
    {"code": "evening", "name": "Kechki", "start": "15:00", "end": "23:00"},
    {"code": "full", "name": "To'liq", "start": "09:00", "end": "21:00"},
]
DEFAULT_STATIONS = [("Kassa", StationKind.CASH, 1), ("Issiq sex", StationKind.KITCHEN, 1), ("Sovuq sex va zagotovka", StationKind.KITCHEN, 1),
                    ("Zal", StationKind.HALL, 2), ("Yetkazish va call", StationKind.DELIVERY, 0), ("Tozalik", StationKind.CLEAN, 0),
                    ("Smena boshqaruvi", StationKind.LEAD, 1)]
HANDOVER_ITEMS = [("cash", "Kassa sanab topshirildi"), ("kitchen", "Oshxona toza, jihozlar ishlayapti"), ("hall", "Zal va hojatxona tartibda"),
                  ("stop", "Stop-list va qoldiqlar tekshirildi"), ("prep", "Zagotovka keyingi smenaga yetarli"), ("keys", "Kalitlar va hujjatlar joyida")]
HOURS = list(range(7, 24))


def conf(tenant) -> dict:
    c = ((getattr(tenant, "settings", None) or {}).get("modules") or {}).get("shift") or {}

    def num(k, d, lo, hi):
        try:
            return max(lo, min(hi, int(c.get(k, d))))
        except (TypeError, ValueError):
            return d
    tpl = c.get("templates") if isinstance(c.get("templates"), list) and c.get("templates") else DEFAULT_TEMPLATES
    return {"late_alert_min": num("late_alert_min", 15, 0, 240), "absent_after_min": num("absent_after_min", 60, 10, 480), "templates": tpl}


def aware(d: date, t: time) -> datetime:
    return timezone.make_aware(datetime.combine(d, t))


def span(d: date, start: time, end: time) -> tuple[datetime, datetime]:
    a, b = aware(d, start), aware(d, end)
    if b <= a:
        b += timedelta(days=1)
    return a, b


def ensure_stations(branch) -> list[Station]:
    if not Station.objects.filter(branch=branch).exists():
        for i, (name, kind, need) in enumerate(DEFAULT_STATIONS):
            Station.objects.create(branch=branch, name=name, kind=kind, need=need, sort_order=i)
    return list(Station.objects.filter(branch=branch, is_active=True))


def kind_of(e: Employee) -> str:
    """Lavozim bo'limidan ish joyi turi."""
    p = e.position
    name, dep = ((p.name if p else "") or "").lower(), ((p.department if p else "") or "").lower()
    if "kuryer" in name or "call" in name or "yetkaz" in dep:
        return StationKind.DELIVERY
    if "kassa" in dep or "kassir" in name:
        return StationKind.CASH
    if "oshxona" in dep or "oshpaz" in name:
        return StationKind.KITCHEN
    if "tozalik" in dep or "tozalov" in name:            # «tozalik» so'zida «zal» bor — avval tekshiriladi
        return StationKind.CLEAN
    if "zal" in dep or "ofitsiant" in name or "xostes" in name:
        return StationKind.HALL
    if "menejer" in name or "boshqaruv" in dep:
        return StationKind.LEAD
    return StationKind.OTHER


def default_station(e: Employee, stations: list[Station]) -> Station | None:
    k = kind_of(e)
    same = [s for s in stations if s.kind == k]
    if not same:
        return None
    if k == StationKind.KITCHEN and len(same) > 1 and "yordamchi" in ((e.position.name if e.position else "") or "").lower():
        return same[1]
    return same[0]


# ------------------------------------------------------------------ bugungi smena
def _people_qs(branch):
    return Employee.objects.filter(is_active=True, branch=branch).select_related("user", "position")


def collect(branch, day: date) -> dict:
    """Shu filial va kun bo'yicha: rejalar, davomat, o'rinlar, tanaffuslar (xodim id bo'yicha)."""
    emps = {e.pk: e for e in _people_qs(branch)}
    duties = {d.employee_id: d for d in Duty.objects.filter(date=day).filter(Q(branch=branch) | Q(employee_id__in=list(emps))).select_related("station", "covers__user")}
    for d in duties.values():                                  # boshqa filialdan yordamga chiqqanlar
        if d.employee_id not in emps and d.branch_id == branch.pk:
            e = Employee.objects.select_related("user", "position").filter(pk=d.employee_id, is_active=True).first()
            if e:
                emps[e.pk] = e
    ids = list(emps)
    plans: dict = defaultdict(list)
    for p in ShiftPlan.objects.filter(date=day, employee_id__in=ids).order_by("start"):
        plans[p.employee_id].append(p)
    att: dict = defaultdict(list)
    d0 = aware(day, time(0, 0))
    for a in Attendance.objects.filter(employee_id__in=ids, check_in__gte=d0 - timedelta(hours=4), check_in__lt=d0 + timedelta(days=1)).order_by("check_in"):
        if timezone.localtime(a.check_in).date() == day or (a.check_out is None and timezone.localtime(a.check_in).date() == day - timedelta(days=1)):
            att[a.employee_id].append(a)
    brk: dict = defaultdict(list)
    for b in Break.objects.filter(date=day, employee_id__in=ids):
        brk[b.employee_id].append(b)
    return {"emps": emps, "plans": plans, "att": att, "duties": duties, "breaks": brk}


def person(e: Employee, day: date, now: datetime, data: dict, stations: list[Station], cfg: dict) -> dict | None:
    plans, att, duty, brk = data["plans"].get(e.pk, []), data["att"].get(e.pk, []), data["duties"].get(e.pk), data["breaks"].get(e.pk, [])
    if not plans and not att and not duty:
        return None
    ps = pe = None
    if plans:
        ps = min(span(day, p.start, p.end)[0] for p in plans)
        pe = max(span(day, p.start, p.end)[1] for p in plans)
    first_in = att[0].check_in if att else None
    open_a = next((a for a in att if a.check_out is None), None)
    last_out = max((a.check_out for a in att if a.check_out), default=None)
    open_b = next((b for b in brk if b.ended_at is None), None)
    late_min = max((a.late_minutes for a in att), default=0)
    if open_a:
        status = "break" if open_b else "work"
    elif att:
        status = "left"
    elif duty and duty.absence:
        status = "absent"
    elif ps:
        if now < ps:
            status = "soon" if (ps - now) <= timedelta(minutes=60) else "later"
        elif now >= pe or (now - ps) >= timedelta(minutes=cfg["absent_after_min"]):
            status = "absent"
        else:
            status = "late"
            late_min = int((now - ps).total_seconds() // 60)
    else:
        status = "later"
    worked = 0
    for a in att:
        worked += int(((a.check_out or now) - a.check_in).total_seconds() // 60)
    worked -= sum(b.minutes for b in brk)
    st = duty.station if duty and duty.station_id else default_station(e, stations)
    return {
        "id": e.pk, "user_id": str(e.user_id), "name": e.user.full_name or e.user.phone, "phone": e.user.phone,
        "position": e.position.name if e.position else "", "kind": kind_of(e),
        "station": {"id": st.pk, "name": st.name} if st else None, "status": status,
        "plan": {"start": timezone.localtime(ps).isoformat(), "end": timezone.localtime(pe).isoformat(), "hours": round((pe - ps).total_seconds() / 3600, 1)} if ps else None,
        "in": first_in.isoformat() if first_in else None, "out": last_out.isoformat() if (last_out and not open_a) else None,
        "late_min": late_min, "worked_min": max(0, worked),
        "breaks": [{"start": b.started_at.isoformat(), "end": b.ended_at.isoformat() if b.ended_at else None} for b in brk],
        "absence": duty.absence if duty else "", "absence_label": duty.get_absence_display() if duty and duty.absence else "",
        "covers": (duty.covers.user.full_name if duty and duty.covers_id else None), "note": duty.note if duty else "",
        "spans": [{"in": a.check_in.isoformat(), "out": a.check_out.isoformat() if a.check_out else None} for a in att],
        "_ps": ps, "_pe": pe, "_sp": [(a.check_in, a.check_out) for a in att],      # ichki (vaqt solishtirish uchun), javobga chiqmaydi
    }


def _sales(tenant, branch, a: datetime, b: datetime) -> dict | None:
    if not tenant.module_enabled("pos"):
        return None
    try:
        from django.db.models import Count, Sum

        from modules.pos.models import Order
        q = Order.objects.filter(branch=branch, status="paid", paid_at__gte=a, paid_at__lt=b)
        r = q.aggregate(s=Sum("total"), n=Count("id"))
        return {"total": int(r["s"] or 0), "orders": int(r["n"] or 0), "qs": q}
    except Exception:
        log.exception("smena: savdo")
        return None


def board(tenant, branch, day: date, now: datetime | None = None, *, money: bool = True) -> dict:
    now = now or timezone.now()
    cfg = conf(tenant)
    stations = ensure_stations(branch)
    data = collect(branch, day)
    rows = [r for r in (person(e, day, now, data, stations, cfg) for e in data["emps"].values()) if r]
    order = {"late": 0, "work": 1, "break": 2, "soon": 3, "later": 4, "absent": 5, "left": 6}
    rows.sort(key=lambda r: (order.get(r["status"], 9), r["_ps"] or aware(day, time(23, 59)), r["name"]))
    planned = [r for r in rows if r["plan"]]
    working = [r for r in rows if r["status"] in ("work", "break")]
    plan_h = round(sum(r["plan"]["hours"] for r in planned), 1)
    fact_h = round(sum(r["worked_min"] for r in rows) / 60, 1)
    # joylar: hozir kim turibdi va kim turishi kerak
    cov = []
    for s in stations:
        here = [r for r in working if r["station"] and r["station"]["id"] == s.pk]
        should = [r for r in planned if r["station"] and r["station"]["id"] == s.pk and r["_ps"] <= now < r["_pe"]]
        live = day == timezone.localdate() and 10 <= timezone.localtime(now).hour < 23
        # bad — rejada bor, lekin joyida yo'q (kechikdi/kelmadi); warn — rejaning o'zi me'yordan kam
        tone = "bad" if live and len(here) < min(s.need or len(should), len(should)) else "warn" if live and s.need and len(should) < s.need else ""
        cov.append({"id": s.pk, "name": s.name, "kind": s.kind, "need": s.need, "now": len(here), "planned": len(should), "tone": tone})
    # soatlar bo'yicha: rejadagi odamlar, haqiqatda bor odamlar, buyurtmalar
    d0 = aware(day, time(0, 0))
    sales = _sales(tenant, branch, d0, min(now, d0 + timedelta(days=1))) if money else None
    per_hour = defaultdict(int)
    if sales:
        for t in sales["qs"].values_list("paid_at", flat=True):
            per_hour[timezone.localtime(t).hour] += 1
    hours = []
    for h in HOURS:
        mid = aware(day, time(h, 30))
        pl = sum(1 for r in planned if r["_ps"] <= mid < r["_pe"])
        fa = None
        if mid <= now:
            fa = sum(1 for r in rows if any(a <= mid and (b is None or b > mid) for a, b in r["_sp"]))
        hours.append({"hour": h, "planned": pl, "fact": fa, "orders": per_hour.get(h, 0) if sales else None})
    late_n = sum(1 for r in rows if r["late_min"] > 0 or r["status"] == "late")
    kpi = {"planned": len(planned), "working": len(working), "on_break": sum(1 for r in rows if r["status"] == "break"),
           "late": late_n, "absent": sum(1 for r in rows if r["status"] == "absent"), "left": sum(1 for r in rows if r["status"] == "left"),
           "plan_hours": plan_h, "fact_hours": fact_h}
    if sales:
        kpi.update({"sales": sales["total"], "orders": sales["orders"], "per_hour": int(sales["total"] / fact_h) if fact_h else None})
    # chaqirsa bo'ladiganlar: shu filialda bugun rejasi yo'q, hozir ishlamayotgan xodimlar
    busy = {r["id"] for r in rows}
    free = [{"id": e.pk, "name": e.user.full_name or e.user.phone, "phone": e.user.phone, "position": e.position.name if e.position else "", "kind": kind_of(e)}
            for e in data["emps"].values() if e.pk not in busy]
    for r in rows:
        for k in ("_ps", "_pe", "_sp"):
            r.pop(k, None)
    return {"day": day.isoformat(), "day_start": d0.isoformat(), "now": now.isoformat(), "kpi": kpi, "people": rows, "stations": cov, "hours": hours, "free": free,
            "templates": cfg["templates"]}


# ------------------------------------------------------------------ harakatlar
def duty(e: Employee, day: date, branch=None) -> Duty:
    d, _ = Duty.objects.get_or_create(employee=e, date=day, defaults={"branch": branch or e.branch})
    return d


def check_in(tenant, e: Employee, now: datetime | None = None, source: str = "manager") -> Attendance:
    from core.events import emit
    now = now or timezone.now()
    if e.attendance.filter(check_out__isnull=True).exists():
        from ninja.errors import HttpError
        raise HttpError(400, f"{e.user.full_name} allaqachon ishda.")
    day = timezone.localtime(now).date()
    plan = ShiftPlan.objects.filter(employee=e, date=day).order_by("start").first()
    late = max(0, int((now - aware(day, plan.start)).total_seconds() // 60)) if plan else 0
    d = Duty.objects.filter(employee=e, date=day).first()
    a = Attendance.objects.create(employee=e, branch=(d.branch if d and d.branch_id else e.branch), check_in=now, source=source, late_minutes=late)
    if d and d.absence:
        d.absence = ""
        d.save(update_fields=["absence", "updated_at"])
    emit("hr.checked_in", {"employee_id": e.pk, "late_minutes": late}, tenant=tenant)
    return a


def check_out(e: Employee, now: datetime | None = None) -> Attendance:
    from ninja.errors import HttpError
    now = now or timezone.now()
    a = e.attendance.filter(check_out__isnull=True).first()
    if a is None:
        raise HttpError(400, f"{e.user.full_name} hozir ishda emas.")
    Break.objects.filter(employee=e, ended_at__isnull=True).update(ended_at=now)
    a.check_out = now
    a.save(update_fields=["check_out", "updated_at"])
    return a


def toggle_break(e: Employee, now: datetime | None = None) -> Break:
    from ninja.errors import HttpError
    now = now or timezone.now()
    b = Break.objects.filter(employee=e, ended_at__isnull=True).first()
    if b:
        b.ended_at = now
        b.save(update_fields=["ended_at"])
        return b
    if not e.attendance.filter(check_out__isnull=True).exists():
        raise HttpError(400, "Tanaffus faqat ishdagi xodimga beriladi.")
    return Break.objects.create(employee=e, date=timezone.localtime(now).date(), started_at=now)


def replace(tenant, absent: Employee, sub: Employee, day: date, now: datetime | None = None, reason: str = Absence.NOSHOW) -> Duty:
    """Kelmagan xodim o'rniga boshqasini chaqirish: o'rinbosarga hozirdan smena oxirigacha reja, kelmaganga sabab."""
    now = now or timezone.now()
    plan = ShiftPlan.objects.filter(employee=absent, date=day).order_by("start").first()
    a = duty(absent, day)
    if not a.absence:                                  # sabab oldin yozilgan bo'lsa (kasal) — saqlanadi
        a.absence = reason if reason in Absence.values and reason else Absence.NOSHOW
        a.save(update_fields=["absence", "updated_at"])
    if plan:
        local = timezone.localtime(now)
        start = max(plan.start, time(local.hour, local.minute)) if day == local.date() else plan.start
        ShiftPlan.objects.filter(employee=sub, date=day).delete()
        ShiftPlan.objects.create(employee=sub, branch=absent.branch, date=day, start=start, end=plan.end, note=f"{absent.user.full_name} o'rniga")
    s = duty(sub, day, absent.branch)
    s.covers, s.branch = absent, absent.branch
    s.station = s.station or (a.station if a.station_id else None)
    s.save(update_fields=["covers", "branch", "station", "updated_at"])
    return s


# ------------------------------------------------------------------ jadval (hafta)
def week(branch, start: date, tenant=None) -> dict:
    days = [start + timedelta(days=i) for i in range(7)]
    emps = list(_people_qs(branch))
    stations = ensure_stations(branch)
    plans = defaultdict(list)
    for p in ShiftPlan.objects.filter(employee__in=emps, date__gte=days[0], date__lte=days[-1]).order_by("start"):
        plans[(p.employee_id, p.date)].append(p)
    rows = []
    for e in emps:
        cells, hours = [], 0.0
        for d in days:
            ps = plans.get((e.pk, d), [])
            if ps:
                a, b = span(d, ps[0].start, ps[-1].end)
                h = round((b - a).total_seconds() / 3600, 1)
                hours += h
                cells.append({"date": d.isoformat(), "start": ps[0].start.strftime("%H:%M"), "end": ps[-1].end.strftime("%H:%M"), "hours": h, "note": ps[0].note})
            else:
                cells.append({"date": d.isoformat(), "start": None, "end": None, "hours": 0, "note": ""})
        st = default_station(e, stations)
        rows.append({"id": e.pk, "name": e.user.full_name or e.user.phone, "position": e.position.name if e.position else "", "kind": kind_of(e),
                     "station": st.name if st else "", "cells": cells, "hours": round(hours, 1)})
    kinds_order = [StationKind.LEAD, StationKind.CASH, StationKind.KITCHEN, StationKind.HALL, StationKind.DELIVERY, StationKind.CLEAN, StationKind.OTHER]
    rows.sort(key=lambda r: (kinds_order.index(r["kind"]) if r["kind"] in kinds_order else 9, r["name"]))
    # har kun: necha kishi, necha soat; tushda (13:00) va kechqurun (20:00) qaysi joyda odam yetmaydi
    totals, warn = [], []
    need = {}
    for s in stations:
        need[s.kind] = need.get(s.kind, 0) + (s.need if s.kind in (StationKind.CASH, StationKind.KITCHEN, StationKind.HALL) else 0)
    labels = dict(StationKind.choices)
    for i, d in enumerate(days):
        cells = [(r, r["cells"][i]) for r in rows if r["cells"][i]["start"]]
        totals.append({"date": d.isoformat(), "people": len(cells), "hours": round(sum(c["hours"] for _, c in cells), 1)})
        miss = []
        for at, lbl in ((time(13, 0), "tushda"), (time(20, 0), "kechqurun")):
            for k, n in need.items():
                if not n:
                    continue
                have = 0
                for r, c in cells:
                    if r["kind"] != k:
                        continue
                    a, b = span(d, time.fromisoformat(c["start"]), time.fromisoformat(c["end"]))
                    if a <= aware(d, at) < b:
                        have += 1
                if have < n:
                    miss.append(f"{labels[k]} {lbl}: {have}/{n}")
        warn.append(miss)
    return {"start": days[0].isoformat(), "days": [d.isoformat() for d in days], "rows": rows, "totals": totals, "warnings": warn,
            "templates": conf(tenant)["templates"] if tenant else DEFAULT_TEMPLATES}


def set_cell(e: Employee, d: date, start: time | None, end: time | None, note: str = "") -> None:
    ShiftPlan.objects.filter(employee=e, date=d).delete()
    if start and end:
        ShiftPlan.objects.create(employee=e, branch=e.branch, date=d, start=start, end=end, note=note[:120])


# ------------------------------------------------------------------ topshirish
def snapshot(tenant, branch, at: datetime) -> dict:
    """Topshirish paytidagi holat: savdo, xodimlar, yetkazish, mehmonlar, ochiq vazifalar, stop-list, chek-listlar."""
    day = timezone.localtime(at).date()
    d0 = aware(day, time(0, 0))
    fresh = abs((timezone.now() - at).total_seconds()) < 3600
    out: dict = {"at": at.isoformat()}
    b = board(tenant, branch, day, at)
    k = b["kpi"]
    out["staff"] = {"planned": k["planned"], "working": k["working"], "came": sum(1 for r in b["people"] if r["in"]), "late": k["late"], "absent": k["absent"], "fact_hours": k["fact_hours"],
                    "late_names": [r["name"] for r in b["people"] if r["late_min"] > 0][:6],
                    "absent_names": [f"{r['name']}{' (' + r['absence_label'].lower() + ')' if r['absence_label'] else ''}" for r in b["people"] if r["status"] == "absent"][:6]}
    s = _sales(tenant, branch, d0, at)
    if s:
        out["sales"] = {"total": s["total"], "orders": s["orders"], "avg": int(s["total"] / s["orders"]) if s["orders"] else 0}
        try:
            from modules.pos.models import CashShift
            cs = CashShift.objects.filter(branch=branch, closed_at__isnull=True).first() if fresh else None
            if cs:
                out["sales"]["cash_expected"] = cs.totals()["expected_cash"]
        except Exception:
            log.exception("smena: kassa")
    try:
        if tenant.module_enabled("delivery"):
            from modules.delivery.models import Delivery
            dq = Delivery.objects.filter(branch=branch, status="done", delivered_at__gte=d0, delivered_at__lt=at)
            mins = [x.minutes for x in dq.only("created_at", "delivered_at") if x.minutes is not None]
            out["delivery"] = {"done": len(mins), "avg_min": round(sum(mins) / len(mins)) if mins else None,
                               "late": sum(1 for m in mins if m > 40)}
        if tenant.module_enabled("guest"):
            from django.db.models import Avg

            from modules.guest.models import Feedback
            g = Feedback.objects.filter(branch=branch, created_at__gte=d0, created_at__lt=at)
            avg = g.aggregate(a=Avg("rating"))["a"]
            out["guest"] = {"count": g.count(), "avg": round(avg, 1) if avg else None, "low": g.filter(rating__lte=3).count()}
        if fresh and tenant.module_enabled("tasks"):
            from modules.tasks.models import ChecklistRun, Task
            runs = ChecklistRun.objects.filter(branch=branch, date=day)
            out["checklists"] = {"done": sum(1 for r in runs if r.total and r.done >= r.total), "total": runs.count()}
            out["tasks"] = {"open": Task.objects.open().filter(branch=branch).count(), "overdue": Task.objects.open().filter(branch=branch, due_at__lt=at).count()}
        if fresh and tenant.module_enabled("catalog"):
            from modules.catalog.models import Product
            out["stop_list"] = [p.name.get("uz") or str(p) for p in Product.objects.filter(deleted_at__isnull=True, in_stop_list=True)[:8]]
        if fresh and tenant.module_enabled("inventory"):
            from django.db.models import F

            from modules.inventory.models import Ingredient
            low = Ingredient.objects.filter(deleted_at__isnull=True, is_semi=False, min_stock__gt=0, stock__lte=F("min_stock"))
            out["low_stock"] = [str(i) for i in low[:8]]
            # v67: «Zagotovka keyingi smenaga yetarli» bandi — haqiqiy holat (ishlab chiqarish rejasidan)
            from modules.inventory.production import prep_status
            ps = prep_status(tenant)
            if ps is not None:
                out["prep"] = ps
    except Exception:
        log.exception("smena: ko'rsatkichlar")
    return out


def default_items() -> list[dict]:
    return [{"code": c, "label": lbl, "ok": None, "note": ""} for c, lbl in HANDOVER_ITEMS]


def receivers(branch) -> list[User]:
    """Smenani kimga topshirsa bo'ladi: filialdagi rahbarlar va smena menejerlari."""
    qs = User.objects.filter(is_active=True, memberships__is_active=True, memberships__role__code__in=["owner", "general_manager", "manager", "shift_manager"]).distinct()
    emp_ids = set(Employee.objects.filter(is_active=True, branch=branch).values_list("user_id", flat=True))
    return sorted(qs, key=lambda u: (u.pk not in emp_ids, u.full_name or u.phone))


def waiting(user: User) -> list[Handover]:
    return list(Handover.objects.filter(status=HandoverStatus.SENT, to_user=user).select_related("branch", "from_user"))


def notify(tenant, users, text: str) -> int:
    sent = 0
    try:
        from integrations.telegram import send_message
        for u in users:
            if u and u.telegram_id:
                sent += bool(send_message(u.telegram_id, text))
    except Exception:
        log.exception("smena: xabar yuborilmadi")
    return sent


def late_alerts(tenant, now: datetime | None = None) -> int:
    """Rejadagi vaqtdan N daqiqa o'tib ham kelmagan xodim — filial rahbari va smena menejeriga bir marta xabar."""
    cfg = conf(tenant)
    if not cfg["late_alert_min"]:
        return 0
    now = now or timezone.now()
    day = timezone.localtime(now).date()
    n = 0
    for p in ShiftPlan.objects.filter(date=day).select_related("employee__user", "employee__position", "employee__branch"):
        e = p.employee
        if not e.is_active or not e.branch_id:
            continue
        start = aware(day, p.start)
        if not (start + timedelta(minutes=cfg["late_alert_min"]) <= now < start + timedelta(minutes=cfg["absent_after_min"])):
            continue
        if e.attendance.filter(check_in__gte=start - timedelta(hours=3)).exists():
            continue
        d = duty(e, day)
        if d.alerted_at or d.absence:
            continue
        d.alerted_at = now
        d.save(update_fields=["alerted_at", "updated_at"])
        who = User.objects.filter(is_active=True, memberships__is_active=True, memberships__role__code__in=["manager", "shift_manager"],
                                  employee__branch=e.branch).distinct()
        mins = int((now - start).total_seconds() // 60)
        notify(tenant, who, f"⏰ {e.user.full_name} ({e.position.name if e.position else 'xodim'}) {mins} daqiqa kechikmoqda.\n"
                            f"{e.branch.name} · smena {p.start:%H:%M} dan. Telefon: {e.user.phone}\nPanel → Smena boshqaruvi")
        n += 1
    return n
