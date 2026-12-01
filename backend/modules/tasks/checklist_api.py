"""Chek-listlar API — /api/v1/checklists/...

Bajarish (o'ziga tegishli chek-listlar): tasks.view. Nazorat (hamma filiallar, ko'rsatkichlar, tarix): tasks.view_all.
Shablonlarni boshqarish: tasks.admin. Muammodan vazifa: tasks.create.
"""
from __future__ import annotations

from collections import Counter
from datetime import time, timedelta
from typing import Optional

from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import File, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.models import Role, User

from . import checklists as svc
from . import services
from .models import (
    ChecklistItem,
    ChecklistKind,
    ChecklistPhoto,
    ChecklistRun,
    ChecklistRunItem,
    ChecklistTemplate,
    Freq,
    Source,
)

router = Router(tags=["checklists"])

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif", "heic"}
VIDEO_EXT = {"mp4", "webm", "mov", "m4v"}
MAX_IMAGE_MB, MAX_VIDEO_MB, MAX_FILES = 15, 100, 6


def _guard(request, perm: str):
    require_module(request, "tasks")
    require_perm(request, perm)


def _can(request, code: str) -> bool:
    return request.auth.has_perm_code(code)


def _dt(v) -> Optional[str]:
    return v.isoformat() if v else None


def _today():
    from django.utils import timezone
    return timezone.localdate()


def _now():
    from django.utils import timezone
    return timezone.now()


def _hm(v) -> str:
    from django.utils import timezone
    return timezone.localtime(v).strftime("%H:%M") if v else ""


# ------------------------------------------------------------------ sxemalar
class ItemIn(Schema):
    text: str
    is_heading: bool = False
    photo_required: bool = False
    standard_id: Optional[int] = None


class TemplateIn(Schema):
    name: str
    kind: str = "other"
    description: str = ""
    branch_ids: list[int] = []
    roles: list[str] = []
    positions: list[int] = []
    user_ids: list[str] = []
    responsible_id: Optional[str] = None
    freq: str = "daily"
    weekdays: list[int] = []
    day_of_month: int = 1
    due_time: str = "10:00"
    items: list[ItemIn] = []


class PresetIn(Schema):
    codes: list[str]


class MarkIn(Schema):
    state: Optional[str] = None
    comment: Optional[str] = None


class TaskIn(Schema):
    assignee_id: Optional[str] = None


# ------------------------------------------------------------------ yordamchilar
class _Names:
    """Rol va lavozim nomlari — bir marta o'qiladi."""

    def __init__(self):
        self.roles = dict(Role.objects.values_list("code", "name"))
        try:
            from modules.hr.models import Position
            self.pos = dict(Position.objects.values_list("id", "name"))
        except Exception:  # hr moduli bo'lmasa
            self.pos = {}

    def who(self, t: ChecklistTemplate | None) -> str:
        if t is None:
            return ""
        parts = [self.roles.get(r, r) for r in (t.roles or [])] + [self.pos.get(int(p), "") for p in (t.positions or [])]
        parts = [p for p in parts if p]
        if t.user_ids:
            parts.append(f"{len(t.user_ids)} ta xodim")
        return ", ".join(parts) or "Filialdagi hamma xodim"


def _scope_runs(request, qs, branch_id: Optional[int] = None):
    scope = request.auth.branch_scope()
    if scope is not None:
        qs = qs.filter(branch_id__in=scope)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    return qs


def _row(r: ChecklistRun, names: _Names, now=None) -> dict:
    return {"id": r.pk, "name": r.name, "kind": r.kind, "icon": svc.KIND_ICON.get(r.kind, "📋"),
            "branch": {"id": r.branch_id, "name": r.branch.name} if r.branch_id else None, "date": r.date.isoformat(),
            "due_at": _dt(r.due_at), "due": _hm(r.due_at), "total": r.total, "done": r.done, "problems": r.problems,
            "percent": svc.percent(r), "status": svc.status(r, now), "completed_at": _dt(r.completed_at), "completed": _hm(r.completed_at),
            "completed_by": (r.completed_by.full_name or r.completed_by.phone) if r.completed_by_id else None,
            "who": names.who(r.template), "template_id": r.template_id}


