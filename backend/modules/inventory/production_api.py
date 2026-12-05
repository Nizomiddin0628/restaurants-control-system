"""v67: ishlab chiqarish API — /api/v1/inventory/production/...

Ruxsatlar: ko'rish — inventory.view; partiya rejalash, boshlash, tayyor deyish, hisobdan chiqarish — inventory.produce
(oshpaz, smena menejeri; filial menejerida inventory.*); yarim tayyor va uning tex-kartasi — inventory.recipe.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError

from core.audit import record
from core.auth import auth, require_module, require_perm
from core.models import Branch

from . import production as prod
from .models import BatchStatus, Ingredient, PrepRecipe, ProductionBatch, Unit

router = Router(tags=["production"])


def _guard(request, perm: str = "inventory.view"):
    require_module(request, "inventory")
    require_perm(request, perm)


def _can(request, perm: str) -> bool:
    return request.auth.has_perm_code(perm)


def _day(s: Optional[str]) -> date:
    try:
        return date.fromisoformat(s) if s else timezone.localdate()
    except ValueError as e:
        raise HttpError(400, "Sana noto'g'ri") from e


class I18n(Schema):
    uz: str = ""
    ru: str = ""
    en: str = ""


class CardLine(Schema):
    ingredient_id: int
    qty: float


class SemiIn(Schema):
    name: I18n
    unit: str = "kg"
    min_stock: float = 0
    output_qty: float = 1
    shelf_hours: int = 24
    prep_minutes: int = 30
    yield_norm: float = 95
    station: str = ""
    note: str = ""
    lines: list[CardLine] = []
    is_active: bool = True


class BatchIn(Schema):
    semi_id: int
    qty: float
    date: Optional[str] = None
    branch_id: Optional[int] = None
    note: str = ""


class ApplyIn(Schema):
    date: Optional[str] = None
    branch_id: Optional[int] = None
    items: list[dict]


class DoneIn(Schema):
    produced_qty: float
    note: str = ""


class ReasonIn(Schema):
    reason: str = ""


class WriteOffIn(Schema):
    semi_id: int
    qty: float
    reason: str = ""


def _semi_out(semi: Ingredient, with_card: bool = True) -> dict:
    prep = getattr(semi, "prep", None)
    out = {"id": semi.pk, "name": semi.name, "unit": semi.unit, "sub_unit": semi.sub_unit, "price": float(semi.price),
           "stock": float(semi.stock), "min_stock": float(semi.min_stock), "is_active": semi.is_active,
           "fresh": prod.freshness(semi), "used_in": prod.used_in(semi)}
    if with_card:
        out["card"] = {"output_qty": float(prep.output_qty), "shelf_hours": prep.shelf_hours, "prep_minutes": prep.prep_minutes,
                       "yield_norm": float(prep.yield_norm), "station": prep.station, "note": prep.note, "cost": float(prep.cost),
                       "batch_cost": float(prep.batch_cost()),
                       "lines": [{"ingredient_id": ln.ingredient_id, "name": ln.ingredient.name, "unit": ln.ingredient.unit,
                                  "sub_unit": ln.ingredient.sub_unit, "qty": float(ln.qty), "price": float(ln.ingredient.price),
                                  "cost": float(ln.cost), "is_semi": ln.ingredient.is_semi}
                                 for ln in prep.lines.select_related("ingredient")]} if prep else None
    return out


@router.get("/overview", auth=auth)
def overview(request, date: Optional[str] = None, branch_id: Optional[int] = None):
    """Bir sahifa uchun hammasi: kunlik reja, partiyalar, bugungi ko'rsatkichlar, ruxsatlar."""
    _guard(request)
    d = _day(date)
    return {"plan": prod.plan(d, request.tenant, branch_id), "batches": prod.batches_for(d), "kpis": prod.kpis(d),
            "can_produce": _can(request, "inventory.produce"), "can_edit": _can(request, "inventory.recipe"),
            "branches": [{"id": b.id, "name": b.name} for b in Branch.objects.filter(deleted_at__isnull=True, is_active=True)]}


