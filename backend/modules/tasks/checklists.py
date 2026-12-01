"""
Chek-listlar — kundalik nazorat: ochilish, yopilish, tozalik, sifat, xavfsizlik.

    Shablon (bandlar, jadval, muddat, kim bajaradi, filiallar)
      → har filial uchun har kuni bitta chek-list (ChecklistRun) o'zi ochiladi
      → xodim telefonda bandlarni belgilaydi: «Bajarildi» (kerak bo'lsa rasm bilan) yoki «Muammo» (izoh)
      → muammodan bir tugma bilan vazifa ochiladi; muddat o'tsa — mas'ulga Telegram xabar.

Chek-listlar Kanban doskaga tushmaydi (kuniga o'nlab bo'ladi) — alohida «Chek-listlar» sahifasida yuritiladi.
Kunlik chek-listlar kimdir sahifani ochganda va server har 5 daqiqada (tick) tekshirganda yaratiladi.
"""
from __future__ import annotations

import logging
from datetime import date as date_cls
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from core.models import Branch, User

from .models import ChecklistItem, ChecklistKind, ChecklistRun, ChecklistRunItem, ChecklistTemplate, Freq

log = logging.getLogger(__name__)

KIND_ICON = {"opening": "🌅", "closing": "🌙", "cleaning": "🧽", "quality": "⭐", "safety": "🛡️", "other": "📋"}
WD = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"]

# Tayyor shablonlar: kod → (nomi, turi, tavsif, jadval, muddat, rollar, bandlar). Band: "# " — sarlavha, "📷 " — rasm majburiy.
PRESETS: list[dict] = [
    {"code": "opening", "name": "Smena ochilish chek-listi", "kind": "opening", "description": "Restoran mehmonlarni qabul qilishga tayyormi",
     "freq": "daily", "weekdays": [], "due": "09:30", "roles": ["manager"], "items": [
         "# Zal va kirish",
         "📷 Kirish eshigi, vitrina va zal toza",
         "Stol va stullar joyida, menyular toza",
         "Hojatxonada sovun, qog'oz va sochiq bor",
         "# Oshxona",
         "📷 Sovutgich va muzlatgich harorati jurnalga yozildi (+1…+4 °C, −18 °C)",
         "Mahsulotlar yorlig'i va muddati tekshirildi",
         "Stop-list yangilandi",
         "# Kassa va jamoa",
         "Kassa smenasi ochildi, maydalar yetarli",
         "Xodimlar formada, 10 daqiqalik yig'ilish o'tkazildi",
     ]},
    {"code": "hall", "name": "Zal tayyorligi", "kind": "opening", "description": "Ofitsiantlar: zal mehmonlarni kutib olishga tayyor",
     "freq": "daily", "weekdays": [], "due": "10:00", "roles": ["waiter"], "items": [
         "📷 Stollar artildi va servirovka qilindi",
         "Tuz, murch, salfetka va tish kovlagich to'ldirildi",
         "Menyular toza, bugungi stop-list bilan tanishildi",
         "Zal harorati, yorug'lik va musiqa sozlandi",
         "Bolalar stuli va qo'shimcha stollar joyida",
     ]},
    {"code": "kitchen", "name": "Oshxona tozaligi", "kind": "cleaning", "description": "Kun o'rtasidagi tozalash",
     "freq": "daily", "weekdays": [], "due": "15:00", "roles": ["cook"], "items": [
         "Ish stollari va taxtalar dezinfeksiya qilindi",
         "📷 Pol va lavabolar yuvildi",
         "Plita, gril va fritur atrofi tozalandi",
         "Axlat chiqarildi, chelaklar yuvildi",
         "Tozalash jurnali to'ldirildi",
     ]},
    {"code": "quality", "name": "Sifat nazorati", "kind": "quality", "description": "Taom ko'rinishi, og'irligi va chiqish vaqti",
     "freq": "daily", "weekdays": [], "due": "13:30", "roles": ["manager", "cook"], "items": [
         "📷 3 ta taomning ko'rinishi va og'irligi tex-kartaga mos",
         "Taom chiqish vaqti me'yorda (15 daqiqagacha)",
         "Issiq taom issiq, sovuq taom sovuq beriladi",
         "Sous va ichimliklar ta'mi standartga mos",
         "2 ta mehmondan fikri so'raldi",
     ]},
    {"code": "closing", "name": "Smena yopilish chek-listi", "kind": "closing", "description": "Restoranni xavfsiz yopish",
     "freq": "daily", "weekdays": [], "due": "23:30", "roles": ["manager"], "items": [
         "# Kassa",
         "Ochiq buyurtma qolmadi",
         "Kassa yopildi, pul seyfga qo'yildi",
         "# Oshxona",
         "📷 Plita, gaz va elektr jihozlari o'chirildi",
         "Muzlatgich eshiklari yopiq, mahsulotlar yopib qo'yildi",
         "Kunlik qoldiq va hisobdan chiqarish yozildi",
         "# Zal",
         "📷 Zal va oshxona tozalandi",
         "Eshik va derazalar yopildi, signalizatsiya yoqildi",
     ]},
    {"code": "deep", "name": "Haftalik chuqur tozalash", "kind": "cleaning", "description": "Haftada bir marta: vytyajka, muzlatgich ichi, ombor",
     "freq": "weekly", "weekdays": [0], "due": "18:00", "roles": ["cook"], "items": [
         "📷 Vytyajka filtrlari yuvildi",
         "Muzlatgich va sovutgich ichi yuvildi",
         "Ombor tokchalari tozalandi, muddati o'tgan mahsulot yo'q",
         "Zararkunanda izlari tekshirildi",
     ]},
    {"code": "safety", "name": "Xavfsizlik tekshiruvi", "kind": "safety", "description": "Haftada bir: yong'in, elektr, birinchi yordam",
     "freq": "weekly", "weekdays": [4], "due": "12:00", "roles": ["manager"], "items": [
         "O't o'chirgichlar joyida, muddati o'tmagan",
         "Evakuatsiya yo'li va chiqish eshiklari bo'sh",
         "Birinchi yordam qutisi to'liq",
         "Ochiq sim va nosoz rozetka yo'q",
     ]},
]
PRESET_BY_CODE = {p["code"]: p for p in PRESETS}