def _photo_out(p: ChecklistPhoto) -> dict:
    src = p.file.url if p.file else p.url
    ext = src.lower().split("?")[0].rsplit(".", 1)[-1]
    return {"id": p.pk, "url": src, "kind": "video" if ext in VIDEO_EXT else "image"}


def _item_out(i: ChecklistRunItem) -> dict:
    return {"id": i.pk, "text": i.text, "is_heading": i.is_heading, "photo_required": i.photo_required, "standard_id": i.standard_id,
            "state": i.state, "comment": i.comment, "by": (i.by.full_name or i.by.phone) if i.by_id else None, "at": _hm(i.at),
            "photos": [_photo_out(p) for p in i.photos.all()],
            "task": {"id": i.task_id, "number": i.task.number} if i.task_id else None}


def _tpl_out(t: ChecklistTemplate, names: _Names, full: bool = False) -> dict:
    items = list(t.items.all())
    out = {"id": t.pk, "name": t.name, "kind": t.kind, "icon": svc.KIND_ICON.get(t.kind, "📋"), "description": t.description,
           "schedule": svc.schedule_text(t), "who": names.who(t), "items_count": sum(1 for i in items if not i.is_heading),
           "photos": sum(1 for i in items if i.photo_required), "branch_ids": t.branch_ids,
           "responsible": (t.responsible.full_name or t.responsible.phone) if t.responsible_id else None}
    if full:
        out.update(roles=t.roles, positions=t.positions, user_ids=[str(x) for x in t.user_ids],
                   responsible_id=str(t.responsible_id) if t.responsible_id else None, freq=t.freq, weekdays=t.weekdays,
                   day_of_month=t.day_of_month, due_time=t.due_time.strftime("%H:%M"),
                   items=[{"id": i.pk, "text": i.text, "is_heading": i.is_heading, "photo_required": i.photo_required, "standard_id": i.standard_id}
                          for i in items])
    return out


def _mine(request, runs: list[ChecklistRun]) -> list[ChecklistRun]:
    u = request.auth
    roles, pos = svc.user_roles(u), svc.user_position(u)
    scope = u.branch_scope()
    return [r for r in runs if (scope is None or r.branch_id in scope) and svc.performs(r, u, roles, pos)]