@router.get("/semis", auth=auth)
def semis(request):
    _guard(request)
    qs = Ingredient.objects.filter(is_semi=True, deleted_at__isnull=True).select_related("prep").order_by("-is_active", "name__uz")
    return {"semis": [_semi_out(s) for s in qs], "can_edit": _can(request, "inventory.recipe"),
            "units": [{"code": u.value, "label": u.label} for u in Unit],
            "ingredients": [{"id": i.pk, "name": i.name, "unit": i.unit, "sub_unit": i.sub_unit, "price": float(i.price), "is_semi": i.is_semi}
                            for i in Ingredient.objects.filter(deleted_at__isnull=True, is_active=True).order_by("is_semi", "category", "id")]}


def _save_semi(request, semi: Ingredient | None, data: SemiIn) -> Ingredient:
    if not data.name.uz.strip():
        raise HttpError(400, "Nomini yozing (masalan: Qiyma)")
    if data.unit not in Unit.values:
        raise HttpError(400, "Birlik noto'g'ri")
    lines = [ln for ln in data.lines if ln.qty > 0]
    if not lines:
        raise HttpError(400, "Tex-kartaga kamida bitta xomashyo qo'shing")
    if semi is not None and any(ln.ingredient_id == semi.pk for ln in lines):
        raise HttpError(400, "Yarim tayyor o'zidan tayyorlanmaydi — tex-kartadan olib tashlang")
    ids = {ln.ingredient_id for ln in lines}
    if Ingredient.objects.filter(pk__in=ids, deleted_at__isnull=True).count() != len(ids):
        raise HttpError(400, "Tex-kartadagi xomashyo topilmadi")
    if data.output_qty <= 0:
        raise HttpError(400, "Bir partiyadan qancha chiqishini yozing")
    if semi is None:
        semi = Ingredient.objects.create(name=data.name.dict(), unit=data.unit, category="Yarim tayyor", is_semi=True,
                                         min_stock=data.min_stock, is_active=data.is_active)
    else:
        semi.name, semi.min_stock, semi.is_active = data.name.dict(), data.min_stock, data.is_active
        if semi.unit != data.unit and not semi.batches.exists():
            semi.unit = data.unit
        semi.save()
    prod.save_card(semi, output_qty=data.output_qty, lines=[ln.dict() for ln in lines], shelf_hours=data.shelf_hours,
                   prep_minutes=data.prep_minutes, yield_norm=data.yield_norm, station=data.station, note=data.note, tenant=request.tenant)
    return Ingredient.objects.select_related("prep").get(pk=semi.pk)


@router.post("/semis", auth=auth)
def semi_create(request, data: SemiIn):
    _guard(request, "inventory.recipe")
    s = _save_semi(request, None, data)
    record(request, "semi_create", s, after={"name": s.name.get("uz")})
    return _semi_out(s)


@router.put("/semis/{sid}", auth=auth)
def semi_update(request, sid: int, data: SemiIn):
    _guard(request, "inventory.recipe")
    s = _save_semi(request, get_object_or_404(Ingredient, pk=sid, is_semi=True, deleted_at__isnull=True), data)
    record(request, "semi_update", s, after={"name": s.name.get("uz")})
    return _semi_out(s)


@router.delete("/semis/{sid}", auth=auth)
def semi_delete(request, sid: int):
    _guard(request, "inventory.recipe")
    s = get_object_or_404(Ingredient, pk=sid, is_semi=True, deleted_at__isnull=True)
    used = prod.used_in(s)
    if used:
        raise HttpError(400, f"Bu yarim tayyor {len(used)} ta taom tex-kartasida bor — avval u yerdan olib tashlang")
    s.deleted_at, s.is_active = timezone.now(), False
    s.save(update_fields=["deleted_at", "is_active", "updated_at"])
    record(request, "semi_delete", s)
    return {"ok": True}


@router.post("/batches", auth=auth)
def batch_create(request, data: BatchIn):
    _guard(request, "inventory.produce")
    semi = get_object_or_404(Ingredient, pk=data.semi_id, is_semi=True, deleted_at__isnull=True)
    if not PrepRecipe.objects.filter(semi=semi).exists():
        raise HttpError(400, "Avval shu yarim tayyorning tex-kartasini kiriting")
    if data.qty <= 0:
        raise HttpError(400, "Miqdorni yozing")
    b = prod.create_batch(semi, data.qty, d=_day(data.date), branch=Branch.objects.filter(pk=data.branch_id).first() if data.branch_id else None,
                          actor=request.auth, note=data.note)
    return prod.batch_out(b)


