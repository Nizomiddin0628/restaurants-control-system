"""
Demo: «Navro'z milliy taomlar» — har filialda haqiqiy smena tarkibi (filial menejeri, smena menejeri, 2 kassir, oshpazlar, ofitsiantlar,
tozalovchi), ertalabki/kechki smenalar jadvali, ish joylari, tanaffuslar, kelmaganlik sabablari, kunlik smena topshirish dalolatlari.
`live_now` jonli demoda har 5 daqiqada chaqiriladi (public/live.py). Haqiqiy restoranlarga tegmaydi.
"""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from core.models import Branch, Membership, Role, User
from modules.hr.models import Attendance, Employee, Position, ShiftFeedback, ShiftPlan

from . import services as svc
from .models import Absence, Break, Duty, Handover, HandoverKind, HandoverStatus, StationKind

M, D, E, F = (time(8), time(16)), (time(10), time(19)), (time(15), time(23)), (time(9), time(18))
# (filial tartibi, ism, telefon, lavozim, rol yoki None)
STAFF = [
    (0, "Sevara Mirzayeva", "+998901121001", "Smena menejeri", "shift_manager"), (0, "Dildora Xolmatova", "+998901121002", "Kassir", "cashier"),
    (0, "Behruz Sattorov", "+998901121003", "Oshpaz", "cook"), (0, "Murod Abdullayev", "+998901121004", "Oshpaz yordamchisi", "cook"),
    (0, "Lola Karimova", "+998901121005", "Ofitsiant", "waiter"), (0, "Shohruh Ismoilov", "+998901121006", "Ofitsiant", "waiter"),
    (0, "Mohira Yo'ldosheva", "+998901121007", "Tozalovchi", None), (0, "Feruza Qodirova", "+998901121008", "Call-operator", "cashier"),
    (1, "Jamshid Rahimov", "+998901122001", "Smena menejeri", "shift_manager"), (1, "Nilufar Saidova", "+998901122002", "Kassir", "cashier"),
    (1, "Akmal Jo'rayev", "+998901122003", "Oshpaz", "cook"), (1, "Sherali Tojiyev", "+998901122004", "Oshpaz yordamchisi", "cook"),
    (1, "Zuhra Nematova", "+998901122005", "Ofitsiant", "waiter"), (1, "Doniyor Hasanov", "+998901122006", "Ofitsiant", "waiter"),
    (1, "Gavhar Umarova", "+998901122007", "Tozalovchi", None),
    (2, "Bahrom Olimov", "+998901123001", "Smena menejeri", "shift_manager"), (2, "Madina Sobirova", "+998901123002", "Kassir", "cashier"),
    (2, "Nargiza Komilova", "+998901123003", "Kassir", "cashier"), (2, "Sanjar Xudoyberdiyev", "+998901123004", "Oshpaz", "cook"),
    (2, "Ilhom Nosirov", "+998901123005", "Oshpaz yordamchisi", "cook"), (2, "Kamola Rajabova", "+998901123006", "Ofitsiant", "waiter"),
    (2, "Jasurbek Yusupov", "+998901123007", "Ofitsiant", "waiter"), (2, "Ra'no Tursunova", "+998901123008", "Tozalovchi", None),
]
POS = {"Smena menejeri": ("Boshqaruv", "monthly", 4_500_000), "Kassir": ("Kassa", "shift", 150_000), "Oshpaz": ("Oshxona", "monthly", 4_500_000),
       "Oshpaz yordamchisi": ("Oshxona", "monthly", 3_000_000), "Ofitsiant": ("Zal va servis", "hourly", 16_000),
       "Tozalovchi": ("Tozalik va texnik", "monthly", 2_500_000), "Call-operator": ("Zal va servis", "monthly", 3_200_000),
       "Kuryer": ("Yetkazib berish", "shift", 120_000)}
