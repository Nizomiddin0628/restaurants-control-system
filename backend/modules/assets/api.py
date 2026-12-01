"""Investitsiya va aktivlar API — /api/v1/assets/...

Ko'rish: assets.view (filial direktori — faqat o'z filiallari). Sanash, ta'mirga berish: assets.count.
Aktiv, investitsiya xarajati, filial pasporti, dalolatnoma ochish: assets.manage.
Dalolatnomani imzolash: faqat dalolatnomadagi tomonlar (topshiruvchi va qabul qiluvchi) — o'z nomidan.
"""
from __future__ import annotations

import io
import re
from datetime import date as date_cls
from datetime import datetime
from typing import Optional

from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from ninja import File, Form, Router, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.models import Branch, User

from . import services as svc
from .models import (
    Asset,
    AssetCategory,
    AssetDoc,
    AssetStatus,
    BranchInfo,
    BranchStatus,
    Condition,
    Count,
    CountItem,
    CountKind,
    CountStatus,
    DocKind,
    Expense,
    ExpenseKind,
    Loss,
    LossReason,
    LossStatus,
    Repair,
    RepairStatus,
)

router = Router(tags=["assets"])

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "heic"}
DOC_EXT = IMAGE_EXT | {"pdf", "doc", "docx", "xls", "xlsx"}


NOT_FOUND = {"Asset": "Aktiv topilmadi.", "Count": "Dalolatnoma topilmadi.", "CountItem": "Band topilmadi.", "Repair": "Ta'mir arizasi topilmadi.",
             "Loss": "Yo'qotish yozuvi topilmadi.", "AssetDoc": "Hujjat topilmadi.", "Expense": "Xarajat topilmadi.", "AssetCategory": "Toifa topilmadi.",
             "Branch": "Filial topilmadi."}


def get_or_404(qs, **kw):
    """get_object_or_404 o'rniga — xato matni o'zbekcha («No Count matches the given query» emas)."""
    model = qs if isinstance(qs, type) else qs.model
    obj = (model.objects if isinstance(qs, type) else qs).filter(**kw).first()
    if obj is None:
        raise HttpError(404, NOT_FOUND.get(model.__name__, "Topilmadi."))
    return obj


def _guard(request, perm: str = "assets.view"):
    require_module(request, "assets")
    require_perm(request, perm)


def _can(request, code: str) -> bool:
    return request.auth.has_perm_code(code)


def _scope(request) -> set[int] | None:
    return request.auth.branch_scope()


def _branch_ok(request, branch_id: Optional[int]) -> None:
    s = _scope(request)
    if s is not None and branch_id not in s:
        raise HttpError(403, "Bu filial sizga biriktirilmagan.")


def _ids(request, branch_id: Optional[int]) -> list[int] | None:
    """Ko'rinadigan filiallar: tanlangan bitta filial yoki ruxsat etilganlarning hammasi (None — cheklovsiz)."""
    if branch_id:
        _branch_ok(request, branch_id)
        return [branch_id]
    s = _scope(request)
    return sorted(s) if s is not None else None


def _in(qs, ids, f: str = "branch_id"):
    return qs if ids is None else qs.filter(**{f"{f}__in": ids})


def _d(v) -> Optional[str]:
    return v.isoformat() if v else None


def _uname(u) -> Optional[str]:
    return (u.full_name or u.phone) if u else None


def _ext(f: UploadedFile) -> str:
    return (f.name or "").lower().rsplit(".", 1)[-1]


def _file(f: UploadedFile, kinds: set[str], mb: int = 20):
    if _ext(f) not in kinds:
        raise HttpError(400, "Bu turdagi faylni yuklab bo'lmaydi.")
    if f.size > mb * 1024 * 1024:
        raise HttpError(400, f"Fayl juda katta — {mb} MB gacha.")


STATUS = dict(AssetStatus.choices)
COND = dict(Condition.choices)


# ------------------------------------------------------------------ chiqish
def _asset_row(a: Asset, on=None) -> dict:
    uv = svc.unit_value(a, on)
    return {"id": a.pk, "inv_no": a.inv_no, "name": a.name, "qty": a.qty, "unit_cost": a.unit_cost, "total_cost": a.unit_cost * a.qty,
            "book_value": uv * a.qty, "unit_value": uv, "status": a.status, "status_label": STATUS.get(a.status, a.status),
            "condition": a.condition, "condition_label": COND.get(a.condition, a.condition), "location": a.location,
            "purchase_date": _d(a.purchase_date), "photo": a.photo.url if a.photo else None,
            "category": {"id": a.category_id, "name": a.category.name, "icon": a.category.icon} if a.category_id else None,
            "branch": {"id": a.branch_id, "name": a.branch.name} if a.branch_id else None, "responsible": _uname(a.responsible)}


def _asset_full(request, a: Asset) -> dict:
    out = _asset_row(a)
    life = a.category.life_months if a.category_id else 60
    used = svc.months_between(a.purchase_date, timezone.localdate()) if a.purchase_date else 0
    out.update(supplier=a.supplier, serial_no=a.serial_no, warranty_until=_d(a.warranty_until), note=a.note, category_id=a.category_id,
               branch_id=a.branch_id, life_months=life, months_used=used, monthly_dep=round(a.unit_cost * a.qty / life) if life else 0,
               warranty_ok=bool(a.warranty_until and a.warranty_until >= timezone.localdate()),
               docs=[{"id": d.pk, "kind": d.kind, "kind_label": DocKind(d.kind).label, "title": d.title or d.file.name.rsplit("/", 1)[-1],
                      "url": d.file.url, "date": _d(d.created_at.date())} for d in a.docs.all()],
               repairs=[_repair_out(r) for r in a.repairs.all()[:20]],
               in_repair=a.repairs.filter(status=RepairStatus.OPEN).count(),
               losses=[_loss_out(x) for x in a.losses.select_related("responsible").all()[:20]],
               counts=[{"count_id": i.count_id, "number": i.count.number, "date": _d(i.count.date), "kind": i.count.kind,
                        "kind_label": CountKind(i.count.kind).label, "expected": i.expected_qty, "found": i.found_qty, "broken": i.broken_qty}
                       for i in a.count_items.select_related("count").filter(count__status=CountStatus.SIGNED).order_by("-count__date", "-count__number")[:10]],
               qr=svc.qr_svg(_qr_url(request, a), scale=5), qr_url=_qr_url(request, a),
               can={"manage": _can(request, "assets.manage"), "count": _can(request, "assets.count")})
    return out


def _qr_url(request, a: Asset) -> str:
    return request.build_absolute_uri(f"/admin/assets/a/{a.inv_no}")


def _repair_out(r: Repair) -> dict:
    return {"id": r.pk, "asset_id": r.asset_id, "asset": r.asset.name, "inv_no": r.asset.inv_no, "branch": r.asset.branch.name if r.asset.branch_id else "",
            "problem": r.problem, "vendor": r.vendor, "cost": r.cost, "status": r.status, "opened_at": _d(r.opened_at), "closed_at": _d(r.closed_at),
            "days": ((r.closed_at or timezone.localdate()) - r.opened_at).days, "note": r.note, "reported_by": _uname(r.reported_by)}


