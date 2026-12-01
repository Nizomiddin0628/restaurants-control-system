"""Audit API — /api/v1/audits/...

Ko'rish (reyting, hisobotlar): tasks.view_all; o'z o'tkazgan auditini har auditor ko'radi.
Audit o'tkazish: tasks.approve. Shablonlarni boshqarish: tasks.admin.
"""
from __future__ import annotations

from datetime import date as date_cls
from typing import Optional

from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import File, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.models import Branch, User

from . import audit as svc
from . import services
from .models import Audit, AuditCheck, AuditForm, AuditPhoto, AuditResult, AuditStatus, Source

router = Router(tags=["audits"])

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif"}
VIDEO_EXT = {"mp4", "webm", "mov", "m4v"}
MAX_IMAGE_MB, MAX_VIDEO_MB = 15, 200


def _guard(request, perm: str):
    require_module(request, "tasks")
    require_perm(request, perm)


def _can(request, code: str) -> bool:
    return request.auth.has_perm_code(code)


def _u(u) -> Optional[dict]:
    return {"id": str(u.pk), "full_name": u.full_name or u.phone} if u else None


def _dt(v) -> Optional[str]:
    return v.isoformat() if v else None


# ------------------------------------------------------------------ sxemalar
class CheckIn(Schema):
    id: Optional[int] = None
    section: str = ""
    title: str
    criteria: str = ""
    level: int = 1
    standard_id: Optional[int] = None


class FormIn(Schema):
    name: str
    description: str = ""
    checks: list[CheckIn] = []


class StartIn(Schema):
    form_id: int
    branch_id: Optional[int] = None
    date: Optional[date_cls] = None


class AuditPatch(Schema):
    summary: Optional[str] = None
    date: Optional[date_cls] = None


class ResultPatch(Schema):
    result: Optional[str] = None
    comment: Optional[str] = None


class TaskIn(Schema):
    assignee_id: Optional[str] = None


# ------------------------------------------------------------------ chiqish
def _form_out(f: AuditForm, full: bool = False) -> dict:
    checks = list(f.checks.all())
    out = {"id": f.pk, "name": f.name, "description": f.description, "checks_count": len(checks),
           "sections": list(dict.fromkeys(c.section or "Umumiy" for c in checks))}
    if full:
        out["checks"] = [{"id": c.pk, "section": c.section, "title": c.title, "criteria": c.criteria, "level": c.level,
                          "standard_id": c.standard_id} for c in checks]
    return out


def _audit_row(a: Audit) -> dict:
    c = a.counts or {}
    return {"id": a.pk, "form_name": a.form_name, "branch": {"id": a.branch_id, "name": a.branch.name} if a.branch_id else None,
            "auditor": _u(a.auditor), "date": a.date.isoformat(), "status": a.status, "score": a.score,
            "fail": c.get("fail", 0), "l1": c.get("l1", 0), "l2": c.get("l2", 0), "l3": c.get("l3", 0), "total": c.get("total", 0)}


def _photo_out(p: AuditPhoto) -> dict:
    ext = p.file.name.lower().rsplit(".", 1)[-1]
    return {"id": p.pk, "url": p.file.url, "kind": "video" if ext in VIDEO_EXT else "image"}


def _result_out(r: AuditResult) -> dict:
    return {"id": r.pk, "section": r.section or "Umumiy", "title": r.title, "criteria": r.criteria, "level": r.level,
            "standard_id": r.standard_id, "result": r.result, "comment": r.comment,
            "photos": [_photo_out(p) for p in r.photos.all()],
            "task": {"id": r.task_id, "number": r.task.number, "title": r.task.title} if r.task_id else None}


def _audit_out(request, a: Audit) -> dict:
    results = list(a.results.select_related("task").prefetch_related("photos"))
    live = svc.tally(a)
    prev = svc.previous(a)
    out = {**_audit_row(a), "summary": a.summary, "finished_at": _dt(a.finished_at), "counts": live, "score": live["score"],
           "results": [_result_out(r) for r in results],
           "previous": {**_audit_row(prev), "counts": prev.counts} if prev else None,
           "can_edit": _editable(request, a), "can_reopen": a.status == AuditStatus.DONE and _mine_or_admin(request, a),
           "can_task": _can(request, "tasks.create")}
    # bo'limlar kesimida: joyida / buzilish (darajalar bo'yicha) — hisobot jadvali uchun
    secs: dict[str, dict] = {}
    for r in results:
        s = secs.setdefault(r.section or "Umumiy", {"name": r.section or "Umumiy", "total": 0, "ok": 0, "fail": 0, "l1": 0, "l2": 0, "l3": 0})
        s["total"] += 1
        if r.result == "ok":
            s["ok"] += 1
        elif r.result == "fail":
            s["fail"] += 1
            s[f"l{r.level}"] += 1
    out["sections"] = list(secs.values())
    return out