@router.post("/plan/apply", auth=auth)
def plan_apply(request, data: ApplyIn):
    """Rejadagi «tayyorlash kerak» qatorlarini partiyaga aylantirish (bir bosishda)."""
    _guard(request, "inventory.produce")
    d = _day(data.date)
    br = Branch.objects.filter(pk=data.branch_id).first() if data.branch_id else None
    made = []
    for it in data.items[:50]:
        semi = Ingredient.objects.filter(pk=it.get("semi_id"), is_semi=True, deleted_at__isnull=True).first()
        qty = float(it.get("qty") or 0)
        if semi and qty > 0 and PrepRecipe.objects.filter(semi=semi).exists():
            made.append(prod.batch_out(prod.create_batch(semi, qty, d=d, branch=br, actor=request.auth)))
    return {"created": len(made), "batches": made}


def _batch(bid: int) -> ProductionBatch:
    return get_object_or_404(ProductionBatch.objects.select_related("semi", "semi__prep", "cook"), pk=bid)


@router.post("/batches/{bid}/start", auth=auth)
def batch_start(request, bid: int):
    _guard(request, "inventory.produce")
    b = _batch(bid)
    if b.status != BatchStatus.PLANNED:
        raise HttpError(400, "Partiya allaqachon boshlangan yoki yopilgan")
    return prod.batch_out(prod.start_batch(b, request.auth))


@router.post("/batches/{bid}/done", auth=auth)
def batch_done(request, bid: int, data: DoneIn):
    _guard(request, "inventory.produce")
    b = _batch(bid)
    if b.status not in (BatchStatus.PLANNED, BatchStatus.COOKING):
        raise HttpError(400, "Partiya allaqachon yopilgan")
    if data.produced_qty < 0 or data.produced_qty > float(b.planned_qty) * 1.5:
        raise HttpError(400, "Chiqqan miqdorni tekshiring — rejadagidan juda ko'p")
    prep = getattr(b.semi, "prep", None)
    y = (data.produced_qty / float(b.planned_qty) * 100) if b.planned_qty else 100
    if prep and y < float(prep.yield_norm) and len(data.note.strip()) < 3:
        raise HttpError(400, f"Chiqim normadan kam ({y:.0f}% < {float(prep.yield_norm):.0f}%) — sababini yozing")
    b = prod.finish_batch(b, data.produced_qty, user=request.auth, note=data.note, tenant=request.tenant)
    record(request, "batch_done", b, after={"semi": str(b.semi), "planned": float(b.planned_qty), "produced": float(b.produced_qty), "yield": b.yield_percent})
    return prod.batch_out(b)


@router.post("/batches/{bid}/cancel", auth=auth)
def batch_cancel(request, bid: int, data: ReasonIn):
    _guard(request, "inventory.produce")
    b = _batch(bid)
    if b.status not in (BatchStatus.PLANNED, BatchStatus.COOKING):
        raise HttpError(400, "Tayyor partiyani bekor qilib bo'lmaydi")
    return prod.batch_out(prod.cancel_batch(b, data.reason))


@router.post("/writeoff", auth=auth)
def writeoff(request, data: WriteOffIn):
    """Muddati o'tgan yoki buzilgan yarim tayyorni hisobdan chiqarish (chiqindi)."""
    _guard(request, "inventory.produce")
    semi = get_object_or_404(Ingredient, pk=data.semi_id, is_semi=True, deleted_at__isnull=True)
    m = prod.write_off(semi, data.qty, reason=data.reason, user=request.auth, tenant=request.tenant)
    if m is None:
        raise HttpError(400, "Hisobdan chiqaradigan qoldiq yo'q")
    record(request, "semi_writeoff", semi, after={"qty": float(-m.qty), "reason": data.reason})
    return {"ok": True, "qty": float(-m.qty), "stock": float(semi.stock)}


@router.get("/report", auth=auth)
def report(request, days: int = 30):
    _guard(request)
    return prod.report(max(1, min(days, 120)))