# ------------------------------------------------------------------ bosh sahifa
@router.get("/home", auth=auth)
def home(request, branch_id: Optional[int] = None):
    _guard(request, "tasks.view")
    svc.ensure_day()
    today, now, names = _today(), _now(), _Names()
    monitor, manage = _can(request, "tasks.view_all"), _can(request, "tasks.admin")
    base = ChecklistRun.objects.select_related("branch", "template", "completed_by")
    todays = list(_scope_runs(request, base.filter(date=today), branch_id))
    out = {"today": today.isoformat(), "can": {"monitor": monitor, "manage": manage, "task": _can(request, "tasks.create")},
           "mine": [_row(r, names, now) for r in _mine(request, todays)],
           "branches": [{"id": b.pk, "name": b.name} for b in svc.branches(request.auth)], "kinds": svc.KINDS,
           "has_templates": ChecklistTemplate.objects.filter(is_active=True).exists()}
    if monitor:
        st = Counter(svc.status(r, now) for r in todays)
        tot, done = sum(r.total for r in todays), sum(r.done for r in todays)
        out["kpi"] = {"percent": round(100 * done / tot) if tot else None, "runs": len(todays), "completed": st["done"] + st["late_done"],
                      "late_done": st["late_done"], "overdue": st["overdue"], "progress": st["progress"], "todo": st["todo"],
                      "problems": sum(r.problems for r in todays)}
        out["runs"] = [_row(r, names, now) for r in todays]
        week = list(_scope_runs(request, ChecklistRun.objects.filter(date__gte=today - timedelta(days=6), date__lte=today), branch_id)
                    .select_related("branch"))
        trend = []
        for k in range(6, -1, -1):
            d = today - timedelta(days=k)
            rs = [r for r in week if r.date == d]
            t_, d_ = sum(r.total for r in rs), sum(r.done for r in rs)
            ontime = sum(1 for r in rs if r.completed_at and r.completed_at <= r.due_at)
            trend.append({"date": d.isoformat(), "percent": round(100 * d_ / t_) if t_ else None, "runs": len(rs), "on_time": ontime})
        out["trend"] = trend
        per = {}
        for r in week:
            if not r.branch_id:
                continue
            x = per.setdefault(r.branch_id, {"id": r.branch_id, "name": r.branch.name, "total": 0, "done": 0, "runs": 0, "on_time": 0, "today_total": 0, "today_done": 0, "overdue": 0})
            x["total"] += r.total
            x["done"] += r.done
            x["runs"] += 1
            x["on_time"] += bool(r.completed_at and r.completed_at <= r.due_at)
            if r.date == today:
                x["today_total"] += 1
                x["today_done"] += bool(r.completed_at)
                x["overdue"] += svc.status(r, now) == "overdue"
        rows = [{**x, "percent": round(100 * x["done"] / x["total"]) if x["total"] else 0} for x in per.values()]
        out["by_branch"] = sorted(rows, key=lambda x: -x["percent"])
        photos = (ChecklistPhoto.objects.filter(item__run__in=_scope_runs(request, ChecklistRun.objects.filter(date__gte=today - timedelta(days=6)), branch_id))
                  .select_related("item__run__branch").order_by("-created_at")[:12])
        out["photos"] = [{**_photo_out(p), "text": p.item.text, "run": p.item.run.name, "run_id": p.item.run_id, "at": _dt(p.created_at),
                          "branch": p.item.run.branch.name if p.item.run.branch_id else ""} for p in photos]
        out["attention"] = _attention(todays, week, rows, now)
    if manage:
        out["templates"] = [_tpl_out(t, names) for t in ChecklistTemplate.objects.filter(is_active=True).prefetch_related("items").select_related("responsible")]
        have = set(ChecklistTemplate.objects.filter(is_active=True).values_list("name", flat=True))
        out["presets"] = [{"code": p["code"], "name": p["name"], "kind": p["kind"], "icon": svc.KIND_ICON[p["kind"]], "description": p["description"],
                           "items": sum(1 for x in p["items"] if not x.startswith("# ")), "due": p["due"], "added": p["name"] in have} for p in svc.PRESETS]
    return out


def _attention(todays, week, by_branch, now) -> list[dict]:
    """Rahbar e'tibori kerak bo'lgan joylar — qoidalar bo'yicha (sun'iy intellekt emas)."""
    out = []
    for r in todays:
        if svc.status(r, now) == "overdue":
            out.append({"tone": "bad", "text": f"«{r.name}» — {r.branch.name if r.branch_id else ''}: {_hm(r.due_at)} gacha edi, {svc.percent(r)}% bajarilgan", "run_id": r.pk})
    loose = ChecklistRunItem.objects.filter(run__in=[r.pk for r in todays], state="problem", task__isnull=True).count()
    if loose:
        out.append({"tone": "warn", "text": f"Bugun {loose} ta muammo belgilandi, lekin vazifa ochilmagan", "filter": "problems"})
    for b in by_branch:
        if b["total"] and b["percent"] < 80:
            out.append({"tone": "warn", "text": f"{b['name']}: oxirgi 7 kunda bandlarning {b['percent']}% bajarilgan", "branch_id": b["id"]})
    rep = Counter(ChecklistRunItem.objects.filter(run__in=[r.pk for r in week], state="problem").values_list("text", flat=True))
    for text, n in rep.most_common(2):
        if n >= 2:
            out.append({"tone": "info", "text": f"«{text}» — 7 kunda {n} marta muammo bo'ldi"})
    return out[:6]