NOTES_CHANGE = ["Tushlik payti tirband bo'ldi: 13:00–14:00 da 40 dan ortiq chek.", "Kunduzgi smena tinch o'tdi.", "Ertaga 18:00 ga banket buyurtmasi olindi (24 kishi).",
                "Bitta mijoz shikoyati bo'ldi — hal qilindi, desert sovg'a qilindi.", "Yetkazishda 2 ta kechikish bo'ldi, kuryer yetmadi.", "Ombordan go'sht qabul qilindi, sifati yaxshi."]
NEXT = ["20:00 dagi 12 kishilik bronni tekshiring.", "Somsa xamiri kam — 17:00 gacha qorib qo'ying.", "Muzlatgich haroratini kuzating, kechqurun yana yozing.",
        "Kassada maydalar kam — maydalab qo'ying.", "Kechqurun yetkazish ko'p bo'ladi, kuryerlarni ushlab turing.", ""]
CLOSE_NOTES = ["Kun yaxshi yopildi, kassa sanaldi.", "Oxirgi mijoz 22:50 da ketdi, zal yig'ishtirildi.", "Oshxona tozalandi, gaz va suv yopildi.",
               "Kechki smena tirband bo'ldi, hammasi vaqtida yopildi."]
PROBLEMS = {"kitchen": "Fritur filtri almashtirilishi kerak", "hall": "Hojatxonada sovun tugadi — ombordan olindi", "stop": "Lag'mon stop-listga qo'yildi — go'sht kam",
            "prep": "Somsa uchun piyoz to'g'ralmagan", "cash": "Kassada 15 000 so'm kam chiqdi — yozib qo'yildi", "keys": "Ombor kaliti filial menejerida qoldi"}
ACCEPT_NOTES = ["", "", "", "Qabul qildim, muzlatgichni o'zim tekshiraman.", "Kamchilik bo'yicha vazifa ochdim."]


def _branches() -> list[Branch]:
    return list(Branch.objects.filter(deleted_at__isnull=True, is_active=True).order_by("id")[:3])


KIND_OFF = {StationKind.CASH: 0, StationKind.KITCHEN: 1, StationKind.HALL: 4, StationKind.DELIVERY: 5, StationKind.CLEAN: 6}


def _flag(e: Employee) -> bool:
    n = ((e.position.name if e.position else "") or "").lower()
    return "smena" in n or "yordamchi" in n


def pattern(e: Employee, day: date) -> tuple[time, time] | None:
    """Odatiy jadval: ertalabki (08–16) va kechki (15–23) smenalar haftalab almashadi, har kimga haftada bir kun dam.
    Bir guruhdagilarning dam kuni har xil; sherigi dam olgan kuni kassir/oshpaz uzun smenada ishlaydi."""
    wd, wk = day.weekday(), day.isocalendar()[1]
    if not e.branch_id:                                    # ofis xodimlari
        return None if wd >= 5 else F
    name = ((e.position.name if e.position else "") or "").lower()
    k = svc.kind_of(e)
    if k == StationKind.LEAD:
        if "smena" in name:
            return None if wd == 2 else ((time(10), time(23)) if wd == 6 else (time(14), time(23)))
        return None if wd == 6 else ((time(12), time(23)) if wd == 2 else F)
    fl = _flag(e)
    group = sorted(x.pk for x in Employee.objects.filter(is_active=True, branch_id=e.branch_id).select_related("position")
                   if svc.kind_of(x) == k and _flag(x) == fl)
    i = group.index(e.pk) if e.pk in group else 0
    def off(j: int) -> int:
        return (e.branch_id * 2 + KIND_OFF.get(k, 3) + j * 3 + (2 if fl else 0)) % 7
    if wd == off(i):
        return None
    partner_off = any(wd == off(j) for j in range(len(group)) if j != i)
    if k == StationKind.CASH:
        return (time(9), time(22)) if partner_off else (M if (i + wk) % 2 == 0 else E)
    if k == StationKind.KITCHEN:
        if fl:                                             # oshpaz yordamchisi: tushlik va kechki tirbandlik
            return (time(12), time(21))
        return (time(10), time(23)) if partner_off else (M if (i + wk) % 2 == 0 else E)
    if k == StationKind.HALL:
        return [D, E, (time(12), time(21))][(i + wk) % 3]
    if k == StationKind.DELIVERY:
        return (time(11), time(20)) if "kuryer" in name else D
    if k == StationKind.CLEAN:
        return M
    return F


