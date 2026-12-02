"""Smena boshqaruvi API — /api/v1/shift/...

Ko'rish: shift.view (filial rahbari va smena menejeri — faqat o'z filiallari). Keldi/ketdi, joy, tanaffus, jadval, topshirish: shift.manage.
Topshirilgan smenani qabul qilish — faqat qabul qiluvchining o'zi.
"""
from __future__ import annotations

from datetime import date as date_cls
from datetime import time, timedelta
from typing import Optional

from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.models import Branch, User
from modules.hr.models import Attendance, Employee, ShiftFeedback, ShiftPlan

from . import services as svc
from .models import Absence, Break, Duty, Handover, HandoverKind, HandoverStatus, Station, StationKind

router = Router(tags=["shift"])
NOT_FOUND = {"Employee": "Xodim topilmadi.", "Station": "Joy topilmadi.", "Handover": "Dalolat topilmadi.", "Branch": "Filial topilmadi.", "User": "Xodim topilmadi."}


def get_or_404(model, **kw):
    obj = model.objects.filter(**kw).first()
    if obj is None:
        raise HttpError(404, NOT_FOUND.get(model.__name__, "Topilmadi."))
    return obj


def _guard(request, perm: str = "shift.view"):
    require_module(request, "shift")
    require_perm(request, perm)


def _visible(request) -> list[Branch]:
    qs = Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")
    s = request.auth.branch_scope()
    return list(qs if s is None else qs.filter(pk__in=s))


def _branch(request, branch_id: Optional[int]) -> Branch:
    vis = _visible(request)
    if not vis:
        raise HttpError(404, "Filial yo'q.")
    if branch_id:
        b = next((x for x in vis if x.pk == branch_id), None)
        if b is None:
            raise HttpError(403, "Bu filial sizga biriktirilmagan.")
        return b
    return vis[0]


def _emp(request, eid: int) -> Employee:
    e = Employee.objects.select_related("user", "position", "branch").filter(pk=eid, is_active=True).first()
    if e is None:
        raise HttpError(404, NOT_FOUND["Employee"])
    s = request.auth.branch_scope()
    if s is not None and e.branch_id not in s and not Duty.objects.filter(employee=e, date=timezone.localdate(), branch_id__in=s).exists():
        raise HttpError(403, "Bu xodim sizning filialingizda emas.")
    return e


def _uname(u) -> Optional[str]:
    return (u.full_name or u.phone) if u else None


def _tm(v: str) -> time:
    try:
        return time.fromisoformat(v.strip()[:5])
    except (ValueError, AttributeError):
        raise HttpError(400, "Vaqt noto'g'ri: 09:00 ko'rinishida yozing.") from None


# ------------------------------------------------------------------ umumiy
@router.get("/meta", auth=auth)
def meta(request):
    _guard(request)
    u = request.auth
    return {"can": {"manage": u.has_perm_code("shift.manage")},
            "branches": [{"id": b.pk, "name": b.name} for b in _visible(request)],
            "kinds": [{"code": k, "label": v} for k, v in StationKind.choices],
            "absence": [{"code": k, "label": v} for k, v in Absence.choices if k],
            "settings": svc.conf(request.tenant), "waiting": [{"id": h.pk, "branch": h.branch.name, "from": _uname(h.from_user), "kind": h.get_kind_display()} for h in svc.waiting(u)]}


@router.get("/board", auth=auth)
def board(request, branch_id: Optional[int] = None, day: Optional[date_cls] = None):
    _guard(request)
    b = _branch(request, branch_id)
    u = request.auth
    money = u.has_perm_code("core.dashboard.view") or u.has_perm_code("finance.view") or u.has_perm_code("pos.view_all")
    out = svc.board(request.tenant, b, day or timezone.localdate(), money=money)
    last = Handover.objects.filter(branch=b).exclude(status=HandoverStatus.DRAFT).select_related("from_user", "to_user").first()
    out["branch"] = {"id": b.pk, "name": b.name}
    out["last_handover"] = _h(last) if last else None
    return out


class StationPick(Schema):
    station_id: Optional[int] = None