@router.get("/history", auth=auth)
def history(request, days: int = 14, branch_id: Optional[int] = None, template_id: Optional[int] = None):
    _guard(request, "tasks.view_all")
    svc.ensure_day()
    today, names = _today(), _Names()
    qs = _scope_runs(request, ChecklistRun.objects.filter(date__gte=today - timedelta(days=min(max(days, 1), 90)), date__lte=today), branch_id)
    if template_id:
        qs = qs.filter(template_id=template_id)
    return [_row(r, names) for r in qs.select_related("branch", "template", "completed_by").order_by("-date", "due_at")[:600]]


# ------------------------------------------------------------------ bitta chek-list
def _run(request, rid: int) -> ChecklistRun:
    r = get_object_or_404(ChecklistRun.objects.select_related("branch", "template", "template__responsible", "completed_by"), pk=rid)
    u = request.auth
    scope = u.branch_scope()
    if (scope is not None and r.branch_id not in scope) or not (_can(request, "tasks.view_all") or svc.performs(r, u)):
        raise HttpError(403, "Bu chek-list sizga tegishli emas.")
    return r


def _run_out(request, r: ChecklistRun) -> dict:
    names = _Names()
    items = list(r.items.select_related("by", "task").prefetch_related("photos"))
    recent = list(ChecklistRun.objects.filter(template_id=r.template_id, branch_id=r.branch_id, date__lt=r.date).order_by("-date")[:7]) if r.template_id else []
    return {**_row(r, names), "items": [_item_out(i) for i in items], "can_edit": svc.can_mark(r, request.auth),
            "can_task": _can(request, "tasks.create"), "description": r.template.description if r.template_id else "",
            "responsible": (r.template.responsible.full_name or r.template.responsible.phone) if r.template_id and r.template.responsible_id else None,
            "recent": [{"date": x.date.isoformat(), "status": svc.status(x), "percent": svc.percent(x)} for x in reversed(recent)]}


@router.get("/runs/{int:rid}", auth=auth)
def run_get(request, rid: int):
    _guard(request, "tasks.view")
    return _run_out(request, _run(request, rid))


def _item(request, iid: int) -> ChecklistRunItem:
    i = get_object_or_404(ChecklistRunItem.objects.select_related("run", "run__template", "run__branch"), pk=iid)
    r = _run(request, i.run_id)
    if not svc.can_mark(r, request.auth):
        raise HttpError(400, "Bu chek-listni endi o'zgartirib bo'lmaydi — faqat bugungi chek-listlar belgilanadi.")
    if i.is_heading:
        raise HttpError(400, "Sarlavha belgilanmaydi.")
    i.run = r
    return i


def _summary(r: ChecklistRun) -> dict:
    return {"total": r.total, "done": r.done, "problems": r.problems, "percent": svc.percent(r), "status": svc.status(r),
            "completed": _hm(r.completed_at), "completed_by": (r.completed_by.full_name or r.completed_by.phone) if r.completed_by_id else None}


@router.patch("/items/{int:iid}", auth=auth)
def item_mark(request, iid: int, data: MarkIn):
    _guard(request, "tasks.view")
    i = _item(request, iid)
    if data.comment is not None:
        i.comment = data.comment.strip()[:1000]
    if data.state is not None:
        if data.state not in ("", "done", "problem"):
            raise HttpError(400, "Noto'g'ri holat.")
        if data.state == "done" and i.photo_required and not i.photos.exists():
            raise HttpError(400, "Bu band uchun rasm kerak — avval suratga oling.")
        if data.state == "problem" and not i.comment:
            raise HttpError(400, "Nima muammo ekanini qisqa yozing.")
        i.state = data.state
        i.by, i.at = (request.auth, _now()) if data.state else (None, None)
    i.save()
    r = svc.recount(i.run, by=request.auth)
    return {"item": _item_out(i), "run": _summary(r)}


