"""
Restoran sayti (tenant domenida): bo'limlar CMS'dan, taomnoma e'lon qilingan snapshotdan.
Sahifalar: / (landing), /menu (to'liq taomnoma, HTMX filtr), /tv/menu-board (TV rejimi), /admin (SPA).
"""
from __future__ import annotations

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import cache_page

from core.models import Branch
from modules.catalog.services import current_snapshot
from modules.cms.models import SiteSection, SiteSettings


def _lang(request, site: SiteSettings) -> str:
    lang = request.GET.get("lang") or request.COOKIES.get("lang") or site.default_language or "uz"
    return lang if lang in (site.languages or ["uz"]) else (site.default_language or "uz")


def _ctx(request):
    site = SiteSettings.get()
    lang = _lang(request, site)
    menu = current_snapshot() or {"categories": []} if request.tenant.module_enabled("catalog") else {"categories": []}
    return {
        "site": site, "lang": lang, "theme": site.theme, "tenant": request.tenant,
        "sections": SiteSection.objects.filter(is_enabled=True),
        "menu": menu, "branches": Branch.objects.filter(is_active=True, deleted_at__isnull=True),
        "languages": site.languages or ["uz"], "platform": settings.PLATFORM_NAME,
        "jobs_count": _jobs_count(request),
    }


def _jobs_count(request) -> int:
    if not request.tenant.module_enabled("hr"):
        return 0
    from modules.hr.models import Vacancy, VacancyStatus
    return Vacancy.objects.filter(status=VacancyStatus.OPEN).count()


def home(request):
    if not request.tenant.module_enabled("cms"):
        return render(request, "site/offline.html", status=404)
    resp = render(request, "site/home.html", _ctx(request))
    if request.GET.get("lang"):
        resp.set_cookie("lang", request.GET["lang"], max_age=365 * 86400)
    return resp


def menu(request):
    """To'liq taomnoma. `?cat=<id>` + HX-Request → faqat taomlar bo'lagi (HTMX)."""
    ctx = _ctx(request)
    cat_id = request.GET.get("cat")
    cats = ctx["menu"]["categories"]
    ctx["active_cat"] = int(cat_id) if cat_id and cat_id.isdigit() else (cats[0]["id"] if cats else None)
    template = "site/_menu_items.html" if request.headers.get("HX-Request") else "site/menu.html"
    return render(request, template, ctx)


TV_PAGE = 12   # bitta TV sahifasida eng ko'pi bilan shuncha taom (4×3) — ko'p bo'lsa kategoriya bir necha sahifaga bo'linadi


def tv_pages(menu: dict, per_page: int = TV_PAGE) -> list[dict]:
    """TV menyu sahifalari: har kategoriya — bir yoki bir necha sahifa (ko'p taomli kategoriya bo'linadi)."""
    pages = []
    for ci, c in enumerate(menu.get("categories") or []):
        items = [p for p in c.get("products") or [] if p.get("is_active", True)]
        if not items:
            continue
        chunks = [items[i:i + per_page] for i in range(0, len(items), per_page)]
        for k, chunk in enumerate(chunks):
            pages.append({"cat": c, "cat_index": ci, "items": chunk, "part": k + 1, "parts": len(chunks), "total": len(items)})
    return pages


@cache_page(30)
def menu_board(request):
    """TV rejimi: ekranni to'liq egallaydi (4K, Full HD, HD, vertikal TV), kategoriyalar avtomatik aylanadi (pult shart emas)."""
    ctx = _ctx(request)
    ctx["rotate"] = max(5, int(request.tenant.settings.get("menu_board_rotate_seconds", 12) or 12))
    ctx["pages"] = tv_pages(ctx["menu"])
    return render(request, "site/menu_board.html", ctx)


def miniapp(request):
    """Telegram Mini App (/tg/) — bot ichida ochiladigan menyu va savat. Buyurtma /api/v1/bot/miniapp/order ga ketadi."""
    if not request.tenant.module_enabled("telegram"):
        return render(request, "site/offline.html", status=404)
    from modules.telegram.services import conf
    ctx = _ctx(request)
    cfg = conf(request.tenant)
    ctx["rules"] = {k: cfg[k] for k in ("allow_delivery", "allow_pickup", "allow_dine_in", "delivery_fee", "free_delivery_from", "min_order")}
    return render(request, "site/miniapp.html", ctx)


