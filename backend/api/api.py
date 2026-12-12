"""
Tenant API — /api/v1/ (restoran domenida). Yadro: auth, men, modullar, filiallar, rollar, foydalanuvchilar,
audit, dashboard. Modullar o'z routerlarini qo'shadi (catalog, cms, ...).
"""
from __future__ import annotations

import os
from typing import Optional

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import File, NinjaAPI, Schema
from ninja.errors import HttpError
from ninja.files import UploadedFile

from core import avatars, security
from core import modules as modreg
from core.audit import record
from core.auth import auth, issue_token, require_perm
from core.models import AuditLog, Branch, Membership, OtpCode, Role, User
from core.storage import UnsafeUpload
from integrations.sms import send_otp
from public.services import set_modules

api = NinjaAPI(title="RestoPOS API", version="1.0", urls_namespace="tenant_api")


@api.exception_handler(UnsafeUpload)
def _unsafe_upload(request, exc):
    return api.create_response(request, {"detail": str(exc)}, status=400)


# ------------------------------------------------------------------ auth (telefon + OTP)
class OtpRequest(Schema):
    phone: str


class OtpVerify(Schema):
    phone: str
    code: str


class TokenOut(Schema):
    token: str
    user: dict
    reset_token: str = ""


RESET_SALT = "restopos.pwreset"


def _reset_token(user: User) -> str:
    """Telefon (kod yoki Telegram) bilan tasdiqlangandan keyin 10 daqiqa ichida eski parolsiz yangi parol qo'yish uchun."""
    from django.core import signing
    return signing.dumps({"u": str(user.pk), "v": int(user.token_version or 0)}, salt=RESET_SALT)


class CheckIn(Schema):
    phone: str


@api.post("/auth/check", tags=["auth"])
def auth_check(request, data: CheckIn):
    """Kirish sahifasi: raqam ro'yxatdami, paroli bormi, Telegram ulanganmi — shunga qarab to'g'ri qadam ko'rsatiladi."""
    from core.phone import normalize_uz
    try:
        phone = normalize_uz(data.phone)
    except ValueError as e:
        raise HttpError(400, str(e)) from None
    u = User.objects.filter(phone=phone, is_active=True, memberships__is_active=True).distinct().first()
    if u is None:
        from core.models import JoinRequest
        j = JoinRequest.objects.filter(phone=phone).first()
        return {"phone": phone, "exists": False, "join": j.status if j else None, "bot": _bot_username(request.tenant)}
    return {"phone": phone, "exists": True, "has_password": _has_pw(u), "telegram": bool(u.telegram_id), "code": _code_channel(u) != "",
            "bot": _bot_username(request.tenant)}


def _code_channel(u) -> str:
    """Bir martalik kod qayerga boradi: restoran boti (ulangan bo'lsa) yoki SMS (ulangan bo'lsa). Bo'lmasa — kod bilan kirib bo'lmaydi."""
    if u is not None and u.telegram_id:
        return "telegram"
    if os.environ.get("SMS_PROVIDER") == "eskiz":
        return "sms"
    return "echo" if settings.OTP_DEV_ECHO else ""