def _mine_or_admin(request, a: Audit) -> bool:
    return _can(request, "tasks.admin") or (a.auditor_id == request.auth.pk and _can(request, "tasks.approve"))


def _editable(request, a: Audit) -> bool:
    return a.status == AuditStatus.DRAFT and _mine_or_admin(request, a)


def _get(request, aid: int) -> Audit:
    a = get_object_or_404(Audit.objects.select_related("branch", "auditor"), pk=aid)
    if not (_can(request, "tasks.view_all") or a.auditor_id == request.auth.pk):
        raise HttpError(403, "Bu audit hisobotini ko'rishga ruxsatingiz yo'q.")
    return a


def _get_editable(request, aid: int) -> Audit:
    a = _get(request, aid)
    if not _editable(request, a):
        raise HttpError(400, "Audit yakunlangan — o'zgartirish uchun avval qayta oching." if a.status == AuditStatus.DONE else "Bu auditni faqat o'tkazayotgan auditor o'zgartiradi.")
    return a


# ------------------------------------------------------------------ bosh sahifa: reyting va ro'yxat
@router.get("/home", auth=auth)
def home(request, branch_id: Optional[int] = None):
    _guard(request, "tasks.view")
    view_all = _can(request, "tasks.view_all")
    qs = Audit.objects.select_related("branch", "auditor")
    if not view_all:
        qs = qs.filter(auditor=request.auth)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    audits = list(qs[:200])
    done = [a for a in audits if a.status == AuditStatus.DONE]
    # filiallar reytingi: oxirgi yakunlangan audit bali, undan oldingisiga nisbatan o'zgarish
    rating: dict = {}
    for a in done:                                   # sana bo'yicha kamayish tartibida
        key = a.branch_id or 0
        r = rating.get(key)
        if r is None:
            rating[key] = {"branch": {"id": a.branch_id, "name": a.branch.name} if a.branch_id else {"id": None, "name": "Filial ko'rsatilmagan"},
                           "score": a.score, "prev": None, "date": a.date.isoformat(), "audit_id": a.pk, "audits": 1,
                           "l1": (a.counts or {}).get("l1", 0), "l2": (a.counts or {}).get("l2", 0), "l3": (a.counts or {}).get("l3", 0)}
        else:
            r["audits"] += 1
            if r["prev"] is None:
                r["prev"] = a.score
    rows = sorted(rating.values(), key=lambda r: -r["score"])
    last = [r["score"] for r in rows]
    return {
        "can": {"run": _can(request, "tasks.approve"), "manage": _can(request, "tasks.admin"), "view_all": view_all},
        "kpi": {"avg": round(sum(last) / len(last)) if last else None, "audits": len(done), "drafts": len(audits) - len(done),
                "open": sum(r["l1"] + r["l2"] + r["l3"] for r in rows), "critical": sum(r["l3"] for r in rows)},
        "rating": rows, "audits": [_audit_row(a) for a in audits[:60]],
        "forms": [_form_out(f) for f in AuditForm.objects.filter(is_active=True).prefetch_related("checks")],
        "branches": [{"id": b.pk, "name": b.name} for b in Branch.objects.filter(deleted_at__isnull=True)],
        "levels": svc.LEVELS, "has_default": AuditForm.objects.filter(name=svc.DEFAULT_FORM["name"], is_active=True).exists(),
    }


# ------------------------------------------------------------------ shablonlar
@router.get("/forms/{int:fid}", auth=auth)
def form_get(request, fid: int):
    _guard(request, "tasks.view")
    return _form_out(get_object_or_404(AuditForm, pk=fid, is_active=True), full=True)