# ------------------------------------------------------------------ kim bajaradi
def user_roles(user: User) -> set[str]:
    return set(user.memberships.filter(is_active=True).values_list("role__code", flat=True))


def user_position(user: User) -> int | None:
    try:
        from modules.hr.models import Employee
        return Employee.objects.filter(user=user).values_list("position_id", flat=True).first()
    except Exception:  # hr moduli bo'lmasa
        return None


def performs(t: ChecklistTemplate | ChecklistRun, user: User, roles: set[str] | None = None, pos: int | None = -1) -> bool:
    """Xodim shu chek-listni bajaradiganlar qatoridami. Hech kim tanlanmagan bo'lsa — filialdagi hamma xodim (egasidan tashqari)."""
    t = t.template if isinstance(t, ChecklistRun) else t
    if t is None:
        return False
    if str(user.pk) in [str(x) for x in (t.user_ids or [])]:
        return True
    roles = user_roles(user) if roles is None else roles
    if not roles or roles <= {"owner", "general_manager"}:
        return False
    if not t.roles and not t.positions and not t.user_ids:
        return True
    if t.roles and roles & set(t.roles):
        return True
    if t.positions:
        pid = user_position(user) if pos == -1 else pos
        return bool(pid) and pid in [int(x) for x in t.positions]
    return False


def branches(user: User | None = None) -> list[Branch]:
    qs = Branch.objects.filter(deleted_at__isnull=True).order_by("id")
    if user is not None:
        scope = user.branch_scope()
        if scope is not None:
            qs = qs.filter(pk__in=scope)
    return list(qs)