class AbsentIn(Schema):
    reason: str = "noshow"
    note: str = ""


class ReplaceIn(Schema):
    by_employee_id: int
    reason: str = "noshow"


def _day() -> date_cls:
    return timezone.localdate()


@router.post("/people/{int:eid}/in", auth=auth)
def person_in(request, eid: int):
    _guard(request, "shift.manage")
    e = _emp(request, eid)
    a = svc.check_in(request.tenant, e)
    record(request, "check_in", a, after={"employee": e.user.full_name, "late": a.late_minutes})
    return {"ok": True, "late_min": a.late_minutes}


@router.post("/people/{int:eid}/out", auth=auth)
def person_out(request, eid: int):
    _guard(request, "shift.manage")
    svc.check_out(_emp(request, eid))
    return {"ok": True}


@router.post("/people/{int:eid}/break", auth=auth)
def person_break(request, eid: int):
    _guard(request, "shift.manage")
    b = svc.toggle_break(_emp(request, eid))
    return {"ok": True, "on_break": b.ended_at is None}


@router.post("/people/{int:eid}/station", auth=auth)
def person_station(request, eid: int, data: StationPick):
    _guard(request, "shift.manage")
    e = _emp(request, eid)
    d = svc.duty(e, _day())
    d.station = get_or_404(Station, pk=data.station_id) if data.station_id else None
    d.save(update_fields=["station", "updated_at"])
    return {"ok": True}


@router.post("/people/{int:eid}/absent", auth=auth)
def person_absent(request, eid: int, data: AbsentIn):
    _guard(request, "shift.manage")
    e = _emp(request, eid)
    if data.reason not in [k for k, _ in Absence.choices if k]:
        raise HttpError(400, "Sababni tanlang.")
    if e.attendance.filter(check_out__isnull=True).exists():
        raise HttpError(400, f"{e.user.full_name} hozir ishda.")
    d = svc.duty(e, _day())
    d.absence, d.note = data.reason, data.note.strip()[:160]
    d.save(update_fields=["absence", "note", "updated_at"])
    record(request, "absent", d, after={"employee": e.user.full_name, "reason": d.get_absence_display()})
    return {"ok": True}


@router.post("/people/{int:eid}/present", auth=auth)
def person_present(request, eid: int):
    _guard(request, "shift.manage")
    d = Duty.objects.filter(employee=_emp(request, eid), date=_day()).first()
    if d and d.absence:
        d.absence = ""
        d.save(update_fields=["absence", "updated_at"])
    return {"ok": True}


@router.post("/people/{int:eid}/replace", auth=auth)
def person_replace(request, eid: int, data: ReplaceIn):
    _guard(request, "shift.manage")
    e, sub = _emp(request, eid), _emp(request, data.by_employee_id)
    if e.pk == sub.pk:
        raise HttpError(400, "O'rniga boshqa xodimni tanlang.")
    if ShiftPlan.objects.filter(employee=sub, date=_day()).exists() and not Duty.objects.filter(employee=sub, date=_day(), covers__isnull=False).exists():
        raise HttpError(400, f"{sub.user.full_name} bugun o'z smenasida.")
    with transaction.atomic():
        svc.replace(request.tenant, e, sub, _day(), reason=data.reason)
    svc.notify(request.tenant, [sub.user], f"📞 Bugun {e.user.full_name} o'rniga smenaga chiqishingiz so'ralmoqda ({e.branch.name if e.branch else ''}).")
    record(request, "replace", None, model="Duty", after={"absent": e.user.full_name, "by": sub.user.full_name})
    return {"ok": True}


# ------------------------------------------------------------------ jadval
def _monday(d: date_cls) -> date_cls:
    return d - timedelta(days=d.weekday())


@router.get("/week", auth=auth)
def week(request, branch_id: Optional[int] = None, start: Optional[date_cls] = None):
    _guard(request)
    b = _branch(request, branch_id)
    out = svc.week(b, _monday(start or timezone.localdate()), request.tenant)
    out["branch"] = {"id": b.pk, "name": b.name}
    return out