def _loss_out(x: Loss) -> dict:
    return {"id": x.pk, "asset_id": x.asset_id, "name": x.name, "inv_no": x.inv_no, "qty": x.qty, "amount": x.amount, "reason": x.reason,
            "reason_label": LossReason(x.reason).label, "status": x.status, "status_label": LossStatus(x.status).label, "date": _d(x.date),
            "responsible": _uname(x.responsible), "count_id": x.count_id, "count_number": x.count.number if x.count_id else None,
            "branch": x.branch.name if x.branch_id else "", "note": x.note}


def _count_row(c: Count, me: User | None = None) -> dict:
    s = svc.signers(c)
    t = c.totals or {}
    out = {"id": c.pk, "number": c.number, "kind": c.kind, "kind_label": CountKind(c.kind).label, "status": c.status,
           "status_label": CountStatus(c.status).label, "date": _d(c.date), "branch": {"id": c.branch_id, "name": c.branch.name},
           "from": _uname(s["from"]), "to": _uname(s["to"]), "from_signed": bool(c.from_signed_at), "to_signed": bool(c.to_signed_at),
           "items": t.get("items", 0), "counted": t.get("counted", 0), "value": t.get("value", 0), "missing_amount": t.get("missing_amount", 0),
           "missing_qty": t.get("missing_qty", 0), "broken_qty": t.get("broken_qty", 0), "broken_amount": t.get("broken_amount", 0),
           "extra_qty": t.get("extra_qty", 0)}
    if me is not None:
        out["my_side"] = _my_side(c, me)
    return out


def _my_side(c: Count, me: User) -> Optional[str]:
    return svc.my_side(c, me)


# ------------------------------------------------------------------ sxemalar
class AssetIn(Schema):
    name: str
    branch_id: int
    category_id: Optional[int] = None
    inv_no: str = ""
    qty: int = 1
    unit_cost: int = 0
    purchase_date: Optional[date_cls] = None
    supplier: str = ""
    serial_no: str = ""
    warranty_until: Optional[date_cls] = None
    location: str = ""
    status: str = "in_use"
    condition: str = "good"
    note: str = ""


class ExpenseIn(Schema):
    branch_id: int
    kind: str = "other"
    title: str
    amount: int
    date: date_cls
    supplier: str = ""
    note: str = ""


class InfoIn(Schema):
    status: str = "active"
    opened_on: Optional[date_cls] = None
    area_m2: int = 0
    seats: int = 0
    note: str = ""


class CategoryIn(Schema):
    name: str
    code: str
    icon: str = ""
    life_months: int = 60


class RepairIn(Schema):
    problem: str
    vendor: str = ""


class RepairClose(Schema):
    cost: int = 0
    note: str = ""


class WriteOffIn(Schema):
    note: str


class LossPatch(Schema):
    status: Optional[str] = None
    note: Optional[str] = None
    amount: Optional[int] = None


class CountIn(Schema):
    branch_id: int
    kind: str
    to_user_id: Optional[str] = None
    date: Optional[date_cls] = None
    note: str = ""


class ItemPatch(Schema):
    found_qty: Optional[int] = None
    broken_qty: Optional[int] = None
    note: Optional[str] = None
    clear: bool = False


class ExtraIn(Schema):
    name: str
    category_id: Optional[int] = None
    qty: int = 1
    unit_value: int = 0
    location: str = ""
    note: str = ""


class SignIn(Schema):
    name: str
    agree: bool = False


# ------------------------------------------------------------------ bosh sahifa
@router.get("/home", auth=auth)
def home(request, branch_id: Optional[int] = None):
    _guard(request)
    svc.ensure_categories()
    ids = _ids(request, branch_id)
    today = timezone.localdate()
    assets = list(_in(svc.live_assets(), ids).select_related("category", "branch"))
    live = [a for a in assets if a.status in svc.ACTIVE]
    qty = sum(a.qty for a in live)
    repair = svc.repair_qty(live)
    in_use = max(0, sum(a.qty for a in live if a.status in (AssetStatus.IN_USE, AssetStatus.REPAIR)) - repair)
    lost_qty = _in(Loss.objects.filter(reason__in=[LossReason.MISSING, LossReason.STOLEN]), ids).aggregate(s=Sum("qty"))["s"] or 0
    inv = svc.investment(ids)
    cats = {}
    for a in live:
        k = a.category_id or 0
        c = cats.setdefault(k, {"id": a.category_id, "name": a.category.name if a.category_id else "Toifasiz",
                                "icon": a.category.icon if a.category_id else "📦", "records": 0, "qty": 0, "value": 0})
        c["records"] += 1
        c["qty"] += a.qty
        c["value"] += svc.book_value(a, today)
    me = request.auth
    open_counts = list(_in(Count.objects.filter(status__in=[CountStatus.COUNTING, CountStatus.REVIEW]), ids).select_related("branch", "from_user", "to_user", "created_by"))
    my_sign = [_count_row(c, me) for c in svc.waiting_sign(me)]
    out = {
        "can": {"manage": _can(request, "assets.manage"), "count": _can(request, "assets.count")},
        "kpi": {"investment": inv["total"], "qty": qty, "records": len(live), "in_use": in_use, "in_use_pct": round(100 * in_use / qty, 1) if qty else 0,
                "repair": repair, "lost": lost_qty, "book_value": sum(svc.book_value(a, today) for a in live),
                "cost": sum(a.unit_cost * a.qty for a in live)},
        "structure": inv, "categories": sorted(cats.values(), key=lambda c: -c["value"]),
        "open_counts": [_count_row(c, me) for c in open_counts], "my_sign": my_sign,
        "branches": [_branch_card(b, today) for b in svc.branches(request.auth)],
        "statuses": [{"value": v, "label": lbl} for v, lbl in AssetStatus.choices],
        "conditions": [{"value": v, "label": lbl} for v, lbl in Condition.choices],
        "expense_kinds": [{"value": v, "label": lbl} for v, lbl in ExpenseKind.choices],
    }
    if branch_id:
        b = get_or_404(Branch, pk=branch_id)
        out["branch"] = _branch_detail(b)
    return out


def _branch_card(b: Branch, today) -> dict:
    bi = BranchInfo.objects.filter(branch=b).select_related("director").first()
    live = list(svc.live_assets(b.pk).filter(status__in=svc.ACTIVE).select_related("category"))
    inv = svc.investment([b.pk])
    return {"id": b.pk, "name": b.name, "address": b.address, "status": bi.status if bi else "active",
            "status_label": BranchStatus(bi.status).label if bi else "Faol", "opened_on": _d(bi.opened_on) if bi else None,
            "director": _uname(bi.director) if bi else None, "director_since": _d(bi.director_since) if bi else None,
            "investment": inv["total"], "qty": sum(a.qty for a in live), "book_value": sum(svc.book_value(a, today) for a in live),
            "repairs": Repair.objects.filter(asset__branch=b, status=RepairStatus.OPEN).count(),
            "losses": Loss.objects.filter(branch=b, status=LossStatus.OPEN).aggregate(s=Sum("amount"))["s"] or 0,
            "last_count": _d(Count.objects.filter(branch=b, status=CountStatus.SIGNED).order_by("-date").values_list("date", flat=True).first())}


