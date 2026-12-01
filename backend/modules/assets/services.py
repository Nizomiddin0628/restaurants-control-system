"""
Aktivlar mantig'i: balans qiymati (amortizatsiya), inventar raqami, investitsiya yig'indisi,
dalolatnoma (sanash → kamomad va shikast → ikki tomon imzosi → aktivlar va mas'ul yangilanadi).
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter, defaultdict
from datetime import date as date_cls

from django.db import models, transaction
from django.db.models import Max
from django.utils import timezone

from core.models import Branch, User

from .models import (
    Asset,
    AssetCategory,
    AssetStatus,
    BranchInfo,
    Condition,
    Count,
    CountItem,
    CountKind,
    CountStatus,
    Expense,
    Loss,
    LossReason,
    Repair,
    RepairStatus,
)

log = logging.getLogger(__name__)

# Tayyor toifalar: nomi, kodi, belgisi, foydali muddat (oy)
CATEGORIES = [
    ("Oshxona uskunalari", "OSH", "🍳", 84),
    ("Mebel (stol, stul, divan)", "MEB", "🪑", 60),
    ("Interyer va jihozlar", "INT", "💡", 120),
    ("Kassa va IT", "IT", "💻", 36),
    ("Idish-tovoq va anjomlar", "IDI", "🍽️", 24),
    ("Sanitariya va tozalik", "SAN", "🧴", 36),
    ("Boshqa aktivlar", "BOS", "📦", 60),
]
ACTIVE = [AssetStatus.IN_USE, AssetStatus.REPAIR, AssetStatus.STORED]       # sanashga kiradigan holatlar


def ensure_categories() -> list[AssetCategory]:
    if not AssetCategory.objects.exists():
        AssetCategory.objects.bulk_create([AssetCategory(name=n, code=c, icon=i, life_months=m, sort_order=k)
                                           for k, (n, c, i, m) in enumerate(CATEGORIES)])
    return list(AssetCategory.objects.filter(is_active=True))


def branches(user: User | None = None) -> list[Branch]:
    qs = Branch.objects.filter(deleted_at__isnull=True).order_by("id")
    if user is not None:
        scope = user.branch_scope()
        if scope is not None:
            qs = qs.filter(pk__in=scope)
    return list(qs)


def info(branch: Branch) -> BranchInfo:
    return BranchInfo.objects.get_or_create(branch=branch)[0]


# ------------------------------------------------------------------ qiymat
def months_between(a: date_cls, b: date_cls) -> int:
    return max(0, (b.year - a.year) * 12 + (b.month - a.month) - (1 if b.day < a.day else 0))


def unit_value(a: Asset, on: date_cls | None = None) -> int:
    """Bittasining balans qiymati: chiziqli amortizatsiya — foydali muddat davomida teng kamayadi."""
    life = a.category.life_months if a.category_id else 60
    if not life or not a.purchase_date:
        return a.unit_cost
    m = months_between(a.purchase_date, on or timezone.localdate())
    return round(a.unit_cost * max(0.0, 1 - m / life))


def book_value(a: Asset, on: date_cls | None = None) -> int:
    return unit_value(a, on) * a.qty


def next_inv_no(cat: AssetCategory | None) -> str:
    code = (cat.code if cat else "AKT").upper()
    n = 0
    for inv in Asset.objects.filter(inv_no__startswith=f"{code}-").values_list("inv_no", flat=True):
        try:
            n = max(n, int(inv.rsplit("-", 1)[1]))
        except ValueError:
            continue
    return f"{code}-{n + 1:04d}"


def repair_qty(assets) -> int:
    """Hozir ta'mirdagi donalar: ochiq arizalar soni (bitta dona — bitta ariza), yozuvdagi sondan oshmaydi."""
    n = Counter(Repair.objects.filter(status=RepairStatus.OPEN, asset_id__in=[a.pk for a in assets]).values_list("asset_id", flat=True))
    return sum(min(max(a.qty, 1), n[a.pk]) for a in assets if n.get(a.pk))


def live_assets(branch_id: int | None = None):
    qs = Asset.objects.filter(is_active=True)
    return qs.filter(branch_id=branch_id) if branch_id else qs


