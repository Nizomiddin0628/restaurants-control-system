"""Xavfsizlik va integratsiyalar — /api/v1/sys/... (yadro; modulga bog'liq emas).

/sys/security      — kim, qachon, qaysi qurilmadan kirdi; yangi qurilma, uzoq kirmagan, Telegram'siz xodimlar (core.users.manage)
/sys/integrations  — tashqi xizmatlar holati bitta ro'yxatda: to'lov, Telegram, SMS, AI, sayt (core.settings.view). Kalitlar ko'rsatilmaydi.
"""
from __future__ import annotations

import os
from datetime import timedelta

from django.db.models import Count, Min
from django.utils import timezone
from ninja import Router

from core.auth import auth, require_perm
from core.models import AuditLog, LoginEvent

router = Router(tags=["sys"])
STALE_DAYS = 30


def _name(u) -> str:
    return u.full_name or u.phone


@router.get("/security", auth=auth)
def security(request, days: int = 7):
    require_perm(request, "core.users.manage")
    from .access_api import _visible_users
    days = days if days in (1, 7, 30) else 7
    now = timezone.now()
    since = now - timedelta(days=days)
    users = [u for u in _visible_users(request.auth) if u.is_active]
    by_id = {u.pk: u for u in users}
    ids = list(by_id)
    pairs = list(LoginEvent.objects.filter(user_id__in=ids).values("user_id", "device").annotate(first=Min("at"), n=Count("id")))
    first_any: dict = {}
    for r in pairs:
        if r["user_id"] not in first_any or r["first"] < first_any[r["user_id"]]:
            first_any[r["user_id"]] = r["first"]
    # yangi qurilma: shu davrda birinchi marta ko'ringan, lekin xodim avval boshqa qurilmadan kirgan
    fresh = {(r["user_id"], r["device"]) for r in pairs if r["first"] >= since and first_any[r["user_id"]] < r["first"]}
    devices: dict = {}
    for r in pairs:
        devices[r["user_id"]] = devices.get(r["user_id"], 0) + 1
    labels = dict(LoginEvent.METHODS)
    ev = list(LoginEvent.objects.filter(user_id__in=ids, at__gte=since).order_by("-at")[:300])
    last: dict = {}
    for e in LoginEvent.objects.filter(user_id__in=ids).order_by("user_id", "-at").distinct("user_id"):
        last[e.user_id] = e
    logins = [{"id": e.pk, "at": e.at.isoformat(), "user_id": str(e.user_id), "user": _name(by_id[e.user_id]), "method": e.method,
               "method_label": labels.get(e.method, e.method), "device": e.device or "Noma'lum qurilma", "ip": e.ip,
               "new_device": (e.user_id, e.device) in fresh} for e in ev]
    people, attention = [], []
    full = 0
    for u in users:
        ms = [m for m in u.memberships.all() if m.is_active]
        is_full = u.is_superuser or any("*" in (m.role.permissions or []) for m in ms)
        full += is_full
        le = last.get(u.pk)
        stale = bool(le) and (now - le.at).days >= STALE_DAYS
        row = {"id": str(u.pk), "name": _name(u), "phone": u.phone, "roles": ", ".join(m.role.name for m in ms) or "—", "full": is_full,
               "telegram": bool(u.telegram_id), "password": u.has_usable_password(), "devices": devices.get(u.pk, 0),
               "last_at": le.at.isoformat() if le else None, "last_device": (le.device if le else "") or "", "stale": stale, "never": le is None}
        people.append(row)
        if is_full and not u.telegram_id:
            attention.append({"tone": "danger", "action": "open", "user_id": row["id"], "title": f"{row['name']} — to'liq ruxsat, Telegram ulanmagan",
                              "text": "Kirish ogohlantirishi unga bormaydi. Telegram botga ulang."})
        elif stale:
            attention.append({"tone": "warn", "action": "open", "user_id": row["id"], "title": f"{row['name']} — {(now - le.at).days} kundan beri kirmagan",
                              "text": "Ishlamayotgan bo'lsa, kirishini o'chirib qo'ying."})
    seen = set()
    for e in logins:
        if e["new_device"] and (e["user_id"], e["device"]) not in seen:
            seen.add((e["user_id"], e["device"]))
            attention.insert(0, {"tone": "warn", "action": "logout", "name": e["user"], "user_id": e["user_id"], "title": f"{e['user']} — yangi qurilmadan kirdi",
                                 "text": f"{e['device']}{' · ' + e['ip'] if e['ip'] else ''}. O'zi bo'lmasa — «Hamma qurilmadan chiqarish»ni bosing.", "at": e["at"]})
    people.sort(key=lambda r: (not r["full"], r["last_at"] is None, r["name"].lower()))
    total = LoginEvent.objects.filter(user_id__in=ids, at__gte=since).count()
    changes = AuditLog.objects.filter(at__gte=since)
    return {"days": days,
            "kpi": {"logins": total, "people": len({e["user_id"] for e in logins}), "users": len(users),
                    "by_password": sum(1 for e in logins if e["method"] in ("password", "code")), "new_devices": len(seen),
                    "no_telegram": sum(1 for r in people if not r["telegram"]), "never": sum(1 for r in people if r["never"]),
                    "stale": sum(1 for r in people if r["stale"]), "full": full,
                    "changes": changes.count(), "deletes": changes.filter(action__in=["delete", "deactivate"]).count()},
            "attention": attention[:12], "logins": logins[:150], "people": people}