def _pos(name: str) -> Position:
    dep, st, rate = POS.get(name, ("Boshqa", "monthly", 3_000_000))
    p, _ = Position.objects.get_or_create(name=name, defaults={"department": dep, "default_salary_type": st, "default_rate": rate, "sort_order": 30})
    return p


def extra_staff() -> int:
    """Har filialga smena tarkibi (bir marta). Smena menejerlari o'z filialini ko'radi."""
    br = _branches()
    if not br or User.objects.filter(phone=STAFF[0][2]).exists():
        return 0
    n = 0
    today = timezone.localdate()
    rnd = random.Random(61)
    for bi, name, phone, pos, role in STAFF:
        if bi >= len(br):
            continue
        b = br[bi]
        u = User.objects.create_user(phone, full_name=name)
        if role:
            r = Role.objects.filter(code=role).first()
            if r:
                m = Membership.objects.create(user=u, role=r)
                m.branches.set([b])
        p = _pos(pos)
        Employee.objects.create(user=u, position=p, branch=b, salary_type=p.default_salary_type, rate=p.default_rate,
                                hire_date=today - timedelta(days=rnd.randint(60, 900)))
        n += 1
    e = Employee.objects.filter(user__phone="+998901110016").first()        # demo kuryer
    if e:
        e.position = _pos("Kuryer")
        e.save(update_fields=["position"])
    return n


def _close_at(sp: ShiftPlan) -> tuple[datetime, datetime]:
    return svc.span(sp.date, sp.start, sp.end)


