"""Mehmonlar fikri API — /api/v1/guest/...

Ko'rish: guest.view (filial menejeri — faqat o'z filiallari). Shikoyatni hal qilish, QR nuqtalar, sozlama: guest.manage.
Mehmonning o'zi fikrni saytdagi /f/<token>/ sahifasida qoldiradi (website/views.py) — bu yerda faqat panel.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from django.db.models import Avg, Count, Q
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.events import emit
from core.models import Branch

from . import services as svc
from .models import ASPECTS, LOW, Feedback, PointKind, QrPoint, Source, Status

router = Router(tags=["guest"])
NOT_FOUND = {"Feedback": "Fikr topilmadi.", "QrPoint": "QR nuqta topilmadi.", "Branch": "Filial topilmadi."}


def get_or_404(model, **kw):
    obj = model.objects.filter(**kw).first()
    if obj is None:
        raise HttpError(404, NOT_FOUND.get(model.__name__, "Topilmadi."))
    return obj


def _guard(request, perm: str = "guest.view"):
    require_module(request, "guest")
    require_perm(request, perm)


def _ids(request, branch_id: Optional[int]) -> list[int] | None:
    """Ko'rinadigan filiallar: tanlangan bitta filial yoki ruxsat etilganlarning hammasi (None — cheklovsiz)."""
    s = request.auth.branch_scope()
    if branch_id:
        if s is not None and branch_id not in s:
            raise HttpError(403, "Bu filial sizga biriktirilmagan.")
        return [branch_id]
    return sorted(s) if s is not None else None


def _in(qs, ids, f: str = "branch_id"):
    return qs if ids is None else qs.filter(**{f"{f}__in": ids})


def _own(request, branch_id: Optional[int]) -> None:
    s = request.auth.branch_scope()
    if s is not None and branch_id not in s:
        raise HttpError(403, "Bu filial sizga biriktirilmagan.")


def _uname(u) -> Optional[str]:
    return (u.full_name or u.phone) if u else None


def _fb(f: Feedback) -> dict:
    return {"id": f.pk, "at": f.created_at.isoformat(), "branch": {"id": f.branch_id, "name": f.branch.name} if f.branch else None,
            "place": f.place, "rating": f.rating, "aspects": f.aspects or {}, "comment": f.comment, "name": f.name, "phone": f.phone,
            "source": f.source, "source_label": f.get_source_display(), "complaint": f.is_complaint,
            "status": f.status, "status_label": f.get_status_display(), "resolution": f.resolution,
            "resolved_by": _uname(f.resolved_by), "resolved_at": f.resolved_at.isoformat() if f.resolved_at else None, "task_id": f.task_id}


def _point(request, p: QrPoint, n: dict | None = None) -> dict:
    s = (n or {}).get(p.pk) or {}
    return {"id": p.pk, "branch_id": p.branch_id, "branch": p.branch.name, "kind": p.kind, "kind_label": p.get_kind_display(), "label": p.label,
            "is_active": p.is_active, "url": svc.point_url(request, p), "count": s.get("c", 0), "avg": round(s["a"], 1) if s.get("a") else None}


def _branches(request) -> list[Branch]:
    qs = Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")
    s = request.auth.branch_scope()
    return list(qs if s is None else qs.filter(pk__in=s))


# ------------------------------------------------------------------ umumiy
@router.get("/meta", auth=auth)
def meta(request):
    _guard(request)
    c = svc.conf(request.tenant)
    return {"can": {"manage": request.auth.has_perm_code("guest.manage")},
            "aspects": [{"code": k, "label": v} for k, v in ASPECTS],
            "kinds": [{"code": k, "label": v} for k, v in PointKind.choices],
            "branches": [{"id": b.pk, "name": b.name} for b in _branches(request)],
            "settings": {"notify_low": c.get("notify_low", True) is not False, "review_url": c.get("review_url", "")},
            "has_tables": request.tenant.module_enabled("tables"), "has_tasks": request.tenant.module_enabled("tasks")}