def _branch_detail(b: Branch) -> dict:
    bi = svc.info(b)
    first_a = svc.live_assets(b.pk).exclude(purchase_date=None).order_by("purchase_date").values_list("purchase_date", flat=True).first()
    first_e = Expense.objects.filter(branch=b).order_by("date").values_list("date", flat=True).first()
    start = min([d for d in (first_a, first_e) if d], default=None)
    steps = [{"title": "Investitsiya kiritildi", "date": _d(start), "done": bool(start)},
             {"title": "Filial ochildi", "date": _d(bi.opened_on), "done": bool(bi.opened_on and bi.opened_on <= timezone.localdate())}]
    for c in Count.objects.filter(branch=b, kind__in=[CountKind.HANDOVER, CountKind.TAKEOVER], status=CountStatus.SIGNED).order_by("date", "number").select_related("to_user"):
        steps.append({"title": ("Direktorga topshirildi" if c.kind == CountKind.HANDOVER else "Qayta qabul qilindi") + f" — {_uname(c.to_user)}",
                      "date": _d(c.date), "done": True, "count_id": c.pk})
    cur = Count.objects.filter(branch=b, status__in=[CountStatus.COUNTING, CountStatus.REVIEW]).order_by("-date").first()
    if cur:
        steps.append({"title": f"{CountKind(cur.kind).label} — {CountStatus(cur.status).label.lower()}", "date": _d(cur.date), "done": False, "now": True, "count_id": cur.pk})
    else:
        steps.append({"title": "Keyingi inventarizatsiya yoki qayta qabul", "date": None, "done": False})
    return {"id": b.pk, "name": b.name, "address": b.address, "status": bi.status, "status_label": BranchStatus(bi.status).label,
            "opened_on": _d(bi.opened_on), "area_m2": bi.area_m2, "seats": bi.seats, "note": bi.note,
            "director": _uname(bi.director), "director_id": str(bi.director_id) if bi.director_id else None, "director_since": _d(bi.director_since),
            "steps": steps, "history": svc.director_history(b.pk),
            "acts": [_count_row(c) for c in Count.objects.filter(branch=b, status=CountStatus.SIGNED).select_related("branch", "from_user", "to_user", "created_by")[:6]]}


@router.get("/meta", auth=auth)
def meta(request):
    """Formalar uchun: toifalar, filiallar, xodimlar (direktor tanlash)."""
    _guard(request)
    svc.ensure_categories()
    users = User.objects.filter(is_active=True, memberships__is_active=True).exclude(memberships__role__code="platform_support").distinct().order_by("full_name")
    return {"categories": [{"id": c.pk, "name": c.name, "code": c.code, "icon": c.icon, "life_months": c.life_months} for c in AssetCategory.objects.filter(is_active=True)],
            "branches": [{"id": b.pk, "name": b.name} for b in svc.branches(request.auth)],
            "users": [{"id": str(u.pk), "full_name": u.full_name or u.phone} for u in users],
            "statuses": [{"value": v, "label": lbl} for v, lbl in AssetStatus.choices],
            "conditions": [{"value": v, "label": lbl} for v, lbl in Condition.choices],
            "doc_kinds": [{"value": v, "label": lbl} for v, lbl in DocKind.choices],
            "expense_kinds": [{"value": v, "label": lbl} for v, lbl in ExpenseKind.choices]}


# ------------------------------------------------------------------ aktivlar
@router.get("/list", auth=auth)
def asset_list(request, branch_id: Optional[int] = None, category_id: Optional[int] = None, status: str = "", q: str = ""):
    _guard(request)
    ids = _ids(request, branch_id)
    qs = _in(svc.live_assets(), ids).select_related("category", "branch", "responsible")
    if category_id:
        qs = qs.filter(category_id=category_id)
    if status == "active" or not status:
        qs = qs.filter(status__in=svc.ACTIVE)
    elif status != "all":
        qs = qs.filter(status=status)
    if q.strip():
        s = q.strip()
        qs = qs.filter(Q(name__icontains=s) | Q(inv_no__icontains=s) | Q(serial_no__icontains=s) | Q(location__icontains=s) | Q(supplier__icontains=s))
    today = timezone.localdate()
    return [_asset_row(a, today) for a in qs[:2000]]


def _asset(request, aid: int) -> Asset:
    a = get_or_404(Asset.objects.select_related("category", "branch", "responsible"), pk=aid, is_active=True)
    _branch_ok(request, a.branch_id)
    return a


@router.get("/a/{inv}", auth=auth)
def asset_by_inv(request, inv: str):
    """QR yorliqdan: inventar raqami bo'yicha aktiv kartasi."""
    _guard(request)
    a = Asset.objects.filter(inv_no__iexact=inv.strip(), is_active=True).select_related("category", "branch", "responsible").first()
    if a is None:
        raise HttpError(404, f"«{inv}» inventar raqamli aktiv topilmadi.")
    _branch_ok(request, a.branch_id)
    return _asset_full(request, a)


@router.get("/item/{int:aid}", auth=auth)
def asset_get(request, aid: int):
    _guard(request)
    return _asset_full(request, _asset(request, aid))


def _apply(a: Asset, d: AssetIn, request):
    name = d.name.strip()[:160]
    if not name:
        raise HttpError(400, "Aktiv nomini yozing.")
    _branch_ok(request, d.branch_id)
    if not Branch.objects.filter(pk=d.branch_id, deleted_at__isnull=True).exists():
        raise HttpError(400, "Filialni tanlang.")
    cat = AssetCategory.objects.filter(pk=d.category_id).first() if d.category_id else None
    inv = re.sub(r"\s+", "", d.inv_no.strip().upper())[:30]
    if inv and Asset.objects.filter(inv_no__iexact=inv).exclude(pk=a.pk).exists():
        raise HttpError(400, f"«{inv}» inventar raqami band — boshqasini yozing yoki bo'sh qoldiring (o'zi beriladi).")
    if d.qty < 0 or d.unit_cost < 0:
        raise HttpError(400, "Son va narx manfiy bo'lmaydi.")
    if d.status not in AssetStatus.values or d.condition not in Condition.values:
        raise HttpError(400, "Noto'g'ri holat.")
    a.name, a.branch_id, a.category = name, d.branch_id, cat
    a.inv_no = inv or a.inv_no or svc.next_inv_no(cat)
    a.qty, a.unit_cost, a.purchase_date = d.qty, d.unit_cost, d.purchase_date
    a.supplier, a.serial_no, a.warranty_until = d.supplier.strip()[:120], d.serial_no.strip()[:80], d.warranty_until
    a.location, a.status, a.condition, a.note = d.location.strip()[:60], d.status, d.condition, d.note.strip()
    if not a.responsible_id:
        bi = BranchInfo.objects.filter(branch_id=d.branch_id).first()
        a.responsible = bi.director if bi else None