@api.get("/auth/branches", tags=["auth"])
def public_branches(request):
    """Ro'yxatdan o'tish shakli uchun — faqat filial nomlari."""
    return [{"id": b.pk, "name": b.name} for b in Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")]


class JoinIn(Schema):
    phone: str
    full_name: str
    note: str = ""
    branch_id: Optional[int] = None
    password: str = ""          # ixtiyoriy: tasdiqlangach shu parol bilan kiradi


@api.post("/auth/join", tags=["auth"])
def join_request(request, data: JoinIn):
    """Ro'yxatda yo'q odam — so'rov yuboradi; rahbar tasdiqlamaguncha kira olmaydi."""
    from django.core.cache import cache

    from core import join
    from core.models import JoinRequest
    from core.phone import normalize_uz
    try:
        phone = normalize_uz(data.phone)
    except ValueError as e:
        raise HttpError(400, str(e)) from None
    name = " ".join((data.full_name or "").split())
    if len(name) < 3 or len(name.split()) < 2:
        raise HttpError(400, "Ism va familiyangizni to'liq yozing (masalan: Aziz Karimov)")
    if data.password and len(data.password) < 6:
        raise HttpError(400, "Parol kamida 6 ta belgi bo'lsin")
    if User.objects.filter(phone=phone, is_active=True, memberships__is_active=True).exists():
        raise HttpError(400, "Siz allaqachon ro'yxatdasiz — «Kirish» bo'limidan kiring")
    from core.ratelimit import client_ip
    ip = client_ip(request)
    key = f"join:ip:{ip}"
    if (cache.get(key) or 0) >= 5:
        raise HttpError(429, "Juda ko'p so'rov — birozdan keyin urinib ko'ring")
    j = JoinRequest.objects.filter(phone=phone, status=JoinRequest.PENDING).first()
    if j is None:
        branch = Branch.objects.filter(pk=data.branch_id, deleted_at__isnull=True).first() if data.branch_id else None
        from django.contrib.auth.hashers import make_password
        j = JoinRequest.objects.create(phone=phone, full_name=name[:120], note=(data.note or "").strip()[:200], branch=branch, ip=ip,
                                       password=make_password(data.password) if data.password else "")
        cache.set(key, (cache.get(key) or 0) + 1, 3600)
        join.notify_managers(request.tenant, j)
    bot = _bot_username(request.tenant)
    return {"ok": True, "id": j.pk, "status": j.status, "link": f"https://t.me/{bot}?start=join_{j.pk}" if bot else ""}


@api.post("/auth/otp", tags=["auth"])
def request_otp(request, data: OtpRequest):
    phone = User.objects.normalize_phone(data.phone)
    if not settings.OTP_DEV_ECHO:
        from core.ratelimit import client_ip, hit
        # bitta raqamga 15 daqiqada 5 ta kod, bitta manzildan soatiga 30 ta so'rov (SMS pulini va spamni himoya qiladi)
        if not hit(f"otp:phone:{phone}", 5, 900) or not hit(f"otp:ip:{client_ip(request)}", 30, 3600):
            raise HttpError(429, "Juda ko'p kod so'raldi — 15 daqiqadan keyin urinib ko'ring yoki parol bilan kiring.")
    if not User.objects.filter(phone=phone, is_active=True).exists():
        raise HttpError(404, "Bu raqam ushbu restoranda ro'yxatdan o'tmagan")
    user = User.objects.filter(phone=phone, is_active=True).first()
    if not _code_channel(user):
        raise HttpError(400, "Kod yuborib bo'lmaydi: Telegram botga hali ulanmagansiz. «Telegram orqali» tasdiqlang — bot ochiladi, raqamingizni ulashasiz.")
    otp = OtpCode.issue(phone)
    # 1) xodim restoran botiga ulangan bo'lsa — kod Telegram'ga (bepul, tez); 2) aks holda SMS (Eskiz ulangan bo'lsa)
    via = "telegram" if _tg_send(request.tenant, user, f"🔐 <b>{request.tenant.name}</b> — kirish kodi: <b>{otp.code}</b>\n5 daqiqa amal qiladi. Hech kimga aytmang.") else ""
    if not via:
        send_otp(phone, otp.code)
        via = "sms" if os.environ.get("SMS_PROVIDER") == "eskiz" else "none"
    out = {"ok": True, "ttl": settings.OTP_TTL_SECONDS, "via": via}
    if settings.OTP_DEV_ECHO:
        out["dev_code"] = otp.code   # faqat dev: SMS shart emas
    return out


@api.post("/auth/verify", response=TokenOut, tags=["auth"])
def verify_otp(request, data: OtpVerify):
    phone = User.objects.normalize_phone(data.phone)
    otp = OtpCode.objects.filter(phone=phone, used_at__isnull=True).order_by("-created_at").first()
    if not otp or not otp.is_valid(settings.OTP_TTL_SECONDS):
        raise HttpError(400, "Kod muddati tugagan, qaytadan so'rang")
    import secrets as _secrets
    if not _secrets.compare_digest(str(otp.code), str(data.code or "").strip()):
        otp.attempts += 1
        otp.save(update_fields=["attempts"])
        raise HttpError(400, "Kod noto'g'ri")
    otp.used_at = timezone.now()
    otp.save(update_fields=["used_at"])
    # v73: kod so'ralgandan keyin ishdan bo'shatilgan (o'chirilgan) xodim kira olmaydi
    user = User.objects.filter(phone=phone, is_active=True).first()
    if user is None:
        raise HttpError(404, "Bu raqam ushbu restoranda ro'yxatdan o'tmagan")
    security.record_login(request, user, "code")
    return {"token": issue_token(user, request.tenant.schema_name), "user": _me(request, user), "reset_token": _reset_token(user)}


class TgLoginIn(Schema):
    phone: str


@api.post("/auth/tg-login", tags=["auth"])
def tg_login_start(request, data: TgLoginIn):
    """Telegram orqali kirish: botga «Ha / Yo'q» tugmali xabar yuboriladi."""
    from core import tglogin
    phone = User.objects.normalize_phone(data.phone)
    user = User.objects.filter(phone=phone, is_active=True).first()
    if user is None or not user.memberships.filter(is_active=True).exists():
        raise HttpError(404, "Bu raqam ushbu restoranda ro'yxatdan o'tmagan — rahbaringizga ayting")
    bot = _bot_username(request.tenant)
    try:
        req = tglogin.start(request.tenant, user, request.META.get("REMOTE_ADDR", ""), request.headers.get("User-Agent", ""))
    except PermissionError as e:
        raise HttpError(429, str(e)) from None
    if req is None:
        return {"ok": False, "reason": "bot_off", "bot_username": bot}
    # Telegram hali ulanmagan bo'lsa ham — havola orqali: botda «📱 Raqamni ulashish» → raqam mos kelsa, o'zi kiradi
    link = f"https://t.me/{bot}?start=login_{req.pk.hex}" if bot else ""
    return {"ok": True, "id": str(req.pk), "secret": req.secret, "ttl": req.TTL, "bot_username": bot, "link": link,
            "linked": bool(user.telegram_id)}


@api.get("/auth/tg-login/{rid}", tags=["auth"])
def tg_login_poll(request, rid: str, secret: str = ""):
    from core import tglogin
    status, user = tglogin.poll(rid, secret)
    if status != "ok" or user is None:
        return {"status": status}
    security.record_login(request, user, "telegram")
    return {"status": "ok", "token": issue_token(user, request.tenant.schema_name), "user": _me(request, user), "reset_token": _reset_token(user)}


def _tg_send(tenant, user, text: str) -> bool:
    """Xodimga restoran boti orqali xabar (bot ulangan va xodim botda telefonini ulashgan bo'lsa)."""
    if user is None or not getattr(user, "telegram_id", None) or not tenant.module_enabled("telegram"):
        return False
    try:
        from modules.telegram.services import say, token
        return bool(token(tenant)) and bool(say(tenant, user.telegram_id, text))
    except Exception:
        return False


# ------------------------------------------------------------------ parol bilan kirish (SMS har safar shart emas)
PW_MIN = 6


def _has_pw(u) -> bool:
    return bool(u.password) and u.has_usable_password()


class PasswordLogin(Schema):
    phone: str
    password: str


def _pw_guard(phone: str, ok: bool | None = None) -> None:
    """Parolni taxmin qilishdan himoya: 15 daqiqada 8 ta xato urinish."""
    from django.core.cache import cache
    key = f"pwfail:{phone}"
    if ok is None:
        if (cache.get(key) or 0) >= 8:
            raise HttpError(429, "Juda ko'p noto'g'ri urinish. 15 daqiqadan keyin qayta urining yoki SMS kod bilan kiring.")
        return
    if ok:
        cache.delete(key)
    else:
        cache.set(key, (cache.get(key) or 0) + 1, 900)


@api.post("/auth/login", response=TokenOut, tags=["auth"])
def password_login(request, data: PasswordLogin):
    phone = User.objects.normalize_phone(data.phone)
    _pw_guard(phone)
    user = User.objects.filter(phone=phone, is_active=True).first()
    if user is None or not _has_pw(user) or not user.check_password(data.password):
        _pw_guard(phone, False)
        if user is not None and not _has_pw(user):
            raise HttpError(400, "Bu raqam uchun parol hali o'rnatilmagan. SMS kod bilan kiring va «Sozlamalar»da parol qo'ying.")
        raise HttpError(400, "Telefon yoki parol noto'g'ri")
    _pw_guard(phone, True)
    security.record_login(request, user, "password")
    return {"token": issue_token(user, request.tenant.schema_name), "user": _me(request, user)}


class PasswordChange(Schema):
    old_password: str = ""
    new_password: str
    reset_token: str = ""      # telefon tasdiqlangandan keyin — eski parol so'ralmaydi (unutgan / birinchi marta)


def _check_new_password(pw: str) -> None:
    if len(pw or "") < PW_MIN:
        raise HttpError(400, f"Parol kamida {PW_MIN} ta belgidan iborat bo'lsin")


@api.post("/me/password", auth=auth, tags=["auth"])
def change_my_password(request, data: PasswordChange):
    u = request.auth
    ok_reset = False
    if data.reset_token:
        from django.core import signing
        try:
            p = signing.loads(data.reset_token, salt=RESET_SALT, max_age=600)
            ok_reset = p.get("u") == str(u.pk) and int(p.get("v", -1)) == int(u.token_version or 0)
        except signing.BadSignature:
            ok_reset = False
        if not ok_reset:
            raise HttpError(400, "Tasdiqlash muddati o'tdi — qaytadan kod yoki Telegram orqali tasdiqlang")
    if _has_pw(u) and not ok_reset and not u.check_password(data.old_password):
        raise HttpError(400, "Joriy parol noto'g'ri")
    _check_new_password(data.new_password)
    u.set_password(data.new_password)
    u.save(update_fields=["password"])
    record(request, "update", u)
    return {"ok": True}


def _me(request, user: User) -> dict:
    tenant = request.tenant
    perms = sorted(user.tenant_permissions()) if not user.is_superuser else ["*"]
    return {
        "id": str(user.pk), "phone": user.phone, "full_name": user.full_name, "language": user.language,
        "avatar": user.avatar.url if user.avatar else None,
        "roles": [m.role.code for m in user.memberships.filter(is_active=True).select_related("role")],
        "role_names": [m.role.name for m in user.memberships.filter(is_active=True).select_related("role")],
        "permissions": perms,
        "tenant": {"name": tenant.name, "slug": tenant.slug, "preset": tenant.preset, "schema": tenant.schema_name,
                   "enabled_modules": tenant.enabled_modules, "settings": _public_settings(tenant, user),
                   "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None},
        "nav": [n for n in modreg.nav_for(tenant.enabled_modules) if user.has_perm_code(n.get("perm", "core.*"))],
        "branches": _my_branches(user),
        "branch_all": user.branch_scope() is None,
        "joins_pending": _joins_pending(user),
        "level": user.access_level(),
        "home": "/" if user.has_perm_code("core.dashboard.view") else "/my",
        "telegram_linked": bool(user.telegram_id),
        "bot_username": _bot_username(tenant),
        "has_password": _has_pw(user),
    }


# v73: tenant.settings ichida sirlar saqlanadi (Payme/Click kalitlari, bot tokeni, webhook siri, AI kaliti).
# Ilgari /me butun settings'ni har bir xodimga qaytarardi — endi faqat shu umumiy kalitlar chiqadi va faqat shular o'zgaradi.
PUBLIC_SETTINGS = ("tax_mode", "default_language", "receipt_footer", "menu_board_rotate_seconds")


def _public_settings(tenant, user=None) -> dict:
    s = tenant.settings or {}
    out = {k: s[k] for k in PUBLIC_SETTINGS if k in s}
    if user is not None and user.has_perm_code("core.settings.edit"):
        req = (s.get("platform") or {}).get("access_request")      # platforma yordami so'rovi — faqat rahbarga
        if req:
            out["platform"] = {"access_request": req}
    return out


def _joins_pending(user) -> int:
    """Menyuda «Xodimlar va kirish» yonida — nechta ro'yxatdan o'tish so'rovi kutmoqda (faqat kirish bera oladiganlarga)."""
    if not user.has_perm_code("core.users.manage"):
        return 0
    from django.db.models import Q

    from core.models import JoinRequest
    qs = JoinRequest.objects.filter(status=JoinRequest.PENDING)
    scope = user.branch_scope()
    if scope is not None:
        qs = qs.filter(Q(branch__isnull=True) | Q(branch_id__in=scope))
    return qs.count()


def _bot_username(tenant) -> str:
    return ((((tenant.settings or {}).get("modules") or {}).get("telegram") or {}).get("bot_username") or "").lstrip("@")


def _my_branches(user: User) -> list[dict]:
    """Foydalanuvchi ko'ra oladigan filiallar: egasi / filial boshqaruvchisi yoki cheklanmagan a'zolik — hammasi."""
    qs = Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")
    scope = user.branch_scope()
    if scope is not None:
        qs = qs.filter(pk__in=scope)
    return [{"id": b.pk, "name": b.name, "address": b.address} for b in qs]


# ------------------------------------------------------------------ restoranlar orasida o'tish (Telegram akkauntlari kabi)
SWITCH_SALT = "restopos.switch"


def _admin_url(request, tenant) -> str | None:
    from public.models import Domain
    d = Domain.objects.filter(tenant=tenant).order_by("-is_primary", "id").first()
    if d is None:
        return None
    port = request.get_port()
    host = d.domain + (f":{port}" if port and str(port) not in ("80", "443") else "")
    return f"{request.scheme}://{host}/admin/"


def _my_restaurants(phone: str) -> list:
    """Shu telefon raqami a'zo bo'lgan barcha faol restoranlar (5 daqiqa keshlanadi)."""
    from django.core.cache import cache
    from django_tenants.utils import schema_context

    from public.models import Tenant
    key = f"myrest:{phone}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    out = []
    for t in Tenant.objects.filter(is_active=True).exclude(schema_name="public").order_by("name"):
        with schema_context(t.schema_name):
            ok = User.objects.filter(phone=phone, is_active=True, memberships__is_active=True).exists()
        if ok:
            out.append(t.pk)
    cache.set(key, out, 300)
    return out


@api.get("/me/restaurants", auth=auth, tags=["auth"])
def my_restaurants(request):
    from public.models import Tenant
    ids = _my_restaurants(request.auth.phone)
    cur = request.tenant
    rows = []
    for t in Tenant.objects.filter(pk__in=ids).order_by("name"):
        rows.append({"slug": t.slug, "name": t.name, "current": t.pk == cur.pk, "url": _admin_url(request, t)})
    if not any(r["current"] for r in rows):
        rows.append({"slug": cur.slug, "name": cur.name, "current": True, "url": _admin_url(request, cur)})
    return sorted(rows, key=lambda r: not r["current"])     # joriy restoran — birinchi


class SwitchIn(Schema):
    slug: str


@api.post("/me/switch", auth=auth, tags=["auth"])
def switch_restaurant(request, data: SwitchIn):
    """Boshqa restoranga qayta kod so'ramasdan o'tish: 2 daqiqalik bir martalik imzolangan havola."""
    import secrets

    from django.core import signing

    from public.models import Tenant
    t = Tenant.objects.filter(slug=data.slug, is_active=True).first()
    if t is None or t.pk not in _my_restaurants(request.auth.phone):
        raise HttpError(404, "Bu restoranda sizning hisobingiz yo'q")
    url = _admin_url(request, t)
    if not url:
        raise HttpError(400, "Restoran domeni sozlanmagan")
    code = signing.dumps({"s": t.slug, "p": request.auth.phone, "n": secrets.token_hex(6)}, salt=SWITCH_SALT, compress=True)
    return {"url": f"{url}login?switch={code}", "name": t.name}


class SwitchCode(Schema):
    code: str


@api.post("/auth/switch", response=TokenOut, tags=["auth"])
def auth_switch(request, data: SwitchCode):
    from django.core import signing
    from django.core.cache import cache
    try:
        p = signing.loads(data.code, salt=SWITCH_SALT, max_age=120)
    except signing.BadSignature:
        raise HttpError(400, "Havola eskirgan — qaytadan urinib ko'ring") from None
    if p.get("s") != request.tenant.slug or not cache.add(f"switch:{p.get('n')}", 1, 300):
        raise HttpError(400, "Havola yaroqsiz")
    user = User.objects.filter(phone=p.get("p"), is_active=True, memberships__is_active=True).distinct().first()
    if user is None:
        raise HttpError(404, "Bu restoranda sizning hisobingiz yo'q")
    security.record_login(request, user, "switch")
    return {"token": issue_token(user, request.tenant.schema_name), "user": _me(request, user)}


@api.get("/me", auth=auth, tags=["auth"])
def me(request):
    return _me(request, request.auth)


@api.get("/me/home", auth=auth, tags=["auth"])
def my_home(request):
    """Xodimning shaxsiy sahifasi: mening vazifalarim, bugungi smena, ochiq kurslar."""
    t, u = request.tenant, request.auth
    out: dict = {"tasks": [], "tasks_open": 0, "tasks_overdue": 0, "shift": None, "training_todo": None, "checklists": []}
    if t.module_enabled("tasks") and u.has_perm_code("tasks.view"):
        try:                                      # bugungi chek-listlarim — eng tepada, katta tugma bilan
            from modules.tasks import checklists as cl
            from modules.tasks.models import ChecklistRun
            cl.ensure_day()
            roles, pos, scope = cl.user_roles(u), cl.user_position(u), u.branch_scope()
            for r in ChecklistRun.objects.filter(date=timezone.localdate()).select_related("template", "branch"):
                if (scope is None or r.branch_id in scope) and cl.performs(r, u, roles, pos):
                    out["checklists"].append({"id": r.pk, "name": r.name, "icon": cl.KIND_ICON.get(r.kind, "📋"), "due": f"{timezone.localtime(r.due_at):%H:%M}",
                                              "branch": r.branch.name if r.branch_id else "", "done": r.done, "total": r.total,
                                              "percent": cl.percent(r), "status": cl.status(r)})
        except Exception:
            pass
        try:
            from modules.tasks.models import Task
            mine = Task.objects.open().filter(assignee=u, is_archived=False).select_related("column")
            out["tasks_open"] = mine.count()
            out["tasks_overdue"] = mine.filter(due_at__lt=timezone.now()).count()
            out["tasks"] = [{"id": x.pk, "number": x.number, "title": x.title, "column": (x.column.name or {}).get("uz", ""),
                             "due_at": x.due_at.isoformat() if x.due_at else None, "overdue": bool(x.due_at and x.due_at < timezone.now())}
                            for x in mine.order_by("due_at", "-created_at")[:6]]
        except Exception:
            pass
    if t.module_enabled("hr"):
        try:
            from modules.hr.models import Employee, ShiftPlan
            e = Employee.objects.filter(user=u).first()
            if e:
                a = e.attendance.filter(check_out__isnull=True).first()
                plan = ShiftPlan.objects.filter(employee=e, date=timezone.localdate()).order_by("start").first()
                out["shift"] = {"on": bool(a), "since": timezone.localtime(a.check_in).strftime("%H:%M") if a else None,
                                "plan": f"{plan.start:%H:%M}–{plan.end:%H:%M}" if plan else None, "can": u.has_perm_code("hr.view")}
        except Exception:
            pass
    return out


@api.get("/me/security", auth=auth, tags=["auth"])
def my_security(request):
    """Mening kirishim: Telegram, parol, oxirgi kirishlar."""
    u = request.auth
    return {"phone": u.phone, "telegram_linked": bool(u.telegram_id), "has_password": _has_pw(u), "bot": security.bot_username(request.tenant),
            "history": security.history(u, 10)}


@api.post("/me/logout-all", auth=auth, tags=["auth"])
def my_logout_all(request):
    """Boshqa hamma qurilmalardan chiqish — shu qurilma uchun yangi token qaytadi."""
    u = request.auth
    security.logout_all(u)
    record(request, "logout_all", u)
    return {"token": issue_token(u, request.tenant.schema_name)}


@api.post("/me/telegram-invite", auth=auth, tags=["auth"])
def my_tg_invite(request):
    return security.invite(request.tenant, request.auth)


class MeIn(Schema):
    full_name: Optional[str] = None
    language: Optional[str] = None
    pin: Optional[str] = None


@api.patch("/me", auth=auth, tags=["auth"])
def update_me(request, data: MeIn):
    u = request.auth
    if data.full_name is not None:
        u.full_name = data.full_name
    if data.language:
        u.language = data.language
    if data.pin:
        u.set_pin(data.pin)
    u.save()
    return _me(request, u)


@api.post("/me/avatar", auth=auth, tags=["auth"])
def upload_my_avatar(request, file: UploadedFile = File(...)):
    """Har bir xodim o'z profil rasmini qo'yadi (telefondan kamera ham bo'ladi)."""
    avatars.set_avatar(request.auth, file)
    return _me(request, request.auth)


@api.delete("/me/avatar", auth=auth, tags=["auth"])
def delete_my_avatar(request):
    avatars.clear_avatar(request.auth)
    return _me(request, request.auth)


# ------------------------------------------------------------------ modullar
@api.get("/modules", auth=auth, tags=["modules"])
def list_modules(request):
    enabled = set(request.tenant.enabled_modules)
    plan = request.tenant.plan
    return [{**m.to_dict(), "enabled": m.code in enabled, "allowed_by_plan": plan is None or plan.allows(m.code)} for m in modreg.all_modules()]


class ModulesIn(Schema):
    enabled: list[str]


@api.put("/modules", auth=auth, tags=["modules"])
def update_modules(request, data: ModulesIn):
    require_perm(request, "core.modules.manage")
    before = list(request.tenant.enabled_modules)
    known = [c for c in data.enabled if modreg.get(c)]
    # hali yozilmagan (rejadagi) modullar yoqilmaydi — aks holda bazada "yoqilgan" turadi, menyuda esa hech narsa yo'q
    skipped = [c for c in known if not modreg.get(c).implemented]
    try:
        resolved = set_modules(request.tenant, [c for c in known if modreg.get(c).implemented])
    except PermissionError as e:
        raise HttpError(403, str(e)) from e
    record(request, "modules", model="Tenant", before={"enabled": before}, after={"enabled": resolved})
    return {"enabled": resolved, "nav": modreg.nav_for(resolved), "skipped": skipped}


@api.get("/permissions", auth=auth, tags=["modules"])
def list_permissions(request):
    return modreg.all_permissions(request.tenant.enabled_modules)


# ------------------------------------------------------------------ v73: modul sozlamalari (bitta sahifa — /module-settings)
def _module_card(tenant, m) -> dict:
    from core import modsettings
    return {"code": m.code, "name": m.name, "route": (m.nav[0]["route"] if m.nav else None), "fields": modsettings.fields(tenant, m.code)}


@api.get("/modules/settings", auth=auth, tags=["modules"])
def list_module_settings(request):
    """Yoqilgan modullarning sozlamalari (module.json → settings_schema). Sirlar (token, kalit) bu ro'yxatda yo'q."""
    require_perm(request, "core.settings.view")
    from core import modsettings
    enabled = set(request.tenant.enabled_modules)
    return {"can_edit": request.auth.has_perm_code("core.settings.edit"),
            "modules": [_module_card(request.tenant, m) for m in modreg.all_modules() if m.code in enabled and modsettings.has_settings(m)]}


class ModuleSettingsIn(Schema):
    values: dict


@api.put("/modules/{code}/settings", auth=auth, tags=["modules"])
def update_module_settings(request, code: str, data: ModuleSettingsIn):
    require_perm(request, "core.settings.edit")
    from core import modsettings
    m = modreg.get(code)
    if m is None or code not in request.tenant.enabled_modules or not modsettings.has_settings(m):
        raise HttpError(404, "Modul yoqilmagan yoki unda sozlama yo'q")
    try:
        values = modsettings.clean(code, data.values)
    except ValueError as e:
        raise HttpError(400, str(e)) from None
    changes = modsettings.save(request.tenant, code, values)
    if changes:
        record(request, "update", model="ModuleSettings", object_id=code,
               before={k: c["old"] for k, c in changes.items()}, after={k: c["new"] for k, c in changes.items()})
    return {**_module_card(request.tenant, m), "changed": sorted(changes)}


# ------------------------------------------------------------------ tenant sozlamalari
class TenantSettingsIn(Schema):
    name: Optional[str] = None
    settings: Optional[dict] = None


@api.put("/tenant", auth=auth, tags=["tenant"])
def update_tenant(request, data: TenantSettingsIn):
    require_perm(request, "core.settings.edit")
    t = request.tenant
    before = {"name": t.name, "settings": _public_settings(t)}
    if data.name and data.name.strip():
        t.name = data.name.strip()[:120]
    if data.settings is not None:
        # v73: faqat umumiy kalitlar. Modul sozlamalari — /modules/{code}/settings, to'lov kalitlari — /payments/settings;
        # platforma chegaralari (hq), rozilik (platform), demo belgilari bu yerdan o'zgarmaydi.
        t.settings = {**(t.settings or {}), **{k: v for k, v in data.settings.items() if k in PUBLIC_SETTINGS}}
    t.save(update_fields=["name", "settings"])
    record(request, "update", model="Tenant", before=before, after={"name": t.name, "settings": _public_settings(t)})
    return {"name": t.name, "settings": _public_settings(t, request.auth)}


# ------------------------------------------------------------------ filiallar
class BranchIn(Schema):
    name: str
    address: str = ""
    phone: str = ""
    lat: Optional[float] = None
    lng: Optional[float] = None
    working_hours: dict = {}
    is_active: bool = True
    settings: dict = {}
    disabled_modules: list[str] = []


class BranchOut(BranchIn):
    id: int
    sort_order: int


@api.get("/branches", response=list[BranchOut], auth=auth, tags=["branches"])
def list_branches(request):
    return Branch.objects.filter(deleted_at__isnull=True)


@api.post("/branches", response=BranchOut, auth=auth, tags=["branches"])
def create_branch(request, data: BranchIn):
    require_perm(request, "core.branches.manage")
    cap = request.tenant.limit("branches")          # shartnoma → tarif chegarasi (0 — cheklovsiz)
    if cap and Branch.objects.filter(deleted_at__isnull=True).count() >= cap:
        raise HttpError(403, f"Shartnoma bo'yicha filiallar soni: {cap}. Ko'proq kerak bo'lsa — biz bilan bog'laning.")
    b = Branch.objects.create(**data.dict(), sort_order=Branch.objects.count())
    record(request, "create", b)
    return b


@api.put("/branches/{bid}", response=BranchOut, auth=auth, tags=["branches"])
def update_branch(request, bid: int, data: BranchIn):
    require_perm(request, "core.branches.manage")
    b = get_object_or_404(Branch, pk=bid, deleted_at__isnull=True)
    for k, v in data.dict().items():
        setattr(b, k, v)
    b.save()
    record(request, "update", b)
    return b


@api.delete("/branches/{bid}", auth=auth, tags=["branches"])
def delete_branch(request, bid: int):
    require_perm(request, "core.branches.manage")
    b = get_object_or_404(Branch, pk=bid, deleted_at__isnull=True)
    b.soft_delete()
    record(request, "delete", b)
    return {"ok": True}


# ------------------------------------------------------------------ rollar va foydalanuvchilar
class RoleIn(Schema):
    code: str
    name: str
    permissions: list[str] = []
    requires_pin_for: list[str] = []


class RoleOut(RoleIn):
    id: int
    is_system: bool
    level: int = 10
    description: str = ""


def _roles_write_guard(request):
    """v73: rol yaratish/o'zgartirish — /access/roles bilan bir xil qoida. Ilgari «Kirish berish» ruxsati bor istalgan xodim
    «*» (hamma ruxsat) rol yaratib, o'z darajasidan yuqori huquq tarqata olardi."""
    require_perm(request, "core.users.manage")
    if request.auth.access_level() < 80:
        raise HttpError(403, "Rollarni faqat Superadmin va Bosh menejer o'zgartiradi")


@api.get("/roles", response=list[RoleOut], auth=auth, tags=["users"])
def list_roles(request):
    return Role.objects.exclude(code="platform_support")


@api.post("/roles", response=RoleOut, auth=auth, tags=["users"])
def create_role(request, data: RoleIn):
    _roles_write_guard(request)
    from core.access import check_perms
    if Role.objects.filter(code=data.code).exists():
        raise HttpError(400, "Bunday kodli rol bor")
    r = Role.objects.create(code=data.code, name=data.name, permissions=check_perms(request.auth, data.permissions),
                            requires_pin_for=data.requires_pin_for)
    record(request, "create", r)
    return r


@api.put("/roles/{rid}", response=RoleOut, auth=auth, tags=["users"])
def update_role(request, rid: int, data: RoleIn):
    _roles_write_guard(request)
    r = get_object_or_404(Role, pk=rid)
    if "*" in (r.permissions or []) or r.code == "platform_support":
        raise HttpError(400, "Bu rolni o'zgartirib bo'lmaydi (hamma ruxsatli rol)")
    if r.level >= request.auth.access_level():
        raise HttpError(403, "O'zingizdan yuqori yoki teng darajadagi rolni o'zgartira olmaysiz")
    from core.access import check_perms
    old = set(r.permissions or [])
    # mavjud ruxsatlar qoladi; yangi qo'shilayotganlari — faqat o'zida bor bo'lsa («*» hech qachon qo'shilmaydi)
    r.permissions = sorted({p for p in data.permissions if p in old} | set(check_perms(request.auth, [p for p in data.permissions if p not in old])))
    r.name, r.requires_pin_for = data.name, data.requires_pin_for
    if not r.is_system and data.code != r.code and not Role.objects.filter(code=data.code).exists():
        r.code = data.code
    r.save()
    record(request, "update", r)
    return r


class UserIn(Schema):
    phone: str
    full_name: str = ""
    role_code: str
    branch_ids: list[int] = []
    language: str = "uz"
    password: str = ""


class UserOut(Schema):
    id: str
    phone: str
    full_name: str
    avatar: Optional[str] = None
    language: str
    is_active: bool
    roles: list[str]
    branch_ids: list[int]
    last_seen_at: Optional[str] = None
    has_password: bool = False
    telegram_linked: bool = False

    @staticmethod
    def resolve_telegram_linked(obj):
        return bool(getattr(obj, "telegram_id", None))

    @staticmethod
    def resolve_has_password(obj):
        return _has_pw(obj)

    @staticmethod
    def resolve_id(obj):
        return str(obj.pk)

    @staticmethod
    def resolve_avatar(obj):
        return obj.avatar.url if obj.avatar else None

    @staticmethod
    def resolve_roles(obj):
        return [m.role.code for m in obj.memberships.all()]

    @staticmethod
    def resolve_branch_ids(obj):
        ids: set[int] = set()
        for m in obj.memberships.all():
            ids.update(m.branches.values_list("id", flat=True))
        return sorted(ids)

    @staticmethod
    def resolve_last_seen_at(obj):
        return obj.last_seen_at.isoformat() if obj.last_seen_at else None


@api.get("/users", response=list[UserOut], auth=auth, tags=["users"])
def list_users(request):
    require_perm(request, "core.users.manage")
    return User.objects.prefetch_related("memberships__role", "memberships__branches").filter(is_active=True)


@api.post("/users", response=UserOut, auth=auth, tags=["users"])
def create_user(request, data: UserIn):
    require_perm(request, "core.users.manage")
    role = get_object_or_404(Role, code=data.role_code)
    from core.access import can_grant_role, check_branches
    if not can_grant_role(request.auth, role):
        raise HttpError(403, f"«{role.name}» rolini bera olmaysiz")
    data.branch_ids = check_branches(request.auth, data.branch_ids)
    phone = User.objects.normalize_phone(data.phone)
    u, created = User.objects.get_or_create(phone=phone, defaults={"full_name": data.full_name, "language": data.language})
    from core.access import can_manage_user
    if not created and u.memberships.exists() and not can_manage_user(request.auth, u):
        raise HttpError(403, "Bu raqam sizdan yuqori darajadagi xodimga tegishli")
    m, _ = Membership.objects.get_or_create(user=u, role=role)
    m.branches.set(data.branch_ids)
    if data.password:
        _check_new_password(data.password)
        u.set_password(data.password)
        u.save(update_fields=["password"])
    record(request, "create" if created else "update", u)
    return u


class PasswordSet(Schema):
    password: str = ""
    generate: bool = False          # true — tizim oson eslanadigan 6 xonali parol yaratadi
    send_telegram: bool = True      # xodim botga ulangan bo'lsa — kirish ma'lumotlari Telegram'ga ham boradi


def _login_url(request) -> str:
    return f"{request.scheme}://{request.get_host()}/admin/login"


@api.post("/users/{uid}/password", auth=auth, tags=["users"])
def set_user_password(request, uid: str, data: PasswordSet):
    """Rahbar xodimga parol qo'yadi yoki yangisini yaratadi. Javobda kirish ma'lumotlari (parol faqat shu yerda bir marta ko'rinadi)."""
    me = request.auth
    if not (me.has_perm_code("core.users.manage") or me.has_perm_code("hr.edit")):
        raise HttpError(403, "Ruxsat yo'q: core.users.manage")
    u = get_object_or_404(User, pk=uid, is_active=True)
    from core.access import can_manage_user
    if u.pk != me.pk and not can_manage_user(me, u) and not (me.has_perm_code("hr.edit") and u.access_level() < me.access_level()):
        raise HttpError(403, "Bu xodimning parolini o'zgartira olmaysiz (sizdan yuqori daraja yoki boshqa filial)")
    if data.generate:
        import secrets
        pw = f"{secrets.randbelow(900000) + 100000}"
    else:
        pw = data.password
        _check_new_password(pw)
    u.set_password(pw)
    u.save(update_fields=["password"])
    if u.pk != me.pk:
        security.logout_all(u)          # yangi parol — eski kirishlar yopiladi
    record(request, "update", u)
    url = _login_url(request)
    sent = data.send_telegram and _tg_send(request.tenant, u, f"👋 <b>{request.tenant.name}</b> — tizimga kirish\n\nManzil: {url}\nLogin (telefon): <b>{u.phone}</b>\nParol: <b>{pw}</b>\n\nKirgach «Sozlamalar»da parolni o'zingizniki qilib almashtiring.")
    return {"user_id": str(u.pk), "full_name": u.full_name, "phone": u.phone, "password": pw, "login_url": url,
            "telegram_linked": bool(u.telegram_id), "telegram_sent": sent, "restaurant": request.tenant.name}


def _avatar_guard(request, u) -> None:
    from core.access import can_manage_user
    if u.pk != request.auth.pk and not can_manage_user(request.auth, u):
        raise HttpError(403, "Bu xodimning rasmini o'zgartira olmaysiz (sizdan yuqori daraja yoki boshqa filial)")


@api.post("/users/{uid}/avatar", response=UserOut, auth=auth, tags=["users"])
def upload_user_avatar(request, uid: str, file: UploadedFile = File(...)):
    """Egasi / administrator istalgan xodimning rasmini qo'yadi."""
    require_perm(request, "core.users.manage")
    u = get_object_or_404(User, pk=uid)
    _avatar_guard(request, u)
    avatars.set_avatar(u, file)
    record(request, "update", u, after={"avatar": u.avatar.name})
    return u


@api.delete("/users/{uid}/avatar", response=UserOut, auth=auth, tags=["users"])
def delete_user_avatar(request, uid: str):
    require_perm(request, "core.users.manage")
    u = get_object_or_404(User, pk=uid)
    _avatar_guard(request, u)
    avatars.clear_avatar(u)
    return u


@api.delete("/users/{uid}", auth=auth, tags=["users"])
def deactivate_user(request, uid: str):
    require_perm(request, "core.users.manage")
    u = get_object_or_404(User, pk=uid)
    if u == request.auth:
        raise HttpError(400, "O'zingizni o'chira olmaysiz")
    from core.access import can_manage_user
    if not can_manage_user(request.auth, u):
        raise HttpError(403, "Bu xodimni o'chira olmaysiz (sizdan yuqori daraja yoki boshqa filial)")
    u.is_active = False
    u.save(update_fields=["is_active"])
    record(request, "deactivate", u)
    return {"ok": True}


# ------------------------------------------------------------------ audit / dashboard
SECRET_KEYS = {"payme_key", "click_secret_key", "api_key"}
SECRET_PARTS = {"password", "secret", "token", "pin"}


def _is_secret(key) -> bool:
    k = str(key).lower()
    return k in SECRET_KEYS or bool(SECRET_PARTS & set(k.split("_")))


def _scrub(v):
    """v73: tarixda eski yozuvlar ichida sirlar qolgan bo'lishi mumkin (ilgari butun settings yozilardi) — ko'rsatishda yashiriladi."""
    if isinstance(v, dict):
        return {k: ("•••" if x and _is_secret(k) and not isinstance(x, (dict, list, bool)) else _scrub(x)) for k, x in v.items()}
    if isinstance(v, list):
        return [_scrub(x) for x in v]
    return v


@api.get("/audit", auth=auth, tags=["audit"])
def list_audit(request, model: Optional[str] = None, limit: int = 50):
    require_perm(request, "core.settings.view")
    qs = AuditLog.objects.select_related("actor")
    if model:
        qs = qs.filter(model=model)
    from core.audit import ACTION_UZ, MODEL_UZ, describe
    return [{"id": a.id, "at": a.at.isoformat(), "actor": (a.actor.full_name or a.actor.phone) if a.actor else None,
             "actor_id": str(a.actor_id) if a.actor_id else None, "action": a.action, "action_label": ACTION_UZ.get(a.action, a.action),
             "model": a.model, "model_label": MODEL_UZ.get(a.model, a.model), "object_id": a.object_id, "summary": describe(a),
             "before": _scrub(a.before), "after": _scrub(a.after)} for a in qs[: max(1, min(limit, 300))]]


def _delta(cur, prev):
    return round(100 * (cur - prev) / prev, 1) if prev else None


def _has_recipes():
    try:
        from modules.inventory.models import Recipe
        return Recipe.objects.exists()
    except Exception:
        return False


def _has_shift():
    try:
        from modules.pos.models import CashShift
        return CashShift.objects.exists()
    except Exception:
        return False


@api.get("/dashboard/summary", auth=auth, tags=["dashboard"])
def dashboard_summary(request):
    """Bosqich 1: sozlash holati. Kassa (4-bosqich) kelganda savdo KPI'lari shu yerga qo'shiladi."""
    require_perm(request, "core.dashboard.view")
    from modules.catalog.models import Category, MenuVersion, Product
    from modules.cms.models import SiteSection, SiteSettings

    t = request.tenant
    published = MenuVersion.objects.order_by("-version").first()
    site = SiteSettings.get()
    kpis = []
    if t.module_enabled("pos"):
        from datetime import timedelta as _td

        from django.db.models import Count as _C
        from django.db.models import Sum as _S

        from modules.finance.reports import pnl as _pnl
        from modules.pos.models import Order as _O
        from modules.pos.models import OrderStatus as _OS
        today = timezone.localdate()
        d = _pnl(today, today)
        m = _pnl(today.replace(day=1), today)
        # adolatli taqqoslash: bugun hozirgacha ↔ kecha xuddi shu soatgacha (ertalab doim "qizil" chiqmasin)
        now = timezone.now()
        ya = _O.objects.filter(status=_OS.PAID, paid_at__date=today - _td(days=1), paid_at__lte=now - _td(days=1)).aggregate(r=_S("total"), n=_C("id"))
        y_rev, y_n = int(ya["r"] or 0), ya["n"] or 0
        y_avg = int(y_rev / y_n) if y_n else 0
        kpis += [
            {"key": "revenue", "label": "Bugungi savdo", "value": d["revenue"], "money": True, "delta": _delta(d["revenue"], y_rev), "hint": f"kecha shu vaqtgacha {y_rev:,}".replace(",", " ")},
            {"key": "orders", "label": "Buyurtmalar", "value": d["orders"], "delta": _delta(d["orders"], y_n), "hint": f"kecha shu vaqtgacha {y_n}"},
            {"key": "avg_check", "label": "O'rtacha chek", "value": d["avg_check"], "money": True, "delta": _delta(d["avg_check"], y_avg)},
            {"key": "food_cost", "label": "Food cost (oy)", "value": f"{m['food_cost_percent']}%", "hint": "Me'yor: 28–35%", "warn": m["food_cost_percent"] > 35},
            {"key": "labor", "label": "Mehnat xarajati (oy)", "value": f"{m['labor_percent']}%", "hint": "Me'yor: ≤ 25%", "warn": m["labor_percent"] > 25},
            {"key": "net", "label": "Sof foyda (oy)", "value": m["net_profit"], "money": True, "hint": f"Marja: {m['net_margin_percent']}%"},
        ]
    if t.module_enabled("tasks"):
        from modules.tasks.models import Task
        kpis.append({"key": "tasks_overdue", "label": "Kechikkan vazifalar", "value": Task.objects.overdue().count(),
                     "warn": Task.objects.overdue().exists(), "route": "/tasks"})
    if t.module_enabled("inventory"):
        from modules.inventory.models import Ingredient
        low = sum(1 for i in Ingredient.objects.filter(deleted_at__isnull=True, is_active=True) if i.is_low)
        kpis.append({"key": "low_stock", "label": "Tugayotgan xomashyo", "value": low, "warn": low > 0, "route": "/inventory"})
    if not kpis:
        kpis = [
            {"key": "branches", "label": "Filiallar", "value": Branch.objects.filter(deleted_at__isnull=True).count()},
            {"key": "products", "label": "Taomlar", "value": Product.objects.filter(deleted_at__isnull=True).count()},
            {"key": "categories", "label": "Kategoriyalar", "value": Category.objects.filter(deleted_at__isnull=True).count()},
            {"key": "menu_version", "label": "E'lon qilingan menyu", "value": f"v{published.version}" if published else "yo'q"},
            {"key": "sections", "label": "Sayt bo'limlari", "value": SiteSection.objects.filter(is_enabled=True).count()},
            {"key": "users", "label": "Foydalanuvchilar", "value": User.objects.filter(is_active=True).count()},
        ]
    return {
        "tenant": {"name": t.name, "preset": t.preset, "trial_ends_at": t.trial_ends_at.isoformat() if t.trial_ends_at else None},
        "kpis": kpis,
        "checklist": [
            {"key": "menu", "label": "Taomnoma kiritilgan", "done": Product.objects.exists(), "route": "/catalog"},
            {"key": "publish", "label": "Taomnoma e'lon qilingan", "done": published is not None, "route": "/catalog"},
            {"key": "site", "label": "Sayt sozlangan (nom, telefon)", "done": bool(site.title and site.phone), "route": "/site"},
            {"key": "branch", "label": "Filial manzili kiritilgan", "done": Branch.objects.exclude(address="").exists(), "route": "/branches"},
            {"key": "users", "label": "Xodimlar qo'shilgan", "done": User.objects.count() > 1, "route": "/users"},
            {"key": "recipes", "label": "Tex-kartalar kiritilgan (tannarx)", "done": _has_recipes(), "route": "/inventory"},
            {"key": "shift", "label": "Kassa smenasi ochilgan", "done": _has_shift(), "route": "/pos"},
        ],
        "enabled_modules": t.enabled_modules,
    }


@api.get("/dashboard/overview", auth=auth, tags=["dashboard"])
def dashboard_overview(request, period: str = "today", branch_id: Optional[int] = None):
    """Menejer paneli: KPI, dinamika, holat, top, filiallar, so'nggi buyurtmalar, ombor, vazifalar, faoliyat."""
    require_perm(request, "core.dashboard.view")
    from .dashboard import overview
    return overview(request, period, _scoped_branch(request, branch_id))


@api.get("/dashboard/sections", auth=auth, tags=["dashboard"])
def dashboard_sections(request, branch_id: Optional[int] = None, period: str = "today"):
    """Har bo'lim uchun 3–5 ta asosiy ko'rsatkich (plitkalar). period: today|yesterday|week|month|year — asosiy sahifadagi davr."""
    from .sections import sections
    return sections(request, _scoped_branch(request, branch_id), period)


@api.get("/dashboard/section/{code}", auth=auth, tags=["dashboard"])
def dashboard_section(request, code: str, days: int = 7, branch_id: Optional[int] = None):
    """Bo'lim dashboardi: shu bo'limning grafiklari va ro'yxatlari (vidjetlar)."""
    from .section_dash import section_dashboard
    return section_dashboard(request, code, days, _scoped_branch(request, branch_id))


def _scoped_branch(request, branch_id: Optional[int]) -> Optional[int]:
    """Filial menejeri faqat o'z filialini ko'radi: boshqa filial yoki «hammasi» so'ralsa — o'z filialiga."""
    scope = request.auth.branch_scope()
    if scope is None or (branch_id and branch_id in scope):
        return branch_id
    return min(scope) if scope else -1


# ------------------------------------------------------------------ modullar routerlari
from integrations.telegram.api import router as telegram_router  # noqa: E402
from modules.ai.api import router as ai_router  # noqa: E402
from modules.assets.api import router as assets_router  # noqa: E402
from modules.catalog.api import router as catalog_router  # noqa: E402
from modules.cms.api import router as cms_router  # noqa: E402
from modules.crm.api import router as crm_router  # noqa: E402
from modules.delivery.api import router as delivery_router  # noqa: E402
from modules.finance.api import router as finance_router  # noqa: E402
from modules.forecast.api import router as forecast_router  # noqa: E402
from modules.guest.api import router as guest_router  # noqa: E402
from modules.hr.api import router as hr_router  # noqa: E402
from modules.inventory.api import router as inventory_router  # noqa: E402
from modules.kds.api import router as kds_router  # noqa: E402
from modules.ops.api import router as ops_router  # noqa: E402
from modules.payments.api import router as payments_router  # noqa: E402
from modules.pos.api import router as pos_router  # noqa: E402
from modules.procurement.api import router as procurement_router  # noqa: E402
from modules.projects.api import router as projects_router  # noqa: E402
from modules.reservations.api import router as reservations_router  # noqa: E402
from modules.shift.api import router as shift_router  # noqa: E402
from modules.tables.api import router as tables_router  # noqa: E402
from modules.tasks.api import router as tasks_router  # noqa: E402
from modules.tasks.audit_api import router as audits_router  # noqa: E402
from modules.tasks.checklist_api import router as checklists_router  # noqa: E402
from modules.telegram.api import router as bot_router  # noqa: E402
from modules.training.api import router as training_router  # noqa: E402

api.add_router("/catalog", catalog_router)
api.add_router("/cms", cms_router)
api.add_router("/tasks", tasks_router)
api.add_router("/audits", audits_router)
api.add_router("/checklists", checklists_router)
api.add_router("/inventory", inventory_router)
api.add_router("/pos", pos_router)
api.add_router("/payments", payments_router)
api.add_router("/hr", hr_router)
api.add_router("/finance", finance_router)
api.add_router("/kds", kds_router)
api.add_router("/tables", tables_router)
api.add_router("/reservations", reservations_router)
api.add_router("/telegram", telegram_router)
api.add_router("/training", training_router)
api.add_router("/bot", bot_router)
api.add_router("/crm", crm_router)
api.add_router("/forecast", forecast_router)
api.add_router("/ai", ai_router)
api.add_router("/ops", ops_router)
api.add_router("/procurement", procurement_router)
api.add_router("/projects", projects_router)
api.add_router("/assets", assets_router)
api.add_router("/guest", guest_router)
api.add_router("/delivery", delivery_router)
api.add_router("/shift", shift_router)

from api.access_api import router as access_router  # noqa: E402
from api.platform_api import router as platform_router  # noqa: E402

api.add_router("/platform", platform_router)
api.add_router("/access", access_router)
from api.sys_api import router as sys_router  # noqa: E402

api.add_router("/sys", sys_router)


@api.get("/health", tags=["system"])
def health(request):
    return {"ok": True, "tenant": request.tenant.schema_name, "modules": request.tenant.enabled_modules}