@router.get("/home", auth=auth)
def home(request, branch_id: Optional[int] = None, days: int = 30):
    _guard(request)
    days = days if days in (7, 30, 90) else 30
    ids = _ids(request, branch_id)
    qs = _in(Feedback.objects.all(), ids)
    since = timezone.localdate() - timedelta(days=days - 1)
    rows = {r["branch_id"]: r for r in qs.filter(created_at__date__gte=since).values("branch_id").annotate(
        c=Count("id"), a=Avg("rating"), low=Count("id", filter=Q(rating__lte=LOW)))}
    opened = {r["branch_id"]: r["c"] for r in qs.filter(rating__lte=LOW).exclude(status=Status.DONE).values("branch_id").annotate(c=Count("id"))}
    points = {r["branch_id"]: r["c"] for r in _in(QrPoint.objects.filter(is_active=True), ids).values("branch_id").annotate(c=Count("id"))}
    branches = [{"id": b.pk, "name": b.name, "count": (rows.get(b.pk) or {}).get("c", 0),
                 "avg": round(rows[b.pk]["a"], 2) if rows.get(b.pk) and rows[b.pk]["a"] else None,
                 "low": (rows.get(b.pk) or {}).get("low", 0), "open": opened.get(b.pk, 0), "points": points.get(b.pk, 0)}
                for b in _branches(request) if ids is None or b.pk in ids]
    branches.sort(key=lambda x: (-(x["avg"] or 0), -x["count"]))
    latest = qs.exclude(comment="").select_related("branch", "resolved_by")[:6]
    urgent = qs.filter(rating__lte=LOW).exclude(status=Status.DONE).select_related("branch", "resolved_by")[:5]
    return {"days": days, **svc.stats(qs, days), "branches": branches, "points": sum(points.values()),
            "latest": [_fb(f) for f in latest], "urgent": [_fb(f) for f in urgent]}


# ------------------------------------------------------------------ fikrlar
@router.get("/list", auth=auth)
def feedback_list(request, branch_id: Optional[int] = None, kind: str = "all", rating: Optional[int] = None, q: str = "", limit: int = 60, offset: int = 0):
    _guard(request)
    qs = _in(Feedback.objects.select_related("branch", "resolved_by"), _ids(request, branch_id))
    if kind == "complaints":
        qs = qs.filter(rating__lte=LOW)
    elif kind == "open":
        qs = qs.filter(rating__lte=LOW).exclude(status=Status.DONE)
    elif kind == "text":
        qs = qs.exclude(comment="")
    if rating:
        qs = qs.filter(rating=rating)
    q = q.strip()
    if q:
        qs = qs.filter(Q(comment__icontains=q) | Q(name__icontains=q) | Q(phone__icontains=q) | Q(place__icontains=q))
    limit, offset = max(1, min(limit, 200)), max(0, offset)
    return {"total": qs.count(), "rows": [_fb(f) for f in qs[offset: offset + limit]]}


class FeedbackIn(Schema):
    branch_id: int
    rating: int
    comment: str = ""
    name: str = ""
    phone: str = ""
    place: str = ""
    aspects: dict = {}
    source: str = "staff"


@router.post("/item", auth=auth)
def feedback_add(request, data: FeedbackIn):
    """Xodim yozadi: mehmon og'zaki aytgan yoki telefon qilgan fikr/shikoyat."""
    _guard(request, "guest.manage")
    _own(request, data.branch_id)
    if not 1 <= data.rating <= 5:
        raise HttpError(400, "Baho 1 dan 5 gacha bo'ladi.")
    b = get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    f = svc.submit(request.tenant, rating=data.rating, branch=b, aspects=data.aspects, comment=data.comment, name=data.name, phone=data.phone,
                   source=data.source if data.source in (Source.STAFF, Source.PHONE) else Source.STAFF, user=request.auth, place=data.place)
    record(request, "create", f)
    return _fb(f)