def admin_spa(request, path: str = ""):
    """Boshqaruv paneli (Vue SPA). VITE_DEV=1 bo'lsa Vite dev-serverga ulanadi, aks holda build'ni beradi."""
    if settings.VITE_DEV:
        return render(request, "site/admin_dev.html", {"vite": settings.VITE_URL})
    built = settings.BASE_DIR / "website" / "static" / "admin" / "index.html"
    if built.exists():
        return HttpResponse(built.read_text(encoding="utf-8"))
    return HttpResponse("Admin build topilmadi: frontend'da `pnpm build` ni bajaring (yoki VITE_DEV=1).", status=503)


def kiosk(request, token: str):
    """v66: buyurtma kioski — zaldagi sensorli ekran. Havola paneldan beriladi (Savdo va xizmat → Kiosk)."""
    from modules.pos.kiosk import kiosk_device
    d = kiosk_device(token) if request.tenant.module_enabled("pos") else None
    site = SiteSettings.get()
    resp = render(request, "site/kiosk.html", {"device": d, "token": token, "site": site, "theme": site.theme, "tenant": request.tenant},
                  status=200 if d else 404)
    resp["X-Robots-Tag"] = "noindex"
    resp["Referrer-Policy"] = "no-referrer"
    return resp


def admin_sw(request):
    """v66: panel uchun service worker — internet uzilsa ham kassa ochiladi (ilova fayllari qurilmada saqlanadi)."""
    sw = settings.BASE_DIR / "website" / "static" / "admin" / "sw.js"
    body = sw.read_text(encoding="utf-8") if sw.exists() else "self.addEventListener('install', () => self.skipWaiting())"
    resp = HttpResponse(body, content_type="application/javascript; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    resp["Service-Worker-Allowed"] = "/"
    return resp


def manifest(request):
    """PWA manifest — sayt/Mini App telefonga o'rnatiladi; keyin Capacitor ilova shu konfiguratsiyani oladi."""
    site = SiteSettings.get()
    return JsonResponse({
        "name": site.title or request.tenant.name, "short_name": (site.title or request.tenant.name)[:12],
        "start_url": "/", "display": "standalone", "background_color": site.theme.get("bg", "#ffffff"),
        "theme_color": site.theme.get("primary", "#D9482B"),
        "icons": [{"src": site.logo.url, "sizes": "512x512", "type": "image/png"}] if site.logo else [],
    })


# ------------------------------------------------------------------ vakansiyalar (HR moduli)
def _bot_link(request, vid: int) -> str | None:
    if not request.tenant.module_enabled("telegram"):
        return None
    from modules.telegram.services import conf
    u = (conf(request.tenant).get("bot_username") or "").strip().lstrip("@")
    return f"https://t.me/{u}?start=job_{vid}" if u else None


def _media(v) -> dict:
    from modules.training.media import info
    return info(v.video_url) if v.video_url else {}


def vacancies(request):
    """/vacancies/ — ochiq vakansiyalar ro'yxati."""
    if not request.tenant.module_enabled("hr"):
        return render(request, "site/offline.html", status=404)
    from modules.hr import recruit
    from modules.hr.models import Vacancy, VacancyStatus
    ctx = _ctx(request)
    rows = [v for v in Vacancy.objects.filter(status=VacancyStatus.OPEN).select_related("branch") if recruit.is_open(v)]
    ctx["jobs"] = [{"v": v, "salary": recruit.salary_text(v), "employment": recruit.EMPLOYMENT.get(v.employment, "")} for v in rows]
    ctx["intro"] = (((request.tenant.settings or {}).get("modules") or {}).get("hr") or {}).get(
        "careers_intro", "Biz bilan ishlang: barqaror maosh, bepul ovqat, o'qitish va o'sish imkoniyati.")
    return render(request, "site/vacancies.html", ctx)


def vacancy(request, vid: int):
    """/vacancies/<id>/ — to'liq ma'lumot + ariza (Telegram bot yoki shu yerda forma)."""
    if not request.tenant.module_enabled("hr"):
        return render(request, "site/offline.html", status=404)
    from django.db.models import F

    from modules.hr import recruit
    from modules.hr.models import Vacancy
    v = Vacancy.objects.select_related("branch").filter(pk=vid).first()
    if v is None or not recruit.is_open(v):
        ctx = _ctx(request)
        ctx["closed"] = True
        return render(request, "site/vacancy.html", ctx, status=404 if v is None else 200)
    ctx = _ctx(request)
    ctx.update({"v": v, "salary": recruit.salary_text(v), "employment": recruit.EMPLOYMENT.get(v.employment, ""),
                "bot_link": _bot_link(request, v.pk), "media": _media(v), "questions": list(enumerate(v.questions or []))})
    if request.method == "POST":
        if request.POST.get("website"):                       # bot to'ldiradigan yashirin maydon (spam)
            ctx["sent"] = True
            return render(request, "site/vacancy.html", ctx)
        answers = [{"i": i, "a": request.POST.get(f"q{i}", "")} for i, _ in enumerate(v.questions or [])]
        by = request.POST.get("birth_year", "").strip()
        wh = [{"company": request.POST.get("prev_company", "").strip(), "position": request.POST.get("prev_position", "").strip(),
               "years": request.POST.get("prev_years", "").strip()}] if request.POST.get("prev_company", "").strip() else []
        photo = request.FILES.get("photo")
        if photo and (photo.size > 5 * 1024 * 1024 or not (photo.content_type or "").startswith("image/")):
            photo = None
        try:
            recruit.create_application(request.tenant, v, full_name=request.POST.get("full_name", ""), phone=request.POST.get("phone", ""),
                                       answers=answers, experience=request.POST.get("experience", ""), work_history=wh,
                                       birth_year=int(by) if by.isdigit() and 1950 < int(by) < 2012 else None,
                                       city=request.POST.get("city", ""), source="site", photo=photo)
            ctx["sent"] = True
        except ValueError as e:
            ctx["error"] = str(e)
            ctx["form"] = request.POST
    else:
        Vacancy.objects.filter(pk=v.pk).update(views=F("views") + 1)
    return render(request, "site/vacancy.html", ctx)


# ------------------------------------------------------------------ mehmon fikri (stoldagi QR)
FB_TEXT = {
    "uz": {"title": "Fikringiz biz uchun muhim", "lead": "Bir daqiqa vaqtingizni ajrating — xizmatimizni yaxshilashga yordam berasiz.",
           "overall": "Umumiy bahoyingiz", "detail": "Batafsil (ixtiyoriy)", "comment": "Nima yoqdi yoki nimani yaxshilashimiz kerak?",
           "name": "Ismingiz", "phone": "Telefon", "contact": "Xohlasangiz, aloqa qoldiring — rahbar o'zi bog'lanadi",
           "send": "Yuborish", "thanks": "Rahmat!", "thanks_good": "Bahoyingiz uchun rahmat. Sizni yana kutamiz.",
           "thanks_low": "Fikringiz rahbarga yetkazildi. Kamchilikni albatta tuzatamiz.", "review": "Xaritada ham sharh qoldirish",
           "home": "Taomnomani ko'rish", "gone": "Bu QR kod endi ishlamaydi", "gone_text": "Fikringizni xodimimizga aytishingiz mumkin.",
           "need": "Avval yulduzcha bilan baho qo'ying.", "many": "Fikringiz allaqachon qabul qilingan. Rahmat!",
           "aspects": {"food": "Taom", "service": "Xizmat", "clean": "Tozalik", "speed": "Tezlik"}},
    "ru": {"title": "Нам важно ваше мнение", "lead": "Уделите минуту — это поможет нам стать лучше.",
           "overall": "Общая оценка", "detail": "Подробнее (необязательно)", "comment": "Что понравилось или что нам улучшить?",
           "name": "Ваше имя", "phone": "Телефон", "contact": "Оставьте контакт, если хотите — руководитель свяжется с вами",
           "send": "Отправить", "thanks": "Спасибо!", "thanks_good": "Спасибо за оценку. Ждём вас снова.",
           "thanks_low": "Ваш отзыв передан руководителю. Мы обязательно исправимся.", "review": "Оставить отзыв на карте",
           "home": "Посмотреть меню", "gone": "Этот QR-код больше не работает", "gone_text": "Вы можете сказать своё мнение нашему сотруднику.",
           "need": "Сначала поставьте оценку звёздами.", "many": "Ваш отзыв уже принят. Спасибо!",
           "aspects": {"food": "Еда", "service": "Обслуживание", "clean": "Чистота", "speed": "Скорость"}},
    "en": {"title": "Your opinion matters", "lead": "Take a minute — it helps us get better.",
           "overall": "Overall rating", "detail": "Details (optional)", "comment": "What did you like, or what should we improve?",
           "name": "Your name", "phone": "Phone", "contact": "Leave a contact if you wish — the manager will get back to you",
           "send": "Send", "thanks": "Thank you!", "thanks_good": "Thanks for your rating. See you again.",
           "thanks_low": "Your feedback has been passed to the manager. We will fix it.", "review": "Leave a review on the map",
           "home": "See the menu", "gone": "This QR code no longer works", "gone_text": "You can tell your opinion to our staff.",
           "need": "Please rate with stars first.", "many": "Your feedback has already been received. Thank you!",
           "aspects": {"food": "Food", "service": "Service", "clean": "Cleanliness", "speed": "Speed"}},
}
FB_LIMIT = 6        # bir qurilmadan bir soatda


def feedback(request, token):
    """/f/<token>/ — stoldagi QR kod: mehmon baho va fikr qoldiradi (ro'yxatdan o'tmasdan)."""
    if not request.tenant.module_enabled("guest"):
        return render(request, "site/offline.html", status=404)
    from django.core.cache import cache

    from modules.guest import services as gs
    from modules.guest.models import ASPECTS, QrPoint
    ctx = _ctx(request)
    T = FB_TEXT.get(ctx["lang"], FB_TEXT["uz"])
    ctx.update({"T": T, "stars": [5, 4, 3, 2, 1]})
    p = QrPoint.objects.select_related("branch").filter(token=token, is_active=True, branch__deleted_at__isnull=True).first()
    if p is None:
        ctx["gone"] = True
        return render(request, "site/feedback.html", ctx, status=404)
    ctx.update({"point": p, "aspects": [(c, T["aspects"][c]) for c, _ in ASPECTS]})
    if request.method == "POST":
        if request.POST.get("website"):                       # bot to'ldiradigan yashirin maydon (spam)
            ctx["sent"] = True
            return render(request, "site/feedback.html", ctx)
        try:
            rating = int(request.POST.get("rating") or 0)
        except ValueError:
            rating = 0
        ctx["form"] = {k: request.POST.get(k, "") for k in ("comment", "name", "phone")}
        if not 1 <= rating <= 5:
            ctx["error"] = T["need"]
            return render(request, "site/feedback.html", ctx)
        ip = (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip() or request.META.get("REMOTE_ADDR") or "-"
        key = f"guestfb:{request.tenant.schema_name}:{ip}"
        n = cache.get(key, 0)
        if n >= FB_LIMIT:
            ctx.update({"sent": True, "many": True})
            return render(request, "site/feedback.html", ctx)
        cache.set(key, n + 1, 3600)
        gs.submit(request.tenant, rating=rating, point=p, aspects={c: request.POST.get(f"a_{c}") for c, _ in ASPECTS},
                  comment=request.POST.get("comment", ""), name=request.POST.get("name", ""), phone=request.POST.get("phone", ""))
        ctx.update({"sent": True, "good": rating >= 4, "review_url": gs.conf(request.tenant).get("review_url", "") if rating >= 4 else ""})
    return render(request, "site/feedback.html", ctx)