def _save_form(f: AuditForm, data: FormIn):
    name = data.name.strip()[:120]
    if not name:
        raise HttpError(400, "Shablon nomini yozing.")
    checks = [c for c in data.checks if c.title.strip()]
    if not checks:
        raise HttpError(400, "Kamida bitta tekshiruv bandini yozing.")
    f.name, f.description = name, data.description.strip()[:240]
    f.save()
    keep = []
    old = {c.pk: c for c in f.checks.all()} if f.pk else {}
    for i, c in enumerate(checks):
        obj = old.get(c.id) or AuditCheck(form=f)
        obj.section, obj.title, obj.criteria = c.section.strip()[:80], c.title.strip()[:240], c.criteria.strip()
        obj.level, obj.standard_id, obj.sort_order = (c.level if c.level in (1, 2, 3) else 1), c.standard_id, i
        obj.save()
        keep.append(obj.pk)
    f.checks.exclude(pk__in=keep).delete()


@router.post("/forms", auth=auth)
def form_create(request, data: FormIn):
    _guard(request, "tasks.admin")
    with transaction.atomic():
        f = AuditForm(sort_order=AuditForm.objects.count())
        _save_form(f, data)
    record(request, "create", f)
    return _form_out(f, full=True)


@router.put("/forms/{int:fid}", auth=auth)
def form_update(request, fid: int, data: FormIn):
    _guard(request, "tasks.admin")
    f = get_object_or_404(AuditForm, pk=fid, is_active=True)
    with transaction.atomic():
        _save_form(f, data)
    return _form_out(f, full=True)


@router.delete("/forms/{int:fid}", auth=auth)
def form_delete(request, fid: int):
    """Shablon o'chadi, shu shablon bo'yicha o'tkazilgan auditlar hisoboti saqlanadi."""
    _guard(request, "tasks.admin")
    f = get_object_or_404(AuditForm, pk=fid, is_active=True)
    f.is_active = False
    f.save(update_fields=["is_active", "updated_at"])
    record(request, "delete", f)
    return {"ok": True}


@router.post("/forms/default", auth=auth)
def form_default(request):
    _guard(request, "tasks.admin")
    return _form_out(svc.add_default_form(), full=True)


# ------------------------------------------------------------------ audit o'tkazish
@router.post("/start", auth=auth)
def start(request, data: StartIn):
    _guard(request, "tasks.approve")
    f = get_object_or_404(AuditForm, pk=data.form_id, is_active=True)
    if not f.checks.exists():
        raise HttpError(400, "Bu shablonda tekshiruv bandlari yo'q.")
    branch = get_object_or_404(Branch, pk=data.branch_id) if data.branch_id else None
    a = svc.start(f, branch, request.auth, data.date)
    record(request, "create", a)
    return {"id": a.pk}


@router.get("/{int:aid}", auth=auth)
def audit_get(request, aid: int):
    _guard(request, "tasks.view")
    return _audit_out(request, _get(request, aid))


@router.patch("/{int:aid}", auth=auth)
def audit_patch(request, aid: int, data: AuditPatch):
    _guard(request, "tasks.approve")
    a = _get_editable(request, aid)
    if data.summary is not None:
        a.summary = data.summary.strip()
    if data.date is not None:
        a.date = data.date
    a.save()
    return {"ok": True}


@router.patch("/results/{int:rid}", auth=auth)
def result_patch(request, rid: int, data: ResultPatch):
    _guard(request, "tasks.approve")
    r = get_object_or_404(AuditResult.objects.select_related("audit"), pk=rid)
    _get_editable(request, r.audit_id)
    if data.result is not None:
        if data.result not in ("", "ok", "fail", "na"):
            raise HttpError(400, "Noto'g'ri natija.")
        r.result = data.result
    if data.comment is not None:
        r.comment = data.comment.strip()
    r.save()
    return {**_result_out(r), "counts": svc.tally(r.audit)}