class CellIn(Schema):
    employee_id: int
    date: date_cls
    start: Optional[str] = None
    end: Optional[str] = None
    note: str = ""


@router.put("/week/cell", auth=auth)
def week_cell(request, data: CellIn):
    _guard(request, "shift.manage")
    e = _emp(request, data.employee_id)
    if data.date < timezone.localdate() - timedelta(days=1):
        raise HttpError(400, "O'tgan kunlar jadvalini o'zgartirib bo'lmaydi.")
    a, b = (_tm(data.start), _tm(data.end)) if data.start and data.end else (None, None)
    if a and a == b:
        raise HttpError(400, "Boshlanish va tugash vaqti bir xil bo'lmasin.")
    svc.set_cell(e, data.date, a, b, data.note)
    return {"ok": True}


class CopyIn(Schema):
    branch_id: int
    from_start: date_cls
    to_start: date_cls


@router.post("/week/copy", auth=auth)
def week_copy(request, data: CopyIn):
    """O'tgan hafta jadvalini shu haftaga nusxalash (bo'sh kunlarga; borini o'zgartirmaydi)."""
    _guard(request, "shift.manage")
    b = _branch(request, data.branch_id)
    src, dst = _monday(data.from_start), _monday(data.to_start)
    n = 0
    for p in ShiftPlan.objects.filter(employee__branch=b, employee__is_active=True, date__gte=src, date__lt=src + timedelta(days=7)):
        nd = p.date + (dst - src)
        if nd < timezone.localdate() or ShiftPlan.objects.filter(employee=p.employee, date=nd).exists():
            continue
        ShiftPlan.objects.create(employee=p.employee, branch=b, date=nd, start=p.start, end=p.end, note="")
        n += 1
    return {"copied": n}


# ------------------------------------------------------------------ joylar va sozlama
def _st(s: Station) -> dict:
    return {"id": s.pk, "branch_id": s.branch_id, "name": s.name, "kind": s.kind, "kind_label": s.get_kind_display(), "need": s.need, "is_active": s.is_active}


@router.get("/stations", auth=auth)
def stations(request, branch_id: Optional[int] = None):
    _guard(request)
    b = _branch(request, branch_id)
    svc.ensure_stations(b)
    return [_st(s) for s in Station.objects.filter(branch=b)]


class StationIn(Schema):
    branch_id: int
    name: str
    kind: str = "other"
    need: int = 1
    is_active: bool = True


def _save_station(request, s: Station, data: StationIn) -> Station:
    s.branch = _branch(request, data.branch_id)
    s.name = data.name.strip()[:60]
    if len(s.name) < 2:
        raise HttpError(400, "Joy nomini yozing.")
    s.kind = data.kind if data.kind in StationKind.values else StationKind.OTHER
    s.need, s.is_active = max(0, min(20, data.need)), data.is_active
    s.save()
    return s


@router.post("/stations", auth=auth)
def station_add(request, data: StationIn):
    _guard(request, "shift.manage")
    return _st(_save_station(request, Station(sort_order=99), data))


@router.put("/stations/{int:sid}", auth=auth)
def station_edit(request, sid: int, data: StationIn):
    _guard(request, "shift.manage")
    return _st(_save_station(request, get_or_404(Station, pk=sid), data))


@router.delete("/stations/{int:sid}", auth=auth)
def station_delete(request, sid: int):
    _guard(request, "shift.manage")
    s = get_or_404(Station, pk=sid)
    _branch(request, s.branch_id)
    if s.duties.exists():
        s.is_active = False
        s.save(update_fields=["is_active", "updated_at"])
        return {"ok": True, "deactivated": True}
    s.delete()
    return {"ok": True, "deactivated": False}


class TemplateIn(Schema):
    name: str
    start: str
    end: str


class SettingsIn(Schema):
    templates: list[TemplateIn]
    late_alert_min: int = 15
    absent_after_min: int = 60