def history(tenant, days: int = 30) -> int:
    """Jadvalni namunaga keltiradi: bugundan oldinga — odatiy jadval; o'tgan kunlar — yangi xodimlar uchun reja va davomat,
    hammaga tanaffuslar, kelmaganlik sabablari va kayfiyat. Bugungi davomat qayta yoziladi (public/demo_fill chaqiradi)."""
    today = timezone.localdate()
    now = timezone.now()
    emps = list(Employee.objects.filter(is_active=True).select_related("position", "branch", "user"))
    ShiftPlan.objects.filter(employee__in=emps, date__gte=today).delete()
    Attendance.objects.filter(employee__in=emps, check_in__date=today).delete()
    for e in emps:
        for k in range(0, 14):
            d = today + timedelta(days=k)
            p = pattern(e, d)
            if p:
                ShiftPlan.objects.create(employee=e, branch=e.branch, date=d, start=p[0], end=p[1])
    made = 0
    for e in emps:
        r = random.Random(f"hist:{e.pk}")
        fresh = not Attendance.objects.filter(employee=e, check_in__date__lt=today).exists()
        for k in range(days, 0, -1):
            d = today - timedelta(days=k)
            if fresh:                                      # davomati yo'q xodim: o'tgan kunlar rejasi va davomati
                if d < e.hire_date:
                    continue
                # eski xodimning o'sha kunga rejasi bo'lishi mumkin (jonli demo hali yurmagan server) — ustiga yangisini yaratmaymiz
                sp = ShiftPlan.objects.filter(employee=e, date=d).order_by("start").first()
                if sp is None:
                    p = pattern(e, d)
                    if not p:
                        continue
                    sp = ShiftPlan.objects.create(employee=e, branch=e.branch, date=d, start=p[0], end=p[1])
                a0, b0 = _close_at(sp)
                if r.random() < 0.035:
                    Duty.objects.get_or_create(employee=e, date=d, defaults={"branch": e.branch, "absence": r.choice([Absence.SICK, Absence.SICK, Absence.NOSHOW])})
                    continue
                late = r.choice([0] * 20 + [4, 8, 15])
                cin = a0 + timedelta(minutes=late if late else -r.randint(0, 8))
                a = Attendance.objects.create(employee=e, branch=e.branch, check_in=cin, check_out=b0 + timedelta(minutes=r.randint(-4, 18)),
                                              late_minutes=late, source=r.choice(["telegram", "telegram", "pos", "panel"]))
                if r.random() < 0.55:
                    ShiftFeedback.objects.create(employee=e, attendance=a, date=d, mood=r.choices([4, 3, 2, 1], weights=[50, 35, 11, 4])[0],
                                                 created_at=a.check_out)
                made += 1
            else:                                          # eski xodim: kelmagan kunlariga sabab
                sp = ShiftPlan.objects.filter(employee=e, date=d).first()
                if sp and not Attendance.objects.filter(employee=e, check_in__date=d).exists():
                    Duty.objects.get_or_create(employee=e, date=d, defaults={"branch": e.branch, "absence": r.choice([Absence.SICK, Absence.LEAVE, Absence.NOSHOW])})
        # tanaffuslar: 6 soatdan uzun smenalarda bitta 20–35 daqiqalik
        for a in Attendance.objects.filter(employee=e, check_in__date__gte=today - timedelta(days=days), check_in__date__lt=today, check_out__isnull=False):
            if (a.check_out - a.check_in) < timedelta(hours=6) or Break.objects.filter(employee=e, date=timezone.localtime(a.check_in).date()).exists():
                continue
            st = a.check_in + timedelta(minutes=r.randint(200, 300))
            Break.objects.create(employee=e, date=timezone.localtime(a.check_in).date(), started_at=st, ended_at=st + timedelta(minutes=r.randint(20, 35)))
    del now
    return made


def _leads(b: Branch) -> tuple[User | None, User | None]:
    emps = list(Employee.objects.filter(is_active=True, branch=b).select_related("position", "user"))
    mgr = next((x.user for x in emps if x.position and x.position.name == "Filial menejeri"), None)
    sm = next((x.user for x in emps if x.position and x.position.name == "Smena menejeri"), None)
    return mgr, sm


def _handover(tenant, b: Branch, day: date, kind: str, at: datetime, frm: User, to: User, now: datetime, rnd) -> None:
    if Handover.objects.filter(branch=b, date=day, kind=kind).exists():
        return
    items = svc.default_items()
    for it in items:
        it["ok"] = True
    if rnd.random() < 0.22:
        it = rnd.choice(items)
        it["ok"], it["note"] = False, PROBLEMS.get(it["code"], "Kamchilik bor")
    note = rnd.choice(NOTES_CHANGE if kind == HandoverKind.CHANGE else CLOSE_NOTES)
    h = Handover.objects.create(branch=b, date=day, kind=kind, from_user=frm, to_user=to, items=items, note=note,
                                next_note=rnd.choice(NEXT) if kind == HandoverKind.CHANGE else "", status=HandoverStatus.SENT, sent_at=at,
                                snapshot=svc.snapshot(tenant, b, at))
    Handover.objects.filter(pk=h.pk).update(created_at=at)
    _accept(h, now, rnd)


def _accept(h: Handover, now: datetime, rnd) -> None:
    """Demo: smena almashuvi ~15–30 daqiqada, kunni yopish — ertasi kuni ertalab qabul qilinadi."""
    if h.status != HandoverStatus.SENT or not h.sent_at:
        return
    if h.kind == HandoverKind.CHANGE:
        at = h.sent_at + timedelta(minutes=15 + h.pk % 16)
    else:
        at = svc.aware(h.date + timedelta(days=1), time(9, 2 + h.pk % 9))
    if at <= now:
        h.status, h.accepted_at, h.accept_note = HandoverStatus.ACCEPTED, at, rnd.choice(ACCEPT_NOTES)
        h.save(update_fields=["status", "accepted_at", "accept_note", "updated_at"])