@router.post("/item", auth=auth)
def asset_create(request, data: AssetIn):
    _guard(request, "assets.manage")
    a = Asset(created_by=request.auth)
    _apply(a, data, request)
    a.save()
    record(request, "create", a)
    return _asset_full(request, a)


@router.put("/item/{int:aid}", auth=auth)
def asset_update(request, aid: int, data: AssetIn):
    _guard(request, "assets.manage")
    a = _asset(request, aid)
    before = {"unit_cost": a.unit_cost, "qty": a.qty, "status": a.status}
    _apply(a, data, request)
    a.save()
    record(request, "update", a, before=before)
    return _asset_full(request, a)


@router.delete("/item/{int:aid}", auth=auth)
def asset_delete(request, aid: int):
    """Xato kiritilgan yozuvni o'chirish. Haqiqiy chiqim uchun «Hisobdan chiqarish» ishlatiladi."""
    _guard(request, "assets.manage")
    a = _asset(request, aid)
    if a.count_items.filter(count__status=CountStatus.SIGNED).exists():
        raise HttpError(400, "Bu aktiv imzolangan dalolatnomada bor — o'chirib bo'lmaydi. «Hisobdan chiqarish»ni ishlating.")
    a.is_active = False
    a.save(update_fields=["is_active", "updated_at"])
    record(request, "delete", a)
    return {"ok": True}


@router.post("/item/{int:aid}/photo", auth=auth)
def asset_photo(request, aid: int, file: UploadedFile = File(...)):
    _guard(request, "assets.count")
    a = _asset(request, aid)
    _file(file, IMAGE_EXT, 15)
    a.photo = file
    a.save(update_fields=["photo", "updated_at"])
    return {"photo": a.photo.url}


@router.post("/item/{int:aid}/docs", auth=auth)
def asset_doc(request, aid: int, kind: str = Form("other"), title: str = Form(""), file: UploadedFile = File(...)):
    _guard(request, "assets.manage")
    a = _asset(request, aid)
    _file(file, DOC_EXT, 20)
    d = AssetDoc.objects.create(asset=a, branch=a.branch, kind=kind if kind in DocKind.values else "other", title=title.strip()[:160], file=file, uploaded_by=request.auth)
    return {"id": d.pk, "url": d.file.url}


@router.delete("/docs/{int:did}", auth=auth)
def doc_delete(request, did: int):
    _guard(request, "assets.manage")
    d = get_or_404(AssetDoc, pk=did)
    _branch_ok(request, d.branch_id)
    d.file.delete(save=False)
    d.delete()
    return {"ok": True}


@router.post("/item/{int:aid}/write-off", auth=auth)
def asset_write_off(request, aid: int, data: WriteOffIn):
    """Eskirgan yoki yaroqsiz aktivni hisobdan chiqarish — qoldiq qiymati yo'qotish sifatida yoziladi."""
    _guard(request, "assets.manage")
    a = _asset(request, aid)
    if not data.note.strip():
        raise HttpError(400, "Sababini yozing.")
    if a.status in (AssetStatus.WRITTEN_OFF, AssetStatus.LOST):
        raise HttpError(400, "Bu aktiv allaqachon ro'yxatdan chiqqan.")
    Loss.objects.create(branch=a.branch, asset=a, name=a.name, inv_no=a.inv_no, qty=a.qty, amount=svc.book_value(a), reason=LossReason.WRITTEN_OFF,
                        status=LossStatus.WRITTEN_OFF, responsible=a.responsible, date=timezone.localdate(), note=data.note.strip())
    a.status = AssetStatus.WRITTEN_OFF
    a.save(update_fields=["status", "updated_at"])
    record(request, "update", a, after={"status": "written_off", "note": data.note})
    return _asset_full(request, a)


# ------------------------------------------------------------------ ta'mir
@router.get("/repairs", auth=auth)
def repairs(request, branch_id: Optional[int] = None, status: str = ""):
    _guard(request)
    qs = _in(Repair.objects.select_related("asset", "asset__branch", "reported_by"), _ids(request, branch_id), "asset__branch_id")
    if status in RepairStatus.values:
        qs = qs.filter(status=status)
    return [_repair_out(r) for r in qs[:500]]


@router.post("/item/{int:aid}/repairs", auth=auth)
def repair_open(request, aid: int, data: RepairIn):
    _guard(request, "assets.count")
    a = _asset(request, aid)
    if not data.problem.strip():
        raise HttpError(400, "Nima buzilganini yozing.")
    if a.status in (AssetStatus.LOST, AssetStatus.WRITTEN_OFF):
        raise HttpError(400, "Bu aktiv ro'yxatdan chiqqan.")
    if a.repairs.filter(status=RepairStatus.OPEN).count() >= max(1, a.qty):
        raise HttpError(400, "Bu yozuvdagi hamma donalar allaqachon ta'mirda.")
    return _repair_out(svc.open_repair(a, data.problem.strip()[:300], request.auth, data.vendor.strip()[:120]))


@router.post("/repairs/{int:rid}/close", auth=auth)
def repair_close(request, rid: int, data: RepairClose):
    _guard(request, "assets.count")
    r = get_or_404(Repair.objects.select_related("asset", "asset__branch"), pk=rid)
    _branch_ok(request, r.asset.branch_id)
    if r.status == RepairStatus.DONE:
        raise HttpError(400, "Ta'mir allaqachon yopilgan.")
    return _repair_out(svc.close_repair(r, data.cost, data.note.strip()))


# ------------------------------------------------------------------ yo'qotishlar
@router.get("/losses", auth=auth)
def losses(request, branch_id: Optional[int] = None, status: str = ""):
    _guard(request)
    qs = _in(Loss.objects.select_related("responsible", "count", "branch"), _ids(request, branch_id))
    if status in LossStatus.values:
        qs = qs.filter(status=status)
    rows = [_loss_out(x) for x in qs[:500]]
    return {"rows": rows, "open": sum(r["amount"] for r in rows if r["status"] == "open"),
            "compensated": sum(r["amount"] for r in rows if r["status"] == "compensated"), "written_off": sum(r["amount"] for r in rows if r["status"] == "written_off")}


@router.patch("/losses/{int:lid}", auth=auth)
def loss_patch(request, lid: int, data: LossPatch):
    _guard(request, "assets.manage")
    x = get_or_404(Loss, pk=lid)
    _branch_ok(request, x.branch_id)
    if data.status is not None:
        if data.status not in LossStatus.values:
            raise HttpError(400, "Noto'g'ri holat.")
        x.status = data.status
    if data.note is not None:
        x.note = data.note.strip()
    if data.amount is not None:
        if data.amount < 0:
            raise HttpError(400, "Summa manfiy bo'lmaydi.")
        x.amount = data.amount
    x.save()
    record(request, "update", x)
    return _loss_out(x)