@router.post("/results/{int:rid}/photos", auth=auth)
def photo_add(request, rid: int, file: UploadedFile = File(...)):
    _guard(request, "tasks.approve")
    r = get_object_or_404(AuditResult, pk=rid)
    _get_editable(request, r.audit_id)
    ext = (file.name or "").lower().rsplit(".", 1)[-1]
    if ext not in IMAGE_EXT | VIDEO_EXT:
        raise HttpError(400, "Faqat rasm (jpg, png, webp) yoki video (mp4, mov, webm) yuklang.")
    limit = MAX_VIDEO_MB if ext in VIDEO_EXT else MAX_IMAGE_MB
    if file.size > limit * 1024 * 1024:
        raise HttpError(400, f"Fayl juda katta — {limit} MB gacha.")
    if r.photos.count() >= 8:
        raise HttpError(400, "Bitta bandga 8 tagacha fayl biriktiriladi.")
    return _photo_out(AuditPhoto.objects.create(result=r, file=file, uploaded_by=request.auth))


@router.delete("/photos/{int:pid}", auth=auth)
def photo_del(request, pid: int):
    _guard(request, "tasks.approve")
    p = get_object_or_404(AuditPhoto.objects.select_related("result"), pk=pid)
    _get_editable(request, p.result.audit_id)
    p.file.delete(save=False)
    p.delete()
    return {"ok": True}


@router.post("/results/{int:rid}/task", auth=auth)
def result_task(request, rid: int, data: TaskIn):
    """Buzilishdan vazifa ochish — tuzatilishi «Vazifalar»da kuzatiladi (mas'ul, muddat, foto-dalil)."""
    _guard(request, "tasks.create")
    r = get_object_or_404(AuditResult.objects.select_related("audit", "audit__branch", "task"), pk=rid)
    a = _get(request, r.audit_id)
    if r.result != "fail":
        raise HttpError(400, "Vazifa faqat buzilish topilgan band uchun ochiladi.")
    if r.task_id:
        raise HttpError(400, f"Bu buzilish bo'yicha vazifa allaqachon ochilgan (#{r.task.number}).")
    assignee = User.objects.filter(pk=data.assignee_id).first() if data.assignee_id else None
    desc = f"Audit ({a.date:%d.%m.%Y}, {a.form_name}) — {r.section or 'Umumiy'}.\n"
    if r.comment:
        desc += f"Auditor izohi: {r.comment}\n"
    if r.criteria:
        desc += "Mezonlar:\n" + "\n".join(f"• {x}" for x in r.criteria.splitlines() if x.strip())
    t = services.create_task(request, title=f"Audit: {r.title}"[:200], description=desc, branch=a.branch, assignee=assignee,
                             reporter=request.auth, source=Source.MANUAL, priority="high" if r.level == 3 else None)
    r.task = t
    r.save(update_fields=["task", "updated_at"])
    return _result_out(r)


@router.post("/{int:aid}/finish", auth=auth)
def audit_finish(request, aid: int):
    _guard(request, "tasks.approve")
    a = _get_editable(request, aid)
    c = svc.tally(a)
    if c["todo"]:
        raise HttpError(400, f"{c['todo']} ta band hali belgilanmagan — har birini «Joyida», «Buzilish» yoki «Tegishli emas» deb belgilang.")
    if not c["ok"] and not c["fail"]:
        raise HttpError(400, "Hech bo'lmasa bitta band tekshirilgan bo'lishi kerak.")
    svc.finish(a)
    record(request, "close", a, after={"score": a.score, "fail": c["fail"]})
    return _audit_out(request, a)


@router.post("/{int:aid}/reopen", auth=auth)
def audit_reopen(request, aid: int):
    _guard(request, "tasks.approve")
    a = _get(request, aid)
    if a.status != AuditStatus.DONE or not _mine_or_admin(request, a):
        raise HttpError(400, "Bu auditni qayta ochib bo'lmaydi.")
    a.status, a.finished_at = AuditStatus.DRAFT, None
    a.save(update_fields=["status", "finished_at", "updated_at"])
    return _audit_out(request, a)


@router.delete("/{int:aid}", auth=auth)
def audit_delete(request, aid: int):
    _guard(request, "tasks.approve")
    a = _get(request, aid)
    if not (_can(request, "tasks.admin") or (a.status == AuditStatus.DRAFT and a.auditor_id == request.auth.pk)):
        raise HttpError(403, "Yakunlangan auditni faqat rahbar o'chiradi.")
    for p in AuditPhoto.objects.filter(result__audit=a):
        p.file.delete(save=False)
    record(request, "delete", a)
    a.delete()
    return {"ok": True}