# ------------------------------------------------------------------ jadval
def due_on(t: ChecklistTemplate, day: date_cls) -> bool:
    if not t.is_active:
        return False
    if t.freq == Freq.WEEKLY:
        return day.weekday() in (t.weekdays or [0])
    if t.freq == Freq.MONTHLY:
        return day.day == min(max(t.day_of_month or 1, 1), 28)
    return True


def schedule_text(t: ChecklistTemplate) -> str:
    hm = t.due_time.strftime("%H:%M") if t.due_time else ""
    if t.freq == Freq.WEEKLY:
        return f"Har hafta: {', '.join(WD[d] for d in sorted(t.weekdays or [0]))} · {hm} gacha"
    if t.freq == Freq.MONTHLY:
        return f"Har oy {t.day_of_month}-kuni · {hm} gacha"
    return f"Har kuni · {hm} gacha"


def _due_at(day: date_cls, hm: time) -> datetime:
    return timezone.make_aware(datetime.combine(day, hm), timezone.get_current_timezone())


def _copy_items(run: ChecklistRun, t: ChecklistTemplate) -> None:
    ChecklistRunItem.objects.bulk_create([
        ChecklistRunItem(run=run, text=i.text, is_heading=i.is_heading, photo_required=i.photo_required, standard_id=i.standard_id, sort_order=k)
        for k, i in enumerate(t.items.all())])
    recount(run, save=True)


def ensure_day(day: date_cls | None = None) -> int:
    """Shu kun uchun jadvali to'g'ri keladigan har shablon × filialga chek-list ochadi (bor bo'lsa — tegmaydi).
    Hali hech kim boshlamagan chek-list shablon o'zgarganda yangilanadi; o'chirilgan shablonnikilari olib tashlanadi."""
    day = day or timezone.localdate()
    all_b = branches()
    made = 0
    templates = list(ChecklistTemplate.objects.prefetch_related("items"))
    have = {(r.template_id, r.branch_id): r for r in ChecklistRun.objects.filter(date=day, template__in=templates)}
    with transaction.atomic():
        for t in templates:
            bs = [b for b in all_b if not t.branch_ids or b.pk in t.branch_ids]
            if not due_on(t, day):
                for r in [r for (tid, _), r in have.items() if tid == t.pk and not r.started_at]:
                    r.delete()
                continue
            for b in bs:
                r = have.get((t.pk, b.pk))
                if r is None:
                    r, created = ChecklistRun.objects.get_or_create(template=t, branch=b, date=day, defaults={
                        "name": t.name, "kind": t.kind, "due_at": _due_at(day, t.due_time)})
                    if created:
                        _copy_items(r, t)
                        made += 1
                elif not r.started_at and t.updated_at > r.created_at:
                    r.items.all().delete()
                    r.name, r.kind, r.due_at = t.name, t.kind, _due_at(day, t.due_time)
                    r.save()
                    _copy_items(r, t)
            for (tid, bid), r in have.items():          # shablondan olib tashlangan filial
                if tid == t.pk and not r.started_at and t.branch_ids and bid not in t.branch_ids:
                    r.delete()
    return made


def touch(t: ChecklistTemplate) -> None:
    """Shablon saqlangach: bugungi hali boshlanmagan chek-listlar darhol yangilansin."""
    ChecklistTemplate.objects.filter(pk=t.pk).update(updated_at=timezone.now())
    ensure_day()


# ------------------------------------------------------------------ holat
def recount(run: ChecklistRun, by: User | None = None, save: bool = True) -> ChecklistRun:
    states = list(run.items.filter(is_heading=False).values_list("state", flat=True))
    run.total, run.done, run.problems = len(states), states.count("done"), states.count("problem")
    marked = run.done + run.problems
    if marked and not run.started_at:
        run.started_at = timezone.now()
    if run.total and marked == run.total:
        if not run.completed_at:
            run.completed_at, run.completed_by = timezone.now(), by
    else:
        run.completed_at, run.completed_by = None, None
    if save:
        run.save()
    return run