# ------------------------------------------------------------------ investitsiya xarajatlari va filial pasporti
@router.get("/expenses", auth=auth)
def expenses(request, branch_id: Optional[int] = None):
    _guard(request)
    labels = dict(ExpenseKind.choices)
    return [{"id": e.pk, "branch": e.branch.name, "branch_id": e.branch_id, "kind": e.kind, "kind_label": labels.get(e.kind, e.kind), "title": e.title,
             "amount": e.amount, "date": _d(e.date), "supplier": e.supplier, "note": e.note}
            for e in _in(Expense.objects.select_related("branch"), _ids(request, branch_id))]


def _exp_apply(e: Expense, d: ExpenseIn, request):
    _branch_ok(request, d.branch_id)
    if not d.title.strip() or d.amount <= 0:
        raise HttpError(400, "Nomi va summasini yozing.")
    e.branch_id, e.kind, e.title, e.amount, e.date = d.branch_id, d.kind if d.kind in ExpenseKind.values else "other", d.title.strip()[:160], d.amount, d.date
    e.supplier, e.note = d.supplier.strip()[:120], d.note.strip()


@router.post("/expenses", auth=auth)
def expense_create(request, data: ExpenseIn):
    _guard(request, "assets.manage")
    e = Expense(created_by=request.auth)
    _exp_apply(e, data, request)
    e.save()
    record(request, "create", e)
    return {"id": e.pk}


@router.put("/expenses/{int:eid}", auth=auth)
def expense_update(request, eid: int, data: ExpenseIn):
    _guard(request, "assets.manage")
    e = get_or_404(Expense, pk=eid)
    _branch_ok(request, e.branch_id)
    _exp_apply(e, data, request)
    e.save()
    return {"id": e.pk}


@router.delete("/expenses/{int:eid}", auth=auth)
def expense_delete(request, eid: int):
    _guard(request, "assets.manage")
    e = get_or_404(Expense, pk=eid)
    _branch_ok(request, e.branch_id)
    record(request, "delete", e)
    e.delete()
    return {"ok": True}


@router.put("/branches/{int:bid}/info", auth=auth)
def branch_info(request, bid: int, data: InfoIn):
    _guard(request, "assets.manage")
    _branch_ok(request, bid)
    bi = svc.info(get_or_404(Branch, pk=bid))
    if data.status not in BranchStatus.values:
        raise HttpError(400, "Noto'g'ri holat.")
    bi.status, bi.opened_on, bi.area_m2, bi.seats, bi.note = data.status, data.opened_on, max(0, data.area_m2), max(0, data.seats), data.note.strip()
    bi.save()
    return _branch_detail(bi.branch)


@router.post("/categories", auth=auth)
def category_create(request, data: CategoryIn):
    _guard(request, "assets.manage")
    code = re.sub(r"[^A-Z0-9]", "", data.code.upper())[:6]
    if not data.name.strip() or not code:
        raise HttpError(400, "Nomi va qisqa kodini yozing (masalan: BAR).")
    if AssetCategory.objects.filter(code=code, is_active=True).exists():
        raise HttpError(400, f"«{code}» kodi band.")
    c = AssetCategory.objects.create(name=data.name.strip()[:80], code=code, icon=data.icon[:8], life_months=max(0, data.life_months),
                                     sort_order=AssetCategory.objects.count())
    return {"id": c.pk}


@router.put("/categories/{int:cid}", auth=auth)
def category_update(request, cid: int, data: CategoryIn):
    _guard(request, "assets.manage")
    c = get_or_404(AssetCategory, pk=cid)
    c.name, c.icon, c.life_months = data.name.strip()[:80] or c.name, data.icon[:8], max(0, data.life_months)
    c.save()
    return {"id": c.pk}


# ------------------------------------------------------------------ dalolatnomalar
@router.get("/counts", auth=auth)
def counts(request, branch_id: Optional[int] = None):
    _guard(request)
    qs = _in(Count.objects.select_related("branch", "from_user", "to_user", "created_by"), _ids(request, branch_id))
    return [_count_row(c, request.auth) for c in qs.exclude(status=CountStatus.CANCELLED)[:300]]


@router.post("/counts", auth=auth)
def count_create(request, data: CountIn):
    """Dalolatnoma ochish. Topshirish — birinchi direktorga; qayta qabul — direktor almashganda (eski direktor topshiradi);
    inventarizatsiya — joriy direktor bilan rejali sanash."""
    _guard(request, "assets.manage")
    _branch_ok(request, data.branch_id)
    b = get_or_404(Branch, pk=data.branch_id, deleted_at__isnull=True)
    if data.kind not in CountKind.values:
        raise HttpError(400, "Dalolatnoma turini tanlang.")
    if Count.objects.filter(branch=b, status__in=[CountStatus.COUNTING, CountStatus.REVIEW]).exists():
        raise HttpError(400, "Bu filialda tugallanmagan dalolatnoma bor — avval uni yakunlang yoki bekor qiling.")
    if not svc.live_assets(b.pk).filter(status__in=svc.ACTIVE).exists():
        raise HttpError(400, "Bu filialda hali aktiv yo'q — avval aktivlarni kiriting.")
    bi = svc.info(b)
    to = User.objects.filter(pk=data.to_user_id, is_active=True).first() if data.to_user_id else None
    if to is not None and not to.has_perm_code("assets.view"):
        raise HttpError(400, f"{_uname(to)} lavozimida «Investitsiya va aktivlar» ruxsati yo'q — avval «Xodimlar va kirish»da "
                             "unga filial menejeri lavozimini bering (direktor o'z filiali aktivlarini ko'rishi kerak).")
    if data.kind == CountKind.INVENTORY:
        to = to or bi.director
        if to is None:
            raise HttpError(400, "Filialda mas'ul direktor yo'q — avval «Direktorga topshirish» dalolatnomasini oching.")
        frm = None
    else:
        if to is None:
            raise HttpError(400, "Kim qabul qilishini (yangi direktorni) tanlang.")
        if data.kind == CountKind.TAKEOVER:
            frm = bi.director
            if frm is None:
                raise HttpError(400, "Filialda hozir direktor yo'q — «Direktorga topshirish»ni tanlang.")
            if frm.pk == to.pk:
                raise HttpError(400, "Yangi direktor hozirgisi bilan bir xil.")
        else:
            frm = None
            if bi.director_id:
                raise HttpError(400, f"Filialda direktor bor ({_uname(bi.director)}) — direktor almashsa «Qayta qabul»ni tanlang.")
    c = svc.start_count(b, data.kind, request.auth, to_user=to, from_user=frm, day=data.date, note=data.note.strip())
    record(request, "create", c, after={"kind": c.kind, "number": c.number})
    return _count_out(request, c)