@router.put("/settings", auth=auth)
def save_settings(request, data: SettingsIn):
    _guard(request, "shift.manage")
    tpl = []
    for i, t in enumerate(data.templates[:8]):
        name = t.name.strip()[:24]
        if not name:
            continue
        a, b = _tm(t.start), _tm(t.end)
        tpl.append({"code": f"t{i}", "name": name, "start": a.strftime("%H:%M"), "end": b.strftime("%H:%M")})
    if not tpl:
        raise HttpError(400, "Kamida bitta smena turi bo'lsin.")
    t = request.tenant
    s = dict(t.settings or {})
    mods = dict(s.get("modules") or {})
    mods["shift"] = {**(mods.get("shift") or {}), "templates": tpl, "late_alert_min": max(0, min(240, data.late_alert_min)),
                     "absent_after_min": max(10, min(480, data.absent_after_min))}
    s["modules"] = mods
    t.settings = s
    t.save(update_fields=["settings"])
    return svc.conf(t)


# ------------------------------------------------------------------ topshirish-qabul qilish
def _h(h: Handover, full: bool = False) -> dict:
    out = {"id": h.pk, "date": h.date.isoformat(), "kind": h.kind, "kind_label": h.get_kind_display(), "status": h.status, "status_label": h.get_status_display(),
           "branch": {"id": h.branch_id, "name": h.branch.name}, "from": _uname(h.from_user), "from_id": str(h.from_user_id) if h.from_user_id else None,
           "to": _uname(h.to_user), "to_id": str(h.to_user_id) if h.to_user_id else None,
           "sent_at": h.sent_at.isoformat() if h.sent_at else None, "accepted_at": h.accepted_at.isoformat() if h.accepted_at else None,
           "problems": sum(1 for i in h.items or [] if i.get("ok") is False), "sales": (h.snapshot or {}).get("sales", {}).get("total")}
    if full:
        out.update({"snapshot": h.snapshot, "items": h.items, "note": h.note, "next_note": h.next_note, "accept_note": h.accept_note})
    return out


@router.get("/handovers", auth=auth)
def handovers(request, branch_id: Optional[int] = None):
    _guard(request)
    b = _branch(request, branch_id)
    rows = Handover.objects.filter(branch=b).select_related("branch", "from_user", "to_user")[:60]
    return {"branch": {"id": b.pk, "name": b.name}, "rows": [_h(h) for h in rows],
            "receivers": [{"id": str(u.pk), "name": _uname(u)} for u in svc.receivers(b) if u.pk != request.auth.pk]}


@router.get("/handovers/preview", auth=auth)
def handover_preview(request, branch_id: Optional[int] = None):
    _guard(request, "shift.manage")
    b = _branch(request, branch_id)
    return {"snapshot": svc.snapshot(request.tenant, b, timezone.now()), "items": svc.default_items()}


class HandoverIn(Schema):
    branch_id: int
    kind: str = "change"
    to_user_id: Optional[str] = None
    items: list[dict] = []
    note: str = ""
    next_note: str = ""
    send: bool = False


def _clean_items(items: list[dict]) -> list[dict]:
    out = []
    for i in items[:20]:
        lbl = str(i.get("label") or "").strip()[:120]
        if lbl:
            ok = i.get("ok")
            out.append({"code": str(i.get("code") or "")[:20], "label": lbl, "ok": ok if ok in (True, False) else None, "note": str(i.get("note") or "").strip()[:200]})
    return out


def _send(request, h: Handover) -> None:
    if not h.to_user_id:
        raise HttpError(400, "Smenani kimga topshirayotganingizni tanlang.")
    if any(i.get("ok") is None for i in h.items):
        raise HttpError(400, "Hamma bandlarni belgilang: «joyida» yoki «muammo».")
    if any(i.get("ok") is False and len(i.get("note", "")) < 3 for i in h.items):
        raise HttpError(400, "«Muammo» deb belgilangan bandga izoh yozing.")
    h.snapshot = svc.snapshot(request.tenant, h.branch, timezone.now())
    h.status, h.sent_at = HandoverStatus.SENT, timezone.now()
    h.save()
    probs = [i["label"] for i in h.items if i.get("ok") is False]
    svc.notify(request.tenant, [h.to_user], f"🔄 {_uname(h.from_user)} sizga smenani topshirdi ({h.branch.name}, {h.get_kind_display().lower()}).\n"
               + (f"Muammo: {', '.join(probs)}\n" if probs else "") + "Panel → Smena boshqaruvi → Topshirish: ko'rib, qabul qiling.")