def investment(branch_ids: list[int] | None) -> dict:
    """Investitsiya tuzilmasi: aktivlarga ketgan pul (toifalar bo'yicha; keyin yo'qolgan donalar ham — pul sarflangan)
    + aktiv bo'lmagan ochilish xarajatlari (ta'mir ishlari, loyiha, ruxsatnomalar…)."""
    from .models import ExpenseKind
    assets = Asset.objects.filter(is_active=True).select_related("category")
    exps = Expense.objects.all()
    if branch_ids is not None:
        assets, exps = assets.filter(branch_id__in=branch_ids), exps.filter(branch_id__in=branch_ids)
    groups: dict = defaultdict(int)
    icons: dict = {}
    for a in assets:
        key = a.category.name if a.category_id else "Toifasiz"
        groups[key] += a.unit_cost * a.qty
        icons[key] = a.category.icon if a.category_id else "📦"
    for cat, qty, cost in Loss.objects.filter(asset__in=assets, reason__in=[LossReason.MISSING, LossReason.STOLEN]).values_list(
            "asset__category__name", "qty", "asset__unit_cost"):
        groups[cat or "Toifasiz"] += qty * (cost or 0)
    labels = dict(ExpenseKind.choices)
    other: dict = defaultdict(int)
    for kind, amount in exps.values_list("kind", "amount"):
        other[labels.get(kind, kind)] += amount
    rows = [{"name": k, "icon": icons.get(k, "📦"), "amount": v, "kind": "asset"} for k, v in sorted(groups.items(), key=lambda x: -x[1])]
    rows += [{"name": k, "icon": "🧾", "amount": v, "kind": "expense"} for k, v in sorted(other.items(), key=lambda x: -x[1])]
    return {"total": sum(r["amount"] for r in rows), "assets": sum(groups.values()), "expenses": sum(other.values()), "rows": rows}


# ------------------------------------------------------------------ dalolatnoma
def next_number() -> int:
    return (Count.objects.aggregate(m=Max("number"))["m"] or 0) + 1


@transaction.atomic
def start_count(branch: Branch, kind: str, by: User, to_user: User | None = None, from_user: User | None = None, day=None, note: str = "") -> Count:
    """Ro'yxat — filialning hozirgi aktivlari (yo'qolgan va hisobdan chiqarilganlardan tashqari)."""
    c = Count.objects.create(number=next_number(), branch=branch, kind=kind, date=day or timezone.localdate(), from_user=from_user,
                             to_user=to_user, created_by=by, note=note)
    on = c.date
    CountItem.objects.bulk_create([
        CountItem(count=c, asset=a, inv_no=a.inv_no, name=a.name, category=a.category.name if a.category_id else "",
                  category_id_snap=a.category_id, location=a.location, unit_value=unit_value(a, on), unit_cost=a.unit_cost, expected_qty=a.qty)
        for a in live_assets(branch.pk).filter(status__in=ACTIVE).select_related("category")])
    recount(c)
    return c


def recount(c: Count) -> dict:
    t = {"items": 0, "counted": 0, "expected": 0, "found": 0, "missing_qty": 0, "missing_amount": 0, "broken_qty": 0, "broken_amount": 0,
         "extra_qty": 0, "extra_amount": 0, "value": 0}
    for i in c.items.all():
        t["items"] += 1
        t["expected"] += i.expected_qty
        t["value"] += i.unit_value * i.expected_qty
        if i.found_qty is None:
            continue
        t["counted"] += 1
        t["found"] += i.found_qty
        if i.is_extra:
            t["extra_qty"] += i.found_qty
            t["extra_amount"] += i.found_qty * i.unit_value
            continue
        miss = max(0, i.expected_qty - i.found_qty)
        t["missing_qty"] += miss
        t["missing_amount"] += miss * (i.unit_cost or i.unit_value)          # kamomad — o'rnini qoplash (xarid) narxida
        t["broken_qty"] += i.broken_qty
        t["broken_amount"] += i.broken_qty * i.unit_value
    c.totals = t
    c.save(update_fields=["totals", "updated_at"])
    return t


def signers(c: Count) -> dict:
    """Kim imzolaydi: topshiruvchi (eski direktor; birinchi topshirishda — dalolatnomani ochgan rahbar) va qabul qiluvchi.
    Inventarizatsiyada: joriy direktor (qabul qiluvchi o'rnida) va sanashni ochgan rahbar."""
    giver = c.from_user or c.created_by
    return {"from": giver, "to": c.to_user}