def _count(request, cid: int) -> Count:
    """Dalolatnoma: tomonlar (topshiruvchi, qabul qiluvchi) — har doim; boshqalar — assets.view va o'z filiali bo'lsa."""
    require_module(request, "assets")
    c = get_or_404(Count.objects.select_related("branch", "from_user", "to_user", "created_by"), pk=cid)
    if request.auth.pk not in svc.parties(c):
        require_perm(request, "assets.view")
        _branch_ok(request, c.branch_id)
    return c


def _count_out(request, c: Count) -> dict:
    me = request.auth
    s = svc.signers(c)
    parties = {u.pk for u in (s["from"], s["to"]) if u}
    edit = c.status == CountStatus.COUNTING and (_can(request, "assets.count") or me.pk in parties)
    items = [{"id": i.pk, "asset_id": i.asset_id, "inv_no": i.inv_no, "name": i.name, "category": i.category or "Toifasiz", "location": i.location,
              "unit_value": i.unit_value, "expected": i.expected_qty, "found": i.found_qty, "broken": i.broken_qty, "note": i.note, "extra": i.is_extra,
              "photo": i.photo.url if i.photo else None, "checked_by": _uname(i.checked_by)} for i in c.items.select_related("checked_by")]
    return {**_count_row(c, me), "note": c.note, "items_list": items, "totals": c.totals, "can_edit": edit,
            "can_manage": _can(request, "assets.manage") and c.status in (CountStatus.COUNTING, CountStatus.REVIEW),
            "from_sign_name": c.from_sign_name, "from_signed_at": _d(c.from_signed_at), "to_sign_name": c.to_sign_name, "to_signed_at": _d(c.to_signed_at),
            "from_needed": s["from"] is not None, "from_absent": c.from_absent, "sign_hash": c.sign_hash, "created_by": _uname(c.created_by),
            "hash_ok": (svc.fingerprint(c) == c.sign_hash) if c.sign_hash else None,
            "can_absent": (_can(request, "assets.manage") and c.status == CountStatus.REVIEW and c.kind == CountKind.TAKEOVER
                           and not c.from_signed_at and me.pk not in parties),
            "restaurant": request.tenant.name, "branch_address": c.branch.address,
            "losses": [_loss_out(x) for x in c.losses.select_related("responsible", "count", "branch")]}


@router.get("/counts/{int:cid}", auth=auth)
def count_get(request, cid: int):
    return _count_out(request, _count(request, cid))


def _editable(request, c: Count):
    s = svc.signers(c)
    if c.status != CountStatus.COUNTING:
        raise HttpError(400, "Dalolatnoma sanash bosqichida emas — o'zgartirish uchun avval «Qayta sanash»ni bosing.")
    if not (_can(request, "assets.count") or request.auth.pk in {u.pk for u in (s["from"], s["to"]) if u}):
        raise HttpError(403, "Siz bu dalolatnomada sanay olmaysiz.")


@router.patch("/counts/items/{int:iid}", auth=auth)
def count_item(request, iid: int, data: ItemPatch):
    i = get_or_404(CountItem.objects.select_related("count", "count__branch"), pk=iid)
    c = _count(request, i.count_id)
    _editable(request, c)
    if data.clear:
        i.found_qty, i.broken_qty, i.checked_by, i.checked_at = None, 0, None, None
    else:
        if data.found_qty is not None:
            if data.found_qty < 0 or data.found_qty > 100000:
                raise HttpError(400, "Sonni to'g'ri yozing.")
            i.found_qty = data.found_qty
        if data.broken_qty is not None:
            i.broken_qty = max(0, data.broken_qty)
        if i.found_qty is None:
            i.found_qty = i.expected_qty
        if i.broken_qty > (i.found_qty or 0):
            raise HttpError(400, "Singanlar soni topilganlardan ko'p bo'lmaydi.")
        if data.note is not None:
            i.note = data.note.strip()[:300]
        i.checked_by, i.checked_at = request.auth, timezone.now()
    i.save()
    return {"item": {"id": i.pk, "found": i.found_qty, "broken": i.broken_qty, "note": i.note}, "totals": svc.recount(c)}


@router.post("/counts/items/{int:iid}/photo", auth=auth)
def count_item_photo(request, iid: int, file: UploadedFile = File(...)):
    i = get_or_404(CountItem, pk=iid)
    c = _count(request, i.count_id)
    _editable(request, c)
    _file(file, IMAGE_EXT, 15)
    i.photo = file
    i.save(update_fields=["photo"])
    return {"photo": i.photo.url}


@router.post("/counts/{int:cid}/extra", auth=auth)
def count_extra(request, cid: int, data: ExtraIn):
    """Ro'yxatda yo'q, lekin joyida topilgan buyum — imzodan keyin aktivlar ro'yxatiga qo'shiladi."""
    c = _count(request, cid)
    _editable(request, c)
    if not data.name.strip() or data.qty <= 0:
        raise HttpError(400, "Nomi va sonini yozing.")
    cat = AssetCategory.objects.filter(pk=data.category_id).first() if data.category_id else None
    i = CountItem.objects.create(count=c, name=data.name.strip()[:160], category=cat.name if cat else "", category_id_snap=cat.pk if cat else None,
                                 location=data.location.strip()[:60], unit_value=max(0, data.unit_value), expected_qty=0, found_qty=data.qty,
                                 is_extra=True, note=data.note.strip()[:300], checked_by=request.auth, checked_at=timezone.now())
    svc.recount(c)
    return {"id": i.pk}


@router.delete("/counts/items/{int:iid}", auth=auth)
def count_extra_delete(request, iid: int):
    i = get_or_404(CountItem, pk=iid)
    c = _count(request, i.count_id)
    _editable(request, c)
    if not i.is_extra:
        raise HttpError(400, "Ro'yxatdagi aktivni o'chirib bo'lmaydi — topilmagan bo'lsa sonini 0 qiling.")
    i.delete()
    svc.recount(c)
    return {"ok": True}


@router.post("/counts/{int:cid}/fill", auth=auth)
def count_fill(request, cid: int):
    """Sanalmagan qolgan hamma bandlarni «hammasi joyida» deb belgilash (sanab chiqilgandan keyin tez yakunlash uchun)."""
    c = _count(request, cid)
    _editable(request, c)
    n = 0
    for i in c.items.filter(found_qty__isnull=True):
        i.found_qty, i.checked_by, i.checked_at = i.expected_qty, request.auth, timezone.now()
        i.save(update_fields=["found_qty", "checked_by", "checked_at"])
        n += 1
    return {"filled": n, "totals": svc.recount(c)}