def _feedback(request, fid: int) -> Feedback:
    f = get_or_404(Feedback, pk=fid)
    _own(request, f.branch_id) if f.branch_id else None
    return f


@router.get("/item/{int:fid}", auth=auth)
def feedback_get(request, fid: int):
    _guard(request)
    return _fb(_feedback(request, fid))


class ResolveIn(Schema):
    status: str
    resolution: str = ""


@router.patch("/item/{int:fid}", auth=auth)
def feedback_resolve(request, fid: int, data: ResolveIn):
    _guard(request, "guest.manage")
    f = _feedback(request, fid)
    if data.status not in Status.values:
        raise HttpError(400, "Holat noto'g'ri.")
    text = data.resolution.strip()[:2000]
    if data.status == Status.DONE and f.is_complaint and len(text) < 5:
        raise HttpError(400, "Nima qilinganini yozing — shikoyat shundan keyin yopiladi.")
    f.status, f.resolution = data.status, text
    if data.status == Status.DONE:
        f.resolved_by, f.resolved_at = request.auth, timezone.now()
    else:
        f.resolved_by, f.resolved_at = None, None
    f.save(update_fields=["status", "resolution", "resolved_by", "resolved_at", "updated_at"])
    record(request, "update", f)
    return _fb(f)


@router.post("/item/{int:fid}/task", auth=auth)
def feedback_task(request, fid: int):
    """Shikoyatdan vazifa: «Vazifalar» moduli tinglaydi va vazifa raqamini qaytaradi (modullar bir-birini chaqirmaydi)."""
    _guard(request, "guest.manage")
    f = _feedback(request, fid)
    if f.task_id:
        return _fb(f)
    if not request.tenant.module_enabled("tasks"):
        raise HttpError(400, "«Vazifalar» moduli yoqilmagan.")
    payload = {"feedback_id": f.pk, "rating": f.rating, "comment": f.comment, "place": f.place, "branch_id": f.branch_id,
               "name": f.name, "phone": f.phone, "reporter_id": str(request.auth.pk)}
    emit("guest.complaint_task", payload, tenant=request.tenant)
    if not payload.get("task_id"):
        raise HttpError(400, "Vazifa ochilmadi. Qaytadan urinib ko'ring.")
    f.task_id = payload["task_id"]
    if f.status == Status.NEW:
        f.status = Status.WORK
    f.save(update_fields=["task_id", "status", "updated_at"])
    return _fb(f)


# ------------------------------------------------------------------ QR nuqtalar
def _counts(ids) -> dict:
    return {r["point_id"]: r for r in _in(Feedback.objects.filter(point__isnull=False), ids).values("point_id").annotate(c=Count("id"), a=Avg("rating"))}


@router.get("/points", auth=auth)
def points(request, branch_id: Optional[int] = None):
    _guard(request)
    ids = _ids(request, branch_id)
    n = _counts(ids)
    return [_point(request, p, n) for p in _in(QrPoint.objects.select_related("branch"), ids)]


class PointIn(Schema):
    branch_id: int
    label: str
    kind: str = "table"


@router.post("/points", auth=auth)
def point_add(request, data: PointIn):
    _guard(request, "guest.manage")
    _own(request, data.branch_id)
    b = get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    label = data.label.strip()[:60]
    if not label:
        raise HttpError(400, "Joy nomini yozing: masalan «Stol 5» yoki «Kassa».")
    if QrPoint.objects.filter(branch=b, label__iexact=label).exists():
        raise HttpError(400, "Bu filialda shunday nomli QR bor.")
    p = QrPoint.objects.create(branch=b, label=label, kind=data.kind if data.kind in PointKind.values else PointKind.OTHER)
    record(request, "create", p)
    return _point(request, p)


class FromTablesIn(Schema):
    branch_id: int