@router.post("/items/{int:iid}/photos", auth=auth)
def photo_add(request, iid: int, file: UploadedFile = File(...)):
    _guard(request, "tasks.view")
    i = _item(request, iid)
    ext = (file.name or "").lower().rsplit(".", 1)[-1]
    if ext not in IMAGE_EXT | VIDEO_EXT:
        raise HttpError(400, "Faqat rasm (jpg, png, webp) yoki qisqa video (mp4, mov) yuklang.")
    limit = MAX_VIDEO_MB if ext in VIDEO_EXT else MAX_IMAGE_MB
    if file.size > limit * 1024 * 1024:
        raise HttpError(400, f"Fayl juda katta — {limit} MB gacha.")
    if i.photos.count() >= MAX_FILES:
        raise HttpError(400, f"Bitta bandga {MAX_FILES} tagacha fayl biriktiriladi.")
    return _photo_out(ChecklistPhoto.objects.create(item=i, file=file, uploaded_by=request.auth))


@router.delete("/photos/{int:pid}", auth=auth)
def photo_del(request, pid: int):
    _guard(request, "tasks.view")
    p = get_object_or_404(ChecklistPhoto, pk=pid)
    i = _item(request, p.item_id)
    if p.uploaded_by_id != request.auth.pk and not _can(request, "tasks.view_all"):
        raise HttpError(403, "Faqat o'zingiz yuklagan rasmni o'chira olasiz.")
    if p.file:
        p.file.delete(save=False)
    p.delete()
    if i.state == "done" and i.photo_required and not i.photos.exists():   # rasmsiz «bajarildi» qolmasin
        i.state, i.by, i.at = "", None, None
        i.save()
        svc.recount(i.run, by=request.auth)
    return {"ok": True, "run": _summary(i.run)}


@router.post("/items/{int:iid}/task", auth=auth)
def item_task(request, iid: int, data: TaskIn):
    """Muammodan vazifa: mas'ul, muddat va foto-dalil bilan «Vazifalar»da kuzatiladi."""
    _guard(request, "tasks.create")
    i = get_object_or_404(ChecklistRunItem.objects.select_related("run__branch", "run__template__responsible", "task"), pk=iid)
    r = _run(request, i.run_id)
    if i.state != "problem":
        raise HttpError(400, "Vazifa faqat muammo belgilangan band uchun ochiladi.")
    if i.task_id:
        raise HttpError(400, f"Bu muammo bo'yicha vazifa allaqachon ochilgan (#{i.task.number}).")
    assignee = User.objects.filter(pk=data.assignee_id).first() if data.assignee_id else None
    desc = f"Chek-list «{r.name}», {r.date:%d.%m.%Y}" + (f", {r.branch.name}" if r.branch_id else "") + ".\n"
    if i.comment:
        desc += f"Muammo: {i.comment}"
    t = services.create_task(request, title=f"Chek-list: {i.text}"[:200], description=desc, branch=r.branch, assignee=assignee, reporter=request.auth,
                             supervisor=r.template.responsible if r.template_id else None, source=Source.CHECKLIST)
    i.task = t
    i.save(update_fields=["task"])
    return _item_out(i)


# ------------------------------------------------------------------ shablonlar
@router.get("/meta", auth=auth)
def meta(request):
    """Shablon muharriri uchun: rollar, lavozimlar, xodimlar, filiallar."""
    _guard(request, "tasks.admin")
    positions = []
    try:
        from modules.hr.models import Position
        positions = [{"id": p.id, "name": p.name} for p in Position.objects.all()]
    except Exception:  # hr moduli bo'lmasa
        pass
    users = User.objects.filter(is_active=True, memberships__is_active=True).distinct().order_by("full_name")
    return {"roles": [{"code": r.code, "name": r.name} for r in Role.objects.exclude(code__in=["owner", "platform_support"])],
            "positions": positions, "users": [{"id": str(u.pk), "full_name": u.full_name or u.phone, "phone": u.phone} for u in users],
            "branches": [{"id": b.pk, "name": b.name} for b in svc.branches()], "kinds": svc.KINDS}


