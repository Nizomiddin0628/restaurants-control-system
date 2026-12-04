"""
«Hujjatlar xaritasi» — kompaniyaning 12 ta asosiy hujjati qayerda va qanchalik to'ldirilgan.

Har band uchun: nechta yozuv bor (count), holat (ok / part / empty) va qisqa izoh (label).
Boshqa modul jadvali bo'lmasa yoki modul o'chiq bo'lsa — band «bo'sh» ko'rinadi, sahifa yiqilmaydi.
"""
from __future__ import annotations

import logging

from .culture import DOC_MAP

log = logging.getLogger("training")


def _safe(fn) -> int:
    try:
        return int(fn() or 0)
    except Exception:  # boshqa modul jadvali yo'q yoki o'chiq
        log.debug("culture_map", exc_info=True)
        return 0


def _standards(topics: list[str] | None = None) -> int:
    from .models import KbSpace, Standard
    qs = Standard.objects.filter(is_active=True, is_draft=False).exclude(space__kind__in=[KbSpace.MARKETING, KbSpace.VALUES])
    if topics:
        qs = qs.filter(category__in=topics)
    return qs.count()


def _org() -> int:
    from modules.ops.models import Department
    return Department.objects.count()


def _positions() -> int:
    from modules.ops.models import PositionProfile
    return PositionProfile.objects.count()


def _control() -> int:
    from modules.tasks.models import AuditForm, ChecklistTemplate
    return ChecklistTemplate.objects.count() + AuditForm.objects.count()


def _courses() -> int:
    from .models import Course
    return Course.objects.filter(is_published=True).count()


def build(rules: dict) -> list[dict]:
    """rules — kb_payload(kind="values") natijasi (bo'limlar va hujjatlar shu yerdan sanaladi)."""
    from .models import CompanyCulture
    by_name = {sp["name"]: sp["id"] for sp in rules.get("spaces", [])}
    pub: dict[int, int] = {}
    for a in rules.get("articles", []):
        if not a.get("is_draft") and a.get("space_id"):
            pub[a["space_id"]] = pub.get(a["space_id"], 0) + 1
    out = []
    for d in DOC_MAP:
        src, route = d["src"], d["route"]
        if src == "culture":
            c = CompanyCulture.objects.first()
            n = len(c.values or []) if c else 0
            filled = bool(c and c.mission and c.vision and n)
            row = {"count": n, "tone": "ok" if filled else ("part" if c and (c.mission or n) else "empty"),
                   "label": f"{n} ta qadriyat" if n else "Yozilmagan"}
        elif src.startswith("space:"):
            sid = by_name.get(src[6:])
            n = pub.get(sid, 0) if sid else 0
            if sid:
                route = f"/values?tab=rules&space={sid}"
            row = {"count": n, "tone": "ok" if n >= 2 else ("part" if n else "empty"), "label": f"{n} ta hujjat" if n else "Hali yo'q"}
        elif src.startswith("standards"):
            topics = src.split(":", 1)[1].split("|") if ":" in src else None
            n = _safe(lambda t=topics: _standards(t))
            row = {"count": n, "tone": "ok" if n >= (3 if topics is None else 1) else ("part" if n else "empty"),
                   "label": f"{n} ta standart" if n else "Hali yo'q"}
        else:
            n = _safe({"org": _org, "positions": _positions, "control": _control, "training": _courses}[src])
            unit = {"org": "bo'lim", "positions": "lavozim", "control": "chek-list va audit", "training": "kurs"}[src]
            row = {"count": n, "tone": "ok" if n else "empty", "label": f"{n} ta {unit}" if n else "Hali yo'q"}
        out.append({**d, "route": route, **row})
    return out