@router.post("/points/from-tables", auth=auth)
def points_from_tables(request, data: FromTablesIn):
    """Zal xaritasidagi har stolga bittadan QR (bor bo'lsa — takrorlanmaydi)."""
    _guard(request, "guest.manage")
    _own(request, data.branch_id)
    b = get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    if not request.tenant.module_enabled("tables"):
        raise HttpError(400, "«Stollar va zal» moduli yoqilmagan — QR'ni qo'lda qo'shing.")
    from modules.tables.models import Table
    have = set(QrPoint.objects.filter(branch=b, table_id__isnull=False).values_list("table_id", flat=True))
    names = {x.lower() for x in QrPoint.objects.filter(branch=b).values_list("label", flat=True)}
    made = 0
    for t in Table.objects.filter(is_active=True).filter(Q(branch=b) | Q(branch__isnull=True)).order_by("id"):
        label = f"Stol {t.number}"[:60]
        if t.pk in have or label.lower() in names:
            continue
        QrPoint.objects.create(branch=b, kind=PointKind.TABLE, label=label, table_id=t.pk)
        made += 1
    return {"created": made}


class PointPatch(Schema):
    label: Optional[str] = None
    kind: Optional[str] = None
    is_active: Optional[bool] = None


def _p(request, pid: int) -> QrPoint:
    p = get_or_404(QrPoint, pk=pid)
    _own(request, p.branch_id)
    return p


@router.patch("/points/{int:pid}", auth=auth)
def point_edit(request, pid: int, data: PointPatch):
    _guard(request, "guest.manage")
    p = _p(request, pid)
    if data.label is not None:
        label = data.label.strip()[:60]
        if not label:
            raise HttpError(400, "Joy nomi bo'sh bo'lmasin.")
        p.label = label
    if data.kind in PointKind.values:
        p.kind = data.kind
    if data.is_active is not None:
        p.is_active = data.is_active
    p.save()
    return _point(request, p, _counts([p.branch_id]))


@router.delete("/points/{int:pid}", auth=auth)
def point_delete(request, pid: int):
    """Fikr kelgan QR o'chirilmaydi — o'chirib qo'yiladi (chop etilgan qog'oz ishlamay qoladi, tarix saqlanadi)."""
    _guard(request, "guest.manage")
    p = _p(request, pid)
    if p.feedback.exists():
        p.is_active = False
        p.save(update_fields=["is_active", "updated_at"])
        return {"ok": True, "deactivated": True}
    record(request, "delete", p)
    p.delete()
    return {"ok": True, "deactivated": False}


@router.get("/labels", auth=auth)
def labels(request, branch_id: Optional[int] = None, ids: str = ""):
    """Chop etish uchun: har nuqtaning QR kodi (SVG) va havolasi."""
    _guard(request)
    qs = _in(QrPoint.objects.filter(is_active=True).select_related("branch"), _ids(request, branch_id))
    want = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    if want:
        qs = qs.filter(pk__in=want)
    return [{"id": p.pk, "label": p.label, "branch": p.branch.name, "kind": p.kind, "url": svc.point_url(request, p),
             "svg": svc.qr_svg(svc.point_url(request, p))} for p in qs[:400]]


# ------------------------------------------------------------------ sozlama
class SettingsIn(Schema):
    notify_low: bool = True
    review_url: str = ""


@router.put("/settings", auth=auth)
def save_settings(request, data: SettingsIn):
    _guard(request, "guest.manage")
    url = data.review_url.strip()[:300]
    if url and not url.lower().startswith(("https://", "http://")):
        raise HttpError(400, "Havola https:// bilan boshlansin.")
    t = request.tenant
    s = dict(t.settings or {})
    mods = dict(s.get("modules") or {})
    mods["guest"] = {**(mods.get("guest") or {}), "notify_low": data.notify_low, "review_url": url}
    s["modules"] = mods
    t.settings = s
    t.save(update_fields=["settings"])
    return {"notify_low": data.notify_low, "review_url": url}