@router.post("/handovers", auth=auth)
def handover_create(request, data: HandoverIn):
    _guard(request, "shift.manage")
    b = _branch(request, data.branch_id)
    to = get_or_404(User, pk=data.to_user_id, is_active=True) if data.to_user_id else None
    if to and to.pk == request.auth.pk:
        raise HttpError(400, "Smenani o'zingizga topshira olmaysiz.")
    with transaction.atomic():                         # topshirish rad etilsa (band belgilanmagan) — qoralama ham qolmaydi
        h = Handover.objects.create(branch=b, date=timezone.localdate(), kind=data.kind if data.kind in HandoverKind.values else HandoverKind.CHANGE,
                                    from_user=request.auth, to_user=to, items=_clean_items(data.items) or svc.default_items(),
                                    note=data.note.strip()[:3000], next_note=data.next_note.strip()[:3000], snapshot=svc.snapshot(request.tenant, b, timezone.now()))
        if data.send:
            _send(request, h)
    record(request, "create", h)
    return _h(Handover.objects.select_related("branch", "from_user", "to_user").get(pk=h.pk), True)


def _ho(request, hid: int) -> Handover:
    h = Handover.objects.select_related("branch", "from_user", "to_user").filter(pk=hid).first()
    if h is None:
        raise HttpError(404, NOT_FOUND["Handover"])
    if h.to_user_id == request.auth.pk:
        require_module(request, "shift")
        return h
    _guard(request)
    _branch(request, h.branch_id)
    return h


@router.get("/handovers/{int:hid}", auth=auth)
def handover_get(request, hid: int):
    return _h(_ho(request, hid), True)


@router.put("/handovers/{int:hid}", auth=auth)
def handover_edit(request, hid: int, data: HandoverIn):
    _guard(request, "shift.manage")
    h = _ho(request, hid)
    if h.status != HandoverStatus.DRAFT or h.from_user_id != request.auth.pk:
        raise HttpError(400, "Faqat o'z qoralamangizni o'zgartira olasiz.")
    h.to_user = get_or_404(User, pk=data.to_user_id, is_active=True) if data.to_user_id else None
    h.kind = data.kind if data.kind in HandoverKind.values else h.kind
    h.items, h.note, h.next_note = _clean_items(data.items) or h.items, data.note.strip()[:3000], data.next_note.strip()[:3000]
    with transaction.atomic():
        h.save()
        if data.send:
            _send(request, h)
    return _h(h, True)


class AcceptIn(Schema):
    note: str = ""


@router.post("/handovers/{int:hid}/accept", auth=auth)
def handover_accept(request, hid: int, data: AcceptIn):
    h = _ho(request, hid)
    if h.to_user_id != request.auth.pk:
        raise HttpError(403, "Smenani faqat qabul qiluvchining o'zi qabul qiladi.")
    if h.status != HandoverStatus.SENT:
        raise HttpError(400, "Bu dalolat qabul kutmayapti.")
    h.status, h.accepted_at, h.accept_note = HandoverStatus.ACCEPTED, timezone.now(), data.note.strip()[:300]
    h.save(update_fields=["status", "accepted_at", "accept_note", "updated_at"])
    svc.notify(request.tenant, [h.from_user], f"✅ {_uname(request.auth)} smenani qabul qildi ({h.branch.name})." + (f"\nIzoh: {h.accept_note}" if h.accept_note else ""))
    record(request, "accept", h)
    return _h(h, True)


@router.delete("/handovers/{int:hid}", auth=auth)
def handover_delete(request, hid: int):
    _guard(request, "shift.manage")
    h = _ho(request, hid)
    if h.status != HandoverStatus.DRAFT or h.from_user_id != request.auth.pk:
        raise HttpError(400, "Faqat o'z qoralamangizni o'chira olasiz.")
    h.delete()
    return {"ok": True}