# ------------------------------------------------------------------ integratsiyalar
def _item(group, code, title, desc, status, detail="", route="", href="", icon="🔌"):
    labels = {"on": "Ulangan", "setup": "Sozlash kerak", "off": "Modul o'chiq", "auto": "Ishlayapti", "test": "Sinov rejimi", "none": "Hali yo'q"}
    return {"group": group, "code": code, "title": title, "desc": desc, "status": status, "status_label": labels[status], "detail": detail,
            "route": route, "href": href, "icon": icon}


@router.get("/integrations", auth=auth)
def integrations(request):
    require_perm(request, "core.settings.view")
    t = request.tenant
    on = set(t.enabled_modules or [])
    s = t.settings or {}
    out = []
    # --- to'lov
    pay = s.get("payments") or {}
    if "payments" in on:
        out.append(_item("To'lovlar", "payme", "Payme", "Mijoz chekni Payme ilovasida to'laydi, to'lov o'zi belgilanadi.",
                         "on" if pay.get("payme_merchant_id") and pay.get("payme_key") else "setup",
                         "Merchant ID va kalit kiritilgan" if pay.get("payme_merchant_id") and pay.get("payme_key") else "Payme kabinetidagi Merchant ID va kalitni kiriting",
                         "/reports?tab=payments", icon="💳"))
        ok = pay.get("click_service_id") and pay.get("click_secret_key")
        out.append(_item("To'lovlar", "click", "Click", "Click orqali to'lov havolasi va avtomatik tasdiq.", "on" if ok else "setup",
                         "Service ID va maxfiy kalit kiritilgan" if ok else "Click kabinetidagi Service ID va kalitni kiriting", "/reports?tab=payments", icon="💳"))
    else:
        out.append(_item("To'lovlar", "payments", "Payme va Click", "Onlayn to'lov qabul qilish.", "off", "«Modullar»da «To'lovlar»ni yoqing", "/modules", icon="💳"))
    # --- xabarlar
    if "telegram" in on:
        from core import security as sec
        bot = sec.bot_username(t)
        has = bool(sec.bot_token(t))
        out.append(_item("Xabarlar", "telegram", "Telegram bot", "Xodimlarga vazifa va ogohlantirish, mijozlarga buyurtma va aksiya; Telegram orqali kirish.",
                         "on" if has and bot else "setup", f"@{bot}" if has and bot else "Bot tokeni va nomini kiriting", "/telegram", icon="✈️"))
    else:
        out.append(_item("Xabarlar", "telegram", "Telegram bot", "Xodimlar va mijozlar uchun bot.", "off", "«Modullar»da yoqing", "/modules", icon="✈️"))
    sms = os.environ.get("SMS_PROVIDER", "console")
    out.append(_item("Xabarlar", "sms", "SMS (Eskiz)", "Kirish kodi va mijozga SMS.", "on" if sms == "eskiz" else "test",
                     "Eskiz orqali yuboriladi" if sms == "eskiz" else "SMS ulanmagan — kirish kodi Telegram orqali keladi. Ulash uchun platformaga yozing.",
                     "" if sms == "eskiz" else "/support", icon="💬"))
    # --- AI
    if "ai" in on:
        from modules.ai import gemini
        src = gemini.key_source(t)
        out.append(_item("Sun'iy intellekt", "ai", "AI Kotib (Gemini)", "Ertalabki hisobot, savol-javob, Telegram'da ovozli buyruq.",
                         "on" if src else "setup", {"restoran": "O'z kalitingiz bilan", "server": "Platforma kaliti bilan"}.get(src or "", "Kalit kiritilmagan"), "/ai", icon="✨"))
    # --- sayt
    from public.models import Domain
    domains = list(Domain.objects.filter(tenant=t).order_by("-is_primary").values_list("domain", flat=True))
    if "cms" in on:
        out.append(_item("Sayt va ekranlar", "site", "Restoran sayti", "Taomnoma, vakansiyalar, onlayn buyurtma — o'z manzilingizda.", "on" if domains else "setup",
                         ", ".join(domains[:2]) or "Domen ulanmagan", "/site", icon="🌐"))
    if "catalog" in on:
        out.append(_item("Sayt va ekranlar", "tv", "TV menyu-taxtasi", "Zaldagi televizorda narxlar — menyu o'zgarsa o'zi yangilanadi.", "auto",
                         "Televizor brauzerida ochiladi", href="/tv/menu-board/", icon="📺"))
    if "guest" in on:
        out.append(_item("Sayt va ekranlar", "guest", "Stoldagi QR (mehmon fikri)", "Mehmon QR kodni o'qib baho qoldiradi.", "auto", "QR kodlarni chop eting", "/guest?tab=qr", icon="⭐"))
    # --- ma'lumot
    out.append(_item("Ma'lumot almashish", "excel", "Excel import va eksport", "Menyu, ombor, aktivlar, hisobotlar — Excel fayl orqali.", "auto", "Har bo'limning o'zida", icon="📊"))
    out.append(_item("Ma'lumot almashish", "currency", "Valyuta kursi (Markaziy bank)", "Dollar kursi har kuni o'zi yangilanadi.", "auto", "cbu.uz", icon="💱"))
    out.append(_item("Ma'lumot almashish", "api", "API (dasturchilar uchun)", "Boshqa dastur bilan ulash uchun tayyor hujjat.", "auto", "Swagger hujjati", href="/api/v1/docs", icon="🧩"))
    # --- hali yo'q (so'rov bo'yicha)
    for code, title, desc in [("fiscal", "Fiskal chek (Soliq)", "Onlayn-kassa orqali fiskal chek."), ("accounting", "Buxgalteriya (1C)", "Savdo va xarajatlarni 1C ga uzatish."),
                              ("telephony", "IP-telefoniya", "Qo'ng'iroqda mijoz kartasi, call-markaz."), ("aggregators", "Yetkazib berish xizmatlari", "Tashqi yetkazib berish ilovalaridan buyurtma qabul qilish.")]:
        out.append(_item("Hali ulanmagan", code, title, desc, "none", "Kerak bo'lsa — so'rov qoldiring, navbatga qo'yamiz", "/support", icon="🕓"))
    groups: list[dict] = []
    for it in out:
        g = next((x for x in groups if x["title"] == it["group"]), None)
        if g is None:
            g = {"title": it["group"], "items": []}
            groups.append(g)
        g["items"].append(it)
    live = [i for i in out if i["status"] != "none"]
    return {"groups": groups, "kpi": {"on": sum(1 for i in live if i["status"] in ("on", "auto")), "setup": sum(1 for i in live if i["status"] in ("setup", "test")),
                                      "off": sum(1 for i in live if i["status"] == "off"), "total": len(live)}}
