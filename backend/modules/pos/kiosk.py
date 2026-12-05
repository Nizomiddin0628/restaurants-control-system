"""v66: buyurtma kioski va agregatorlar (Uzum Tezkor, Yandex Eats).

Kiosk — zaldagi sensorli ekran yoki planshet: mehmon taomni o'zi tanlaydi, buyurtma raqamini oladi va kassada to'laydi.
Rahbar panelda kiosk qo'shadi (filial + nom) — maxfiy havola beriladi (`/kiosk/<token>/`). Havolani o'chirsa, kiosk to'xtaydi.
Kiosk buyurtmasi kassada «to'lov kutmoqda» bo'lib turadi; oshxona ekraniga to'langandan keyin tushadi.

Agregatorlar: kassir buyurtma manbasini tanlaydi (Uzum Tezkor / Yandex Eats). Komissiya foizi kassa sozlamalarida,
foyda-zarar hisobotida «Agregator komissiyasi» bo'lib chiqim tomonda ko'rinadi.
"""
from __future__ import annotations

from django.db import connection

from core.models import Device

AGG = {"uzum": "Uzum Tezkor", "yandex": "Yandex Eats"}


def _pos_conf(tenant) -> dict:
    try:
        return (tenant.settings.get("modules", {}).get("pos", {}) or {})
    except Exception:
        return {}


def aggregators(tenant=None) -> list[dict]:
    """Yoqilgan agregatorlar: komissiya foizi 0 dan katta bo'lsa yoqilgan hisoblanadi."""
    t = tenant or getattr(connection, "tenant", None)
    if t is not None and not isinstance(getattr(t, "settings", None), dict):
        # schema_context (davriy ishlar, testlar) — haqiqiy restoran yozuvi bazadan olinadi
        from public.models import Tenant
        t = Tenant.objects.filter(schema_name=connection.schema_name).first()
    c = _pos_conf(t) if t is not None else {}
    out = []
    for code, name in AGG.items():
        try:
            fee = float(c.get(f"agg_{code}_fee") or 0)
        except (TypeError, ValueError):
            fee = 0.0
        if fee > 0:
            out.append({"code": code, "name": name, "fee": round(min(fee, 60.0), 2)})
    return out


def commission(orders_qs, tenant=None) -> list[dict]:
    """Davrdagi to'langan agregator buyurtmalari bo'yicha komissiya: [{code, name, fee, revenue, orders, amount}]."""
    from django.db.models import Count, Sum
    rows = []
    for a in aggregators(tenant):
        agg = orders_qs.filter(source=a["code"]).aggregate(r=Sum("total"), n=Count("id"))
        rev = int(agg["r"] or 0)
        if rev:
            rows.append({**a, "revenue": rev, "orders": agg["n"] or 0, "amount": int(round(rev * a["fee"] / 100))})
    return rows


def kiosk_device(token: str) -> Device | None:
    if not token or len(token) < 16:
        return None
    return Device.objects.select_related("branch").filter(token=token, kind="kiosk", is_active=True,
                                                         branch__deleted_at__isnull=True).first()


def kiosk_out(d: Device, base: str = "") -> dict:
    """base — restoran manzili (https://namuna.example.uz). QR kod planshet kamerasi bilan havolani ochish uchun."""
    url = f"{base}/kiosk/{d.token}/"
    qr = ""
    try:
        import segno
        qr = segno.make_qr(url, error="m").svg_inline(scale=4, border=1, dark="#0B1220", light="#FFFFFF")
    except Exception:
        pass
    return {"id": str(d.pk), "name": d.name, "branch_id": d.branch_id, "branch": d.branch.name if d.branch_id else "",
            "is_active": d.is_active, "token": d.token, "path": f"/kiosk/{d.token}/", "url": url, "qr": qr,
            "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None, "created_at": d.created_at.isoformat()}


def menu_for_kiosk() -> list[dict]:
    """Kiosk menyusi: faol kategoriyalar va hozir bor taomlar (stop-listdagilar ko'rinmaydi), rasmlar bilan."""
    from modules.catalog.models import Category
    cats = []
    for c in Category.objects.filter(deleted_at__isnull=True, is_active=True):
        prods = [{"id": p.id, "name": p.name, "desc": p.description, "price": p.price, "image": p.image_src,
                  "tags": p.tags, "kcal": p.kcal, "weight": p.weight_g}
                 for p in c.products.filter(deleted_at__isnull=True, is_active=True, in_stop_list=False)]
        if prods:
            cats.append({"id": c.id, "name": c.name, "products": prods})
    return cats