def fingerprint(c: Count) -> str:
    rows = [[i.inv_no, i.name, i.expected_qty, i.found_qty, i.broken_qty, i.unit_value, i.unit_cost] for i in c.items.order_by("id")]
    body = json.dumps({"n": c.number, "b": c.branch_id, "k": c.kind, "rows": rows, "from": c.from_sign_name, "to": c.to_sign_name, "abs": c.from_absent,
                       "ft": c.from_signed_at.isoformat() if c.from_signed_at else "", "tt": c.to_signed_at.isoformat() if c.to_signed_at else ""},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


@transaction.atomic
def apply_signed(c: Count) -> dict:
    """Ikkala imzodan keyin: kamomad va shikast — yo'qotishlar ro'yxatiga, aktivlar soni/holati yangilanadi,
    topilgan yangi aktivlar ro'yxatga qo'shiladi, mas'ul direktor almashadi."""
    out = {"losses": 0, "new_assets": 0}
    giver = c.from_user if c.kind == CountKind.TAKEOVER else (c.to_user if c.kind == CountKind.INVENTORY else None)
    for i in c.items.select_related("asset", "asset__category"):
        a = i.asset
        if i.is_extra:
            cat = AssetCategory.objects.filter(pk=i.category_id_snap).first()
            Asset.objects.create(branch=c.branch, category=cat, name=i.name, inv_no=next_inv_no(cat), qty=i.found_qty or 0, unit_cost=i.unit_value,
                                 location=i.location, note=f"Dalolatnoma №{c.number} da topildi", responsible=c.to_user, created_by=c.created_by,
                                 purchase_date=c.date)
            out["new_assets"] += 1
            continue
        if a is None or i.found_qty is None:
            continue
        miss = max(0, i.expected_qty - i.found_qty)
        if miss:
            Loss.objects.create(branch=c.branch, asset=a, count=c, name=a.name, inv_no=a.inv_no, qty=miss, amount=miss * (i.unit_cost or i.unit_value),
                                reason=LossReason.MISSING, responsible=giver, date=c.date, note=i.note)
            a.qty = max(0, a.qty - miss)
            if a.qty == 0:                     # hammasi topilmadi — yozuv tarixda qoladi, nechtasi yo'qolgani «Yo'qotishlar»da
                a.status = AssetStatus.LOST
            out["losses"] += 1
        if i.broken_qty:
            Loss.objects.create(branch=c.branch, asset=a, count=c, name=a.name, inv_no=a.inv_no, qty=i.broken_qty, amount=i.broken_qty * i.unit_value,
                                reason=LossReason.DAMAGED, responsible=giver, date=c.date, note=i.note)
            a.condition = Condition.BROKEN
            out["losses"] += 1
        if c.kind != CountKind.INVENTORY and c.to_user_id:
            a.responsible = c.to_user
        a.save()
    if c.kind in (CountKind.HANDOVER, CountKind.TAKEOVER) and c.to_user_id:
        bi = info(c.branch)
        bi.director, bi.director_since = c.to_user, c.date
        bi.save()
        live_assets(c.branch_id).exclude(status__in=[AssetStatus.LOST, AssetStatus.WRITTEN_OFF]).update(responsible=c.to_user)
    return out


def my_side(c: Count, user: User) -> str | None:
    """Shu foydalanuvchi qaysi tomondan imzolashi kerak (hali imzolamagan bo'lsa); tomon bo'lmasa — None."""
    s = signers(c)
    if s["to"] and s["to"].pk == user.pk and not c.to_signed_at:
        return "to"
    if s["from"] and s["from"].pk == user.pk and not c.from_signed_at:
        return "from"
    return None


def parties(c: Count) -> set:
    return {u.pk for u in signers(c).values() if u}


def notify_users(tenant, users, text: str) -> int:
    """Telegram'ga ulangan xodimlarga xabar (dalolatnoma imzoga tayyor va h.k.)."""
    sent = 0
    try:
        from integrations.telegram import send_message
        for u in users:
            if u and u.telegram_id:
                sent += bool(send_message(u.telegram_id, text))
    except Exception:  # xabar ketmasa ham ish to'xtamasin
        log.exception("aktivlar: xodimga xabar yuborilmadi")
    return sent


def waiting_sign(user: User) -> list[Count]:
    """Imzoga tayyor va shu foydalanuvchi imzosini kutayotgan dalolatnomalar."""
    qs = Count.objects.filter(status=CountStatus.REVIEW).filter(models.Q(from_user=user) | models.Q(to_user=user) | models.Q(created_by=user))
    return [c for c in qs.select_related("branch", "from_user", "to_user", "created_by") if my_side(c, user)]


def sign(c: Count, user: User, side: str, name: str) -> Count:
    now = timezone.now()
    if side == "from":
        c.from_sign_name, c.from_signed_at = name, now
    else:
        c.to_sign_name, c.to_signed_at = name, now
    c.save()
    return _maybe_finish(c)


def mark_absent(c: Count, by: User, reason: str) -> Count:
    """Eski direktor imzolay olmasa (ishdan ketgan, aloqada yo'q): rahbar sababini yozib, uning o'rniga tasdiqlaydi.
    Dalolatnomada «imzolamadi» deb aniq ko'rinadi; kamomad baribir uning nomiga yoziladi."""
    c.from_absent = f"{reason.strip()[:240]} — tasdiqladi: {by.full_name or by.phone}"
    c.from_sign_name, c.from_signed_at = "", timezone.now()
    c.save()
    return _maybe_finish(c)


def _maybe_finish(c: Count) -> Count:
    s = signers(c)
    need_from = s["from"] is not None
    if c.to_signed_at and (c.from_signed_at or not need_from):
        c.status = CountStatus.SIGNED
        c.sign_hash = fingerprint(c)
        c.save()
        apply_signed(c)
    return c


def director_history(branch_id: int) -> list[dict]:
    rows = []
    for c in Count.objects.filter(branch_id=branch_id, status=CountStatus.SIGNED, kind__in=[CountKind.HANDOVER, CountKind.TAKEOVER]).order_by("date", "number").select_related("to_user", "from_user"):
        rows.append({"count_id": c.pk, "number": c.number, "date": c.date.isoformat(), "kind": c.kind,
                     "director": (c.to_user.full_name or c.to_user.phone) if c.to_user_id else "—",
                     "from": (c.from_user.full_name or c.from_user.phone) if c.from_user_id else None,
                     "missing": (c.totals or {}).get("missing_amount", 0), "broken": (c.totals or {}).get("broken_amount", 0)})
    for k, r in enumerate(rows):
        r["until"] = rows[k + 1]["date"] if k + 1 < len(rows) else None
    return rows


# ------------------------------------------------------------------ ta'mir
def open_repair(a: Asset, problem: str, by: User | None, vendor: str = "", day=None) -> Repair:
    """Bitta ariza — bitta dona. Yozuvda bir nechta dona bo'lsa (4 ta konditsioner), qolganlari ishlatilmoqda bo'lib qoladi —
    yozuv holati o'zgarmaydi, ta'mirdagi donalar soni ochiq arizalar bo'yicha hisoblanadi."""
    r = Repair.objects.create(asset=a, problem=problem, vendor=vendor, reported_by=by, opened_at=day or timezone.localdate())
    if a.status == AssetStatus.IN_USE and a.qty <= 1:
        a.status = AssetStatus.REPAIR
        a.save(update_fields=["status", "updated_at"])
    return r


def close_repair(r: Repair, cost: int = 0, note: str = "", day=None) -> Repair:
    r.status, r.cost, r.closed_at = RepairStatus.DONE, max(0, int(cost or 0)), day or timezone.localdate()
    if note:
        r.note = note
    r.save()
    a = r.asset
    if not a.repairs.filter(status=RepairStatus.OPEN).exclude(pk=r.pk).exists() and a.status in (AssetStatus.REPAIR, AssetStatus.IN_USE):
        a.status = AssetStatus.IN_USE
        if a.condition == Condition.BROKEN:
            a.condition = Condition.GOOD
        a.save(update_fields=["status", "condition", "updated_at"])
    return r


# ------------------------------------------------------------------ xabar
def notify_owners(tenant, text: str) -> int:
    conf = ((getattr(tenant, "settings", None) or {}).get("modules") or {}).get("assets") or {}
    if conf.get("notify_owner", True) is False:
        return 0
    sent = 0
    try:
        from integrations.telegram import send_message
        for u in User.objects.filter(is_active=True, telegram_id__isnull=False, memberships__is_active=True,
                                     memberships__role__code__in=["owner", "general_manager"]).distinct():
            sent += bool(send_message(u.telegram_id, text))
    except Exception:  # xabar ketmasa ham ish to'xtamasin
        log.exception("aktivlar: egasiga xabar yuborilmadi")
    return sent


# ------------------------------------------------------------------ QR
def qr_svg(text: str, scale: int = 4) -> str:
    import segno
    return segno.make_qr(text, error="m").svg_inline(scale=scale, border=1, dark="#0B1220", light="#FFFFFF")