# ------------------------------------------------------------------ davomat hisoboti (intizom)
@router.get("/report", auth=auth)
def report(request, branch_id: Optional[int] = None, month: Optional[date_cls] = None):
    """month berilmasa — oxirgi 30 kun; berilsa — o'sha oy."""
    _guard(request)
    b = _branch(request, branch_id)
    today = timezone.localdate()
    if month:
        m0 = month.replace(day=1)
        m1 = (m0 + timedelta(days=32)).replace(day=1)
    else:
        m0, m1 = today - timedelta(days=29), today + timedelta(days=1)
    emps = list(Employee.objects.filter(is_active=True, branch=b).select_related("user", "position"))
    ids = [e.pk for e in emps]
    plan = {r["employee_id"]: r["n"] for r in ShiftPlan.objects.filter(employee_id__in=ids, date__gte=m0, date__lt=min(m1, today + timedelta(days=1))).values("employee_id").annotate(n=Count("date", distinct=True))}
    att: dict = {}
    for a in Attendance.objects.filter(employee_id__in=ids, check_in__date__gte=m0, check_in__date__lt=m1):
        r = att.setdefault(a.employee_id, {"days": set(), "min": 0, "late": 0, "late_min": 0})
        r["days"].add(timezone.localtime(a.check_in).date())
        r["min"] += int(((a.check_out or min(timezone.now(), a.check_in + timedelta(hours=14))) - a.check_in).total_seconds() // 60)
        if a.late_minutes:
            r["late"] += 1
            r["late_min"] += a.late_minutes
    brk = {r["employee_id"]: r for r in Break.objects.filter(employee_id__in=ids, date__gte=m0, date__lt=m1).values("employee_id").annotate(n=Count("id"))}
    absn = {(r["employee_id"], r["absence"]): r["n"] for r in Duty.objects.filter(employee_id__in=ids, date__gte=m0, date__lt=m1).exclude(absence="").values("employee_id", "absence").annotate(n=Count("id"))}
    mood = {r["employee_id"]: r["a"] for r in ShiftFeedback.objects.filter(employee_id__in=ids, date__gte=m0, date__lt=m1).values("employee_id").annotate(a=Avg("mood"))}
    rows = []
    for e in emps:
        a = att.get(e.pk, {"days": set(), "min": 0, "late": 0, "late_min": 0})
        days = len(a["days"])
        missed = max(0, plan.get(e.pk, 0) - days)
        rows.append({"id": e.pk, "name": e.user.full_name or e.user.phone, "position": e.position.name if e.position else "",
                     "planned": plan.get(e.pk, 0), "days": days, "hours": round(a["min"] / 60, 1), "late": a["late"], "late_min": a["late_min"],
                     "sick": absn.get((e.pk, "sick"), 0), "leave": absn.get((e.pk, "leave"), 0), "missed": missed, "breaks": (brk.get(e.pk) or {}).get("n", 0),
                     "mood": round(mood[e.pk], 1) if mood.get(e.pk) else None,
                     "score": max(0, 100 - a["late"] * 4 - min(40, a["late_min"] // 15) - missed * 10) if (plan.get(e.pk) or days) else None})
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), r["name"]))
    tot = {"hours": round(sum(r["hours"] for r in rows), 1), "late": sum(r["late"] for r in rows), "missed": sum(r["missed"] for r in rows),
           "on_time_pct": round(100 * (1 - sum(r["late"] for r in rows) / max(1, sum(r["days"] for r in rows))))}
    hs = Handover.objects.filter(branch=b, date__gte=m0, date__lt=m1).exclude(status=HandoverStatus.DRAFT)
    tot["handovers"] = hs.count()
    tot["handover_problems"] = sum(1 for h in hs for i in h.items or [] if i.get("ok") is False)
    return {"branch": {"id": b.pk, "name": b.name}, "month": m0.isoformat() if month else None, "from": m0.isoformat(), "to": (m1 - timedelta(days=1)).isoformat(),
            "rows": rows, "total": tot}