def live_now(tenant, since: datetime, now: datetime, rnd=None) -> int:
    """Har tick: bugungi tanaffuslar, kelmaganlar sababi, kunlik topshirish dalolatlari va ularni qabul qilish."""
    rnd = rnd or random.Random(f"{tenant.schema_name}:shift:{now:%Y%m%d%H%M}")
    today = timezone.localtime(now).date()
    made = 0
    for b in _branches():
        svc.ensure_stations(b)
    # tanaffus: ishdagi xodim 3,5–4,5 soatdan keyin 20–30 daqiqaga chiqadi
    for a in Attendance.objects.filter(check_out__isnull=True, check_in__date=today, employee__is_active=True).select_related("employee"):
        r = random.Random(f"brk:{a.pk}")
        st = a.check_in + timedelta(minutes=r.randint(210, 270))
        if st > now or Break.objects.filter(employee=a.employee, date=today).exists():
            continue
        end = st + timedelta(minutes=r.randint(20, 30))
        Break.objects.create(employee=a.employee, date=today, started_at=st, ended_at=end if end <= now else None)
        made += 1
    Break.objects.filter(ended_at__isnull=True, date=today).exclude(employee__attendance__check_out__isnull=True).update(ended_at=now)
    for b in Break.objects.filter(ended_at__isnull=True, date__lt=today):
        b.ended_at = b.started_at + timedelta(minutes=25)
        b.save(update_fields=["ended_at"])
    for b in Break.objects.filter(ended_at__isnull=True, date=today):
        if b.started_at + timedelta(minutes=20 + b.pk % 11) <= now:
            b.ended_at = b.started_at + timedelta(minutes=20 + b.pk % 11)
            b.save(update_fields=["ended_at"])
    # kelmaganlar: smena boshlanib 60 daqiqa o'tdi, kelmadi — sabab yoziladi (rahbar qo'ng'iroq qilgandek)
    cfg = svc.conf(tenant)
    for sp in ShiftPlan.objects.filter(date=today, employee__is_active=True).select_related("employee"):
        a0, _ = svc.span(today, sp.start, sp.end)
        if a0 + timedelta(minutes=cfg["absent_after_min"]) > now or Attendance.objects.filter(employee=sp.employee, check_in__date=today).exists():
            continue
        d = svc.duty(sp.employee, today)
        if not d.absence:
            d.absence = random.Random(f"abs:{sp.pk}").choice([Absence.SICK, Absence.SICK, Absence.NOSHOW])
            d.save(update_fields=["absence", "updated_at"])
    # topshirish dalolatlari: 15:20 — smena almashuvi, 23:10 — kunni yopish
    day = max(timezone.localtime(since).date(), today - timedelta(days=14))
    while day <= today:
        for b in _branches():
            mgr, sm = _leads(b)
            if not mgr or not sm:
                continue
            r = random.Random(f"ho:{b.pk}:{day}")
            ch = svc.aware(day, time(15, 14 + r.randint(0, 14)))
            if ch <= now and day.weekday() not in (2, 6):         # chorshanba — smena menejeri dam; yakshanba — filial menejeri dam
                _handover(tenant, b, day, HandoverKind.CHANGE, ch, mgr, sm, now, r)
            cl = svc.aware(day, time(23, 4 + r.randint(0, 12)))
            if cl <= now and day.weekday() != 2:
                _handover(tenant, b, day, HandoverKind.CLOSE, cl, sm, mgr, now, r)
        day += timedelta(days=1)
    for h in Handover.objects.filter(status=HandoverStatus.SENT, date__gte=today - timedelta(days=2)):
        _accept(h, now, rnd)
    return made