@router.post("/counts/{int:cid}/ready", auth=auth)
def count_ready(request, cid: int):
    c = _count(request, cid)
    _editable(request, c)
    left = c.items.filter(found_qty__isnull=True).count()
    if left:
        raise HttpError(400, f"{left} ta band hali sanalmagan.")
    svc.recount(c)
    c.status = CountStatus.REVIEW
    c.save(update_fields=["status", "updated_at"])
    s = svc.signers(c)
    svc.notify_users(request.tenant, [u for u in (s["from"], s["to"]) if u and u.pk != request.auth.pk],
                     f"✍️ <b>Dalolatnoma №{c.number} imzoga tayyor</b>\n{CountKind(c.kind).label} · {c.branch.name}\n"
                     "Natijani tekshirib, o'z nomingizdan imzolang: Panel → Investitsiya va aktivlar → Dalolatnomalar")
    return _count_out(request, c)


@router.post("/counts/{int:cid}/reopen", auth=auth)
def count_reopen(request, cid: int):
    """Imzoga tayyor dalolatnomani qayta sanashga qaytarish — qo'yilgan imzolar bekor bo'ladi."""
    c = _count(request, cid)
    s = svc.signers(c)
    if c.status != CountStatus.REVIEW:
        raise HttpError(400, "Faqat imzoga tayyor dalolatnoma qayta ochiladi.")
    if not (_can(request, "assets.manage") or request.auth.pk in {u.pk for u in (s["from"], s["to"]) if u}):
        raise HttpError(403, "Ruxsat yo'q.")
    c.status, c.from_sign_name, c.from_signed_at, c.to_sign_name, c.to_signed_at, c.from_absent = CountStatus.COUNTING, "", None, "", None, ""
    c.save()
    return _count_out(request, c)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower().replace("ʻ", "'").replace("‘", "'").replace("’", "'").replace("`", "'"))


@router.post("/counts/{int:cid}/sign", auth=auth)
def count_sign(request, cid: int, data: SignIn):
    """Elektron imzo: tomon o'zi kiradi, to'liq ismini yozadi va «Tasdiqlayman» belgisini qo'yadi.
    Vaqt, ism va natija izi (sha256) saqlanadi — imzodan keyin dalolatnoma o'zgarmaydi."""
    c = _count(request, cid)
    if c.status != CountStatus.REVIEW:
        raise HttpError(400, "Dalolatnoma hali imzoga tayyor emas." if c.status == CountStatus.COUNTING else "Dalolatnoma allaqachon yakunlangan.")
    side = _my_side(c, request.auth)
    if side is None:
        raise HttpError(403, "Bu dalolatnomani faqat topshiruvchi va qabul qiluvchi o'z nomidan imzolaydi.")
    if not data.agree:
        raise HttpError(400, "«Natija bilan tanishdim va tasdiqlayman» belgisini qo'ying.")
    me = request.auth
    expected = me.full_name or me.phone
    if _norm(data.name) != _norm(expected):
        raise HttpError(400, f"Imzo uchun to'liq ismingizni profildagidek yozing: {expected}")
    with transaction.atomic():
        svc.sign(c, me, side, expected)
    c.refresh_from_db()
    record(request, "sign", c, after={"side": side, "status": c.status})
    _signed_notice(request, c)
    return _count_out(request, c)


class AbsentIn(Schema):
    reason: str


@router.post("/counts/{int:cid}/sign-absent", auth=auth)
def count_sign_absent(request, cid: int, data: AbsentIn):
    """Eski direktor imzolay olmasa (ishdan ketgan, aloqada yo'q) — rahbar sababini yozib tasdiqlaydi; dalolatnomada aniq ko'rinadi."""
    _guard(request, "assets.manage")
    c = _count(request, cid)
    if c.status != CountStatus.REVIEW:
        raise HttpError(400, "Dalolatnoma imzo bosqichida emas.")
    if c.kind != CountKind.TAKEOVER or c.from_signed_at:
        raise HttpError(400, "Bu faqat qayta qabulda, eski direktor hali imzolamagan bo'lsa ishlatiladi.")
    if request.auth.pk in svc.parties(c):
        raise HttpError(400, "Dalolatnoma tomoni o'zi imzolaydi.")
    if len(data.reason.strip()) < 5:
        raise HttpError(400, "Nega imzolay olmasligini yozing (masalan: ishdan ketgan, aloqaga chiqmayapti).")
    with transaction.atomic():
        svc.mark_absent(c, request.auth, data.reason)
    c.refresh_from_db()
    record(request, "sign", c, after={"side": "from", "absent": c.from_absent, "status": c.status})
    _signed_notice(request, c)
    return _count_out(request, c)


def _signed_notice(request, c: Count) -> None:
    if c.status != CountStatus.SIGNED:
        return
    t = c.totals or {}

    def m(v):
        return f"{int(v or 0):,}".replace(",", " ")
    text = (f"📋 <b>Dalolatnoma №{c.number} imzolandi</b>\n{CountKind(c.kind).label} · {c.branch.name}\n"
            + (f"Topshirdi: {_uname(c.from_user)}{' (imzolamadi)' if c.from_absent else ''}\n" if c.from_user_id else "")
            + (f"Qabul qildi: {_uname(c.to_user)}\n" if c.to_user_id else "")
            + f"Aktivlar: {t.get('found', 0)} dona, {m(t.get('value'))} so'm"
            + (f"\n⚠️ Kamomad: {t.get('missing_qty', 0)} dona — {m(t.get('missing_amount'))} so'm" if t.get("missing_qty") else "")
            + (f"\n🔧 Shikast: {t.get('broken_qty', 0)} dona — {m(t.get('broken_amount'))} so'm" if t.get("broken_qty") else "")
            + (f"\n➕ Ortiqcha topildi: {t.get('extra_qty', 0)} dona" if t.get("extra_qty") else ""))
    svc.notify_owners(request.tenant, text)


@router.post("/counts/{int:cid}/cancel", auth=auth)
def count_cancel(request, cid: int):
    _guard(request, "assets.manage")
    c = _count(request, cid)
    if c.status == CountStatus.SIGNED:
        raise HttpError(400, "Imzolangan dalolatnomani bekor qilib bo'lmaydi.")
    c.status = CountStatus.CANCELLED
    c.save(update_fields=["status", "updated_at"])
    record(request, "cancel", c)
    return {"ok": True}


# ------------------------------------------------------------------ QR yorliqlar
@router.get("/labels", auth=auth)
def labels(request, branch_id: Optional[int] = None, ids: str = "", category_id: Optional[int] = None):
    _guard(request)
    qs = _in(svc.live_assets(), _ids(request, branch_id)).filter(status__in=svc.ACTIVE).select_related("branch", "category")
    pick = [int(x) for x in ids.split(",") if x.strip().isdigit()]
    if pick:
        qs = qs.filter(pk__in=pick)
    if category_id:
        qs = qs.filter(category_id=category_id)
    return [{"id": a.pk, "inv_no": a.inv_no, "name": a.name, "branch": a.branch.name if a.branch_id else "", "qty": a.qty,
             "category": a.category.name if a.category_id else "", "svg": svc.qr_svg(_qr_url(request, a), scale=4)} for a in qs[:400]]