@router.get("/templates/{int:tid}", auth=auth)
def tpl_get(request, tid: int):
    _guard(request, "tasks.admin")
    return _tpl_out(get_object_or_404(ChecklistTemplate.objects.select_related("responsible"), pk=tid, is_active=True), _Names(), full=True)


def _save_tpl(t: ChecklistTemplate, d: TemplateIn):
    name = d.name.strip()[:120]
    if not name:
        raise HttpError(400, "Chek-list nomini yozing.")
    items = [x for x in d.items if x.text.strip()]
    if not any(not x.is_heading for x in items):
        raise HttpError(400, "Kamida bitta band yozing.")
    try:
        hh, mm = (int(x) for x in d.due_time.split(":")[:2])
        due = time(hh, mm)
    except (ValueError, TypeError):
        raise HttpError(400, "Muddatni ss:dd ko'rinishida yozing, masalan 09:30.") from None
    if d.freq not in Freq.values:
        raise HttpError(400, "Noto'g'ri jadval.")
    if d.freq == Freq.WEEKLY and not [w for w in d.weekdays if 0 <= w <= 6]:
        raise HttpError(400, "Haftaning kamida bitta kunini tanlang.")
    t.name, t.kind, t.description = name, d.kind if d.kind in ChecklistKind.values else "other", d.description.strip()[:240]
    t.branch_ids = [int(b) for b in d.branch_ids]
    t.roles, t.positions, t.user_ids = d.roles, [int(p) for p in d.positions], [str(u) for u in d.user_ids]
    t.responsible = User.objects.filter(pk=d.responsible_id).first() if d.responsible_id else None
    t.freq, t.weekdays, t.day_of_month, t.due_time = d.freq, sorted({w for w in d.weekdays if 0 <= w <= 6}), min(max(d.day_of_month, 1), 28), due
    t.save()
    t.items.all().delete()
    ChecklistItem.objects.bulk_create([ChecklistItem(template=t, text=x.text.strip()[:300], is_heading=x.is_heading,
                                                     photo_required=x.photo_required and not x.is_heading, standard_id=x.standard_id, sort_order=k)
                                       for k, x in enumerate(items)])


@router.post("/templates", auth=auth)
def tpl_create(request, data: TemplateIn):
    _guard(request, "tasks.admin")
    with transaction.atomic():
        t = ChecklistTemplate(sort_order=ChecklistTemplate.objects.count(), due_time=time(10, 0))
        _save_tpl(t, data)
    svc.touch(t)
    record(request, "create", t)
    return _tpl_out(t, _Names(), full=True)


@router.put("/templates/{int:tid}", auth=auth)
def tpl_update(request, tid: int, data: TemplateIn):
    _guard(request, "tasks.admin")
    t = get_object_or_404(ChecklistTemplate, pk=tid, is_active=True)
    with transaction.atomic():
        _save_tpl(t, data)
    svc.touch(t)
    record(request, "update", t)
    return _tpl_out(t, _Names(), full=True)


@router.delete("/templates/{int:tid}", auth=auth)
def tpl_delete(request, tid: int):
    """Shablon o'chadi: bugungi boshlanmagan chek-listlar olib tashlanadi, bajarilganlar tarixi saqlanadi."""
    _guard(request, "tasks.admin")
    t = get_object_or_404(ChecklistTemplate, pk=tid, is_active=True)
    t.is_active = False
    t.save(update_fields=["is_active", "updated_at"])
    svc.ensure_day()
    record(request, "delete", t)
    return {"ok": True}


@router.post("/presets", auth=auth)
def presets(request, data: PresetIn):
    _guard(request, "tasks.admin")
    codes = [c for c in data.codes if c in svc.PRESET_BY_CODE]
    if not codes:
        raise HttpError(400, "Kamida bitta shablonni tanlang.")
    with transaction.atomic():
        added = sum(svc.add_preset(c, responsible=request.auth)[1] for c in codes)
    svc.ensure_day()
    return {"added": added}