def status(run: ChecklistRun, now: datetime | None = None) -> str:
    """done — bajarildi, late_done — kechikib bajarildi, overdue — muddati o'tdi, progress — bajarilmoqda, todo — boshlanmagan."""
    now = now or timezone.now()
    if run.completed_at:
        return "late_done" if run.completed_at > run.due_at else "done"
    if run.due_at < now:
        return "overdue"
    return "progress" if run.started_at else "todo"


def percent(run: ChecklistRun) -> int:
    return round(100 * run.done / run.total) if run.total else 0


def can_mark(run: ChecklistRun, user: User) -> bool:
    """Bugungi (yoki kechagi — yarim tundan keyin yopilgan smena) chek-listni: bajaruvchi yoki shu filial rahbari belgilaydi."""
    today = timezone.localdate()
    if run.date > today or run.date < today - timedelta(days=1):
        return False
    scope = user.branch_scope()
    if scope is not None and run.branch_id not in scope:
        return False
    return user.has_perm_code("tasks.view_all") or performs(run, user)


# ------------------------------------------------------------------ shablonlar
def add_preset(code: str, responsible: User | None = None) -> tuple[ChecklistTemplate, bool]:
    p = PRESET_BY_CODE[code]
    t = ChecklistTemplate.objects.filter(name=p["name"], is_active=True).first()
    if t:
        return t, False
    hh, mm = map(int, p["due"].split(":"))
    t = ChecklistTemplate.objects.create(name=p["name"], kind=p["kind"], description=p["description"], freq=p["freq"], weekdays=p["weekdays"],
                                         due_time=time(hh, mm), roles=p["roles"], responsible=responsible,
                                         sort_order=ChecklistTemplate.objects.count())
    rows = []
    for k, line in enumerate(p["items"]):
        head, photo = line.startswith("# "), line.startswith("📷 ")
        rows.append(ChecklistItem(template=t, text=line[2:].strip() if head or photo else line, is_heading=head, photo_required=photo, sort_order=k))
    ChecklistItem.objects.bulk_create(rows)
    return t, True


# ------------------------------------------------------------------ kechikish xabari (server tick)
def alert_overdue(tenant=None) -> int:
    """Muddati o'tgan, bajarilmagan chek-listlar — mas'ulga bitta xabarda (har chek-list bo'yicha bir marta)."""
    now = timezone.now()
    runs = list(ChecklistRun.objects.filter(completed_at__isnull=True, alerted_at__isnull=True, due_at__lt=now,
                                            date__gte=timezone.localdate() - timedelta(days=1))
                .select_related("template__responsible", "branch"))
    per: dict = {}
    for r in runs:
        u = r.template.responsible if r.template_id else None
        if u and u.telegram_id:
            per.setdefault(u.pk, (u, []))[1].append(r)
    sent = 0
    for u, rs in per.values():
        lines = [f"• {r.name} — {r.branch.name if r.branch_id else ''} ({timezone.localtime(r.due_at):%H:%M} gacha edi, {percent(r)}%)" for r in rs]
        try:
            from integrations.telegram import send_message
            if send_message(u.telegram_id, "⏰ <b>Chek-list vaqtida bajarilmadi</b>\n" + "\n".join(lines[:15]) + "\n\nPanel → Chek-listlar"):
                sent += 1
        except Exception:  # xabar ketmasa ham ish to'xtamasin
            log.exception("chek-list xabari yuborilmadi")
    ChecklistRun.objects.filter(pk__in=[r.pk for r in runs]).update(alerted_at=now)
    return sent


KINDS = [{"value": k.value, "label": k.label, "icon": KIND_ICON[k.value]} for k in ChecklistKind]