# ------------------------------------------------------------------ Excel
COLS = ["Nomi", "Toifa", "Soni", "Narxi (bittasi, so'm)", "Sotib olingan sana", "Joyi", "Yetkazib beruvchi", "Seriya raqami", "Inventar raqami"]


def _xlsx(rows: list[list], header: list[str], title: str) -> HttpResponse:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append(r)
    for k, col in enumerate(ws.columns, 1):
        ws.column_dimensions[col[0].column_letter].width = min(48, max(10, max(len(str(c.value or "")) for c in col) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{title}.xlsx"'
    return resp


@router.get("/export.xlsx", auth=auth)
def export(request, branch_id: Optional[int] = None):
    """Aktivlar reestri: boshlang'ich qiymat, eskirish, balans qiymati, mas'ul."""
    _guard(request)
    today = timezone.localdate()
    rows = []
    for a in _in(svc.live_assets(), _ids(request, branch_id)).select_related("category", "branch", "responsible"):
        bv = svc.book_value(a, today)
        rows.append([a.inv_no, a.name, a.category.name if a.category_id else "", a.branch.name if a.branch_id else "", a.location, a.qty, a.unit_cost,
                     a.unit_cost * a.qty, a.unit_cost * a.qty - bv, bv, a.purchase_date, STATUS.get(a.status), COND.get(a.condition),
                     _uname(a.responsible) or "", a.supplier, a.serial_no])
    head = ["Inventar raqami", "Nomi", "Toifa", "Filial", "Joyi", "Soni", "Narxi (bittasi)", "Boshlang'ich qiymat", "Eskirish", "Balans qiymati",
            "Sotib olingan", "Holati", "Ahvoli", "Mas'ul", "Yetkazib beruvchi", "Seriya"]
    return _xlsx(rows, head, f"Aktivlar reestri {today:%d.%m.%Y}")


@router.get("/import-template.xlsx", auth=auth)
def import_template(request):
    _guard(request, "assets.manage")
    cat = AssetCategory.objects.filter(is_active=True).first()
    return _xlsx([["Konvektomat 10 GN", cat.name if cat else "Oshxona uskunalari", 1, 105000000, "15.09.2026", "Oshxona", "Texno Servis", "SN-123", ""],
                  ["Stul (yog'och)", "Mebel (stol, stul, divan)", 48, 450000, "15.09.2026", "Zal", "", "", ""]], COLS, "Aktivlar shablon")


def _cell_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date_cls):
        return v
    s = str(v or "").strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


@router.post("/import", auth=auth)
def import_xlsx(request, branch_id: int = Form(...), file: UploadedFile = File(...)):
    """Excel'dan aktivlar: ustunlar shablondagidek. Toifa nomi topilmasa — «Boshqa aktivlar». Xato qatorlar o'tkazib yuboriladi."""
    _guard(request, "assets.manage")
    _branch_ok(request, branch_id)
    if _ext(file) != "xlsx":
        raise HttpError(400, "Excel (.xlsx) fayl yuklang — shablonni yuklab olib to'ldiring.")
    from openpyxl import load_workbook
    try:
        ws = load_workbook(io.BytesIO(file.read()), read_only=True, data_only=True).active
    except Exception:
        raise HttpError(400, "Faylni o'qib bo'lmadi.") from None
    cats = {c.name.lower(): c for c in svc.ensure_categories()}
    other = next((c for c in cats.values() if c.code == "BOS"), None)
    bi = BranchInfo.objects.filter(branch_id=branch_id).first()
    made, errors = 0, []
    with transaction.atomic():
        for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if n > 3001:
                break
            row = list(row) + [None] * 9
            name = str(row[0] or "").strip()
            if not name:
                continue
            try:
                qty, cost = int(float(row[2] or 1)), int(float(str(row[3] or 0).replace(" ", "").replace(",", ".")))
            except ValueError:
                errors.append(f"{n}-qator: son yoki narx noto'g'ri")
                continue
            cat = cats.get(str(row[1] or "").strip().lower()) or other
            inv = re.sub(r"\s+", "", str(row[8] or "").upper())[:30]
            if inv and Asset.objects.filter(inv_no__iexact=inv).exists():
                errors.append(f"{n}-qator: «{inv}» inventar raqami band")
                continue
            Asset.objects.create(branch_id=branch_id, category=cat, name=name[:160], inv_no=inv or svc.next_inv_no(cat), qty=max(0, qty), unit_cost=max(0, cost),
                                 purchase_date=_cell_date(row[4]), location=str(row[5] or "")[:60], supplier=str(row[6] or "")[:120],
                                 serial_no=str(row[7] or "")[:80], responsible=bi.director if bi else None, created_by=request.auth)
            made += 1
    record(request, "import", model="Asset", after={"created": made, "errors": len(errors)})
    return {"created": made, "errors": errors[:30]}


# ------------------------------------------------------------------ hisobot
@router.get("/report", auth=auth)
def report(request, branch_id: Optional[int] = None):
    """Filiallar va toifalar bo'yicha: investitsiya, boshlang'ich va balans qiymati, eskirish, ta'mir xarajati, yo'qotishlar; direktorlar tarixi."""
    _guard(request)
    ids = _ids(request, branch_id)
    today = timezone.localdate()
    bs = [b for b in svc.branches(request.auth) if ids is None or b.pk in ids]
    rows = []
    for b in bs:
        live = list(svc.live_assets(b.pk).filter(status__in=svc.ACTIVE).select_related("category"))
        cost = sum(a.unit_cost * a.qty for a in live)
        bv = sum(svc.book_value(a, today) for a in live)
        rep = Repair.objects.filter(asset__branch=b).aggregate(s=Sum("cost"))["s"] or 0
        ls = Loss.objects.filter(branch=b)
        rows.append({"id": b.pk, "name": b.name, "investment": svc.investment([b.pk])["total"], "cost": cost, "book_value": bv, "depreciation": cost - bv,
                     "repairs": rep, "losses_open": ls.filter(status=LossStatus.OPEN).aggregate(s=Sum("amount"))["s"] or 0,
                     "losses_total": ls.aggregate(s=Sum("amount"))["s"] or 0, "history": svc.director_history(b.pk)})
    cats = []
    for c in AssetCategory.objects.filter(is_active=True):
        live = list(_in(svc.live_assets().filter(category=c, status__in=svc.ACTIVE), ids).select_related("category"))
        if not live:
            continue
        cost = sum(a.unit_cost * a.qty for a in live)
        bv = sum(svc.book_value(a, today) for a in live)
        cats.append({"id": c.pk, "name": c.name, "icon": c.icon, "life_months": c.life_months, "qty": sum(a.qty for a in live), "cost": cost,
                     "book_value": bv, "depreciation": cost - bv, "monthly": round(sum(a.unit_cost * a.qty / c.life_months for a in live)) if c.life_months else 0})
    return {"branches": rows, "categories": cats, "total": {k: sum(r[k] for r in rows) for k in ("investment", "cost", "book_value", "depreciation", "repairs", "losses_open", "losses_total")}}
