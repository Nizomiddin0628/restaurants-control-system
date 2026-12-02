"""Smena boshqaruvi: bugungi holat (keldi, kechikmoqda, kelmadi, tanaffus, ketdi), joy va o'rinbosar, hafta jadvali va qamrov,
smena topshirish-qabul qilish (bandlar, faqat qabul qiluvchi), davomat hisoboti, kechikish xabari, filial bo'yicha ruxsat."""
from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"
B = "/api/v1/shift"


def _user(phone, name, role_code, branch=None):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    role = Role.objects.filter(code=role_code).first()
    if role is None:                                   # test restoranida yangi rol hali yo'q bo'lishi mumkin
        role = Role.objects.create(code=role_code, name=role_code, permissions=["shift.*", "hr.view"], is_system=True, level=30)
    m, _ = Membership.objects.get_or_create(user=u, role=role)
    if branch is not None:
        m.branches.set([branch])
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


def _emp(u, branch, pos_name, dep):
    from modules.hr.models import Employee, Position
    p, _ = Position.objects.get_or_create(name=pos_name, defaults={"department": dep})
    return Employee.objects.create(user=u, branch=branch, position=p)


def _at(h, m=0, days=0):
    return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=days), time(h, m)))


@pytest.fixture
def setup(api, tenant):
    from core.models import Branch
    from modules.hr.models import Attendance, ShiftPlan
    from public.services import set_modules
    with schema_context("lazzat"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "hr", "shift"}))
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Ikkinchi filial", defaults={"address": "Sergeli"})
        sm, hsm = _user("+998900006201", "Sevara Smena", "shift_manager", b1)
        cook_u, hc = _user("+998900006202", "Oshpaz Ali", "cook", b1)
        cash_u, _ = _user("+998900006203", "Kassir Vali", "cashier", b1)
        wait_u, _ = _user("+998900006204", "Ofitsiant Lola", "waiter", b1)
        free_u, _ = _user("+998900006205", "Bo'sh Zarina", "waiter", b1)
        other_u, hm2 = _user("+998900006206", "Direktor Ikki", "manager", b2)
        e_sm = _emp(sm, b1, "Smena menejeri", "Boshqaruv")
        e_cook, e_cash = _emp(cook_u, b1, "Oshpaz", "Oshxona"), _emp(cash_u, b1, "Kassir", "Kassa")
        e_wait, e_free = _emp(wait_u, b1, "Ofitsiant", "Zal va servis"), _emp(free_u, b1, "Ofitsiant", "Zal va servis")
        d = timezone.localdate()
        for e in (e_sm, e_cook, e_cash, e_wait):
            ShiftPlan.objects.create(employee=e, branch=b1, date=d, start=time(9, 0), end=time(23, 0))
        ids = {"sm": e_sm.pk, "cook": e_cook.pk, "cash": e_cash.pk, "wait": e_wait.pk, "free": e_free.pk}
        Attendance.objects.create(employee=e_sm, branch=b1, check_in=_at(8, 55))
    return {"b1": b1.pk, "b2": b2.pk, "hsm": hsm, "hc": hc, "hm2": hm2, "sm_user": str(sm.pk), "other_user": str(other_u.pk), **ids}


def _board(client, h, b):
    return client.get(f"{B}/board?branch_id={b}", **h).json()


@pytest.mark.django_db
def test_board_statuses_actions_and_replace(api, client, setup):
    from modules.shift import services as svc
    with schema_context("lazzat"):
        from core.models import Branch
        from public.models import Tenant
        t = Tenant.objects.get(slug="lazzat")
        b = Branch.objects.get(pk=setup["b1"])
        d = svc.board(t, b, timezone.localdate(), _at(9, 40))           # 09:40 da: menejer ishda, qolganlar 40 daqiqa kechikmoqda
        st = {p["name"]: p for p in d["people"]}
        assert st["Sevara Smena"]["status"] == "work" and st["Oshpaz Ali"]["status"] == "late" and st["Oshpaz Ali"]["late_min"] == 40
        assert d["kpi"]["planned"] == 4 and d["kpi"]["working"] == 1 and d["kpi"]["late"] == 3
        assert st["Oshpaz Ali"]["station"]["name"] == "Issiq sex" and st["Kassir Vali"]["station"]["name"] == "Kassa"
        assert [f["name"] for f in d["free"]] == ["Bo'sh Zarina"]
        d = svc.board(t, b, timezone.localdate(), _at(10, 30))          # 60+ daqiqa — kelmadi
        assert {p["name"]: p["status"] for p in d["people"]}["Oshpaz Ali"] == "absent"
    h = setup["hsm"]
    # smena menejeri: keldi, tanaffus, joy, ketdi
    assert client.post(f"{B}/people/{setup['cook']}/in", **h).status_code == 200
    assert client.post(f"{B}/people/{setup['cook']}/in", **h).status_code == 400            # ikki marta kelmaydi
    assert client.post(f"{B}/people/{setup['cook']}/break", **h).json()["on_break"] is True
    me = next(p for p in _board(client, h, setup["b1"])["people"] if p["id"] == setup["cook"])
    assert me["status"] == "break" and len(me["breaks"]) == 1
    client.post(f"{B}/people/{setup['cook']}/break", **h)
    st = next(s for s in _board(client, h, setup["b1"])["stations"] if s["name"] == "Sovuq sex va zagotovka")
    client.post(f"{B}/people/{setup['cook']}/station", {"station_id": st["id"]}, content_type="application/json", **h)
    me = next(p for p in _board(client, h, setup["b1"])["people"] if p["id"] == setup["cook"])
    assert me["station"]["name"] == "Sovuq sex va zagotovka" and me["status"] == "work"
    assert client.post(f"{B}/people/{setup['cook']}/out", **h).status_code == 200
    # kelmadi (kasal) va o'rniga bo'sh xodim
    assert client.post(f"{B}/people/{setup['wait']}/absent", {"reason": "sick"}, content_type="application/json", **h).status_code == 200
    assert client.post(f"{B}/people/{setup['wait']}/replace", {"by_employee_id": setup["free"]}, content_type="application/json", **h).status_code == 200
    ppl = {p["id"]: p for p in _board(client, h, setup["b1"])["people"]}
    assert ppl[setup["wait"]]["status"] == "absent" and ppl[setup["wait"]]["absence_label"] == "Kasal"
    assert ppl[setup["free"]]["covers"] == "Ofitsiant Lola" and ppl[setup["free"]]["plan"]
    # ruxsat: oshpaz faqat ko'rmaydi; boshqa filial direktori bu filialga tegolmaydi
    assert client.get(f"{B}/board", **setup["hc"]).status_code == 403
    assert client.get(f"{B}/board?branch_id={setup['b1']}", **setup["hm2"]).status_code == 403
    assert client.post(f"{B}/people/{setup['cash']}/in", **setup["hm2"]).status_code == 403


@pytest.mark.django_db
def test_week_schedule_copy_and_coverage(api, setup):
    from modules.shift.services import DEFAULT_TEMPLATES
    w = api.get(f"{B}/week?branch_id={setup['b1']}").json()
    assert len(w["rows"]) == 5 and w["templates"] == DEFAULT_TEMPLATES
    today = timezone.localdate()
    i = (today - timezone.datetime.fromisoformat(w["start"]).date()).days
    row = next(r for r in w["rows"] if r["id"] == setup["cook"])
    assert row["cells"][i]["start"] == "09:00" and row["cells"][i]["hours"] == 14
    assert row["kind"] == "kitchen" and w["rows"][0]["kind"] == "lead"                      # boshqaruv birinchi
    tm = (today + timedelta(days=1)).isoformat()
    assert api.put(f"{B}/week/cell", {"employee_id": setup["cook"], "date": tm, "start": "15:00", "end": "23:00"}).status_code == 200
    assert api.put(f"{B}/week/cell", {"employee_id": setup["cook"], "date": tm, "start": "15:00", "end": "15:00"}).status_code == 400
    assert api.put(f"{B}/week/cell", {"employee_id": setup["cook"], "date": (today - timedelta(days=5)).isoformat(), "start": "09:00", "end": "18:00"}).status_code == 400
    w = api.get(f"{B}/week?branch_id={setup['b1']}&start={tm}").json()
    c = next(r for r in w["rows"] if r["id"] == setup["cook"])["cells"]
    assert next(x for x in c if x["date"] == tm)["start"] == "15:00"
    # ertaga faqat oshpaz kechki — kassa va zal yo'q: ogohlantirish
    j = w["days"].index(tm)
    assert any("Kassa" in x for x in w["warnings"][j]) and any("Zal" in x for x in w["warnings"][j])
    api.put(f"{B}/week/cell", {"employee_id": setup["cook"], "date": tm, "start": None, "end": None})     # dam
    w = api.get(f"{B}/week?branch_id={setup['b1']}&start={tm}").json()
    assert next(x for x in next(r for r in w["rows"] if r["id"] == setup["cook"])["cells"] if x["date"] == tm)["start"] is None
    # keyingi haftaga nusxa: bugungi 4 ta smena
    nxt = (today + timedelta(days=7)).isoformat()
    r = api.post(f"{B}/week/copy", {"branch_id": setup["b1"], "from_start": today.isoformat(), "to_start": nxt}).json()
    assert r["copied"] >= 4
    assert api.post(f"{B}/week/copy", {"branch_id": setup["b1"], "from_start": today.isoformat(), "to_start": nxt}).json()["copied"] == 0


@pytest.mark.django_db
def test_handover_flow_and_report(api, client, setup):
    h = setup["hsm"]
    hl = client.get(f"{B}/handovers?branch_id={setup['b1']}", **h).json()
    assert any(r["id"] == setup["other_user"] for r in hl["receivers"]) and all(r["id"] != setup["sm_user"] for r in hl["receivers"])
    p = client.get(f"{B}/handovers/preview?branch_id={setup['b1']}", **h).json()
    assert p["snapshot"]["staff"]["planned"] == 4 and len(p["items"]) == 6
    items = p["items"]
    body = {"branch_id": setup["b1"], "kind": "change", "to_user_id": setup["other_user"], "items": items, "note": "Tinch o'tdi", "send": True}
    r = client.post(f"{B}/handovers", body, content_type="application/json", **h)
    assert r.status_code == 400 and "Hamma bandlarni" in r.json()["detail"]                 # belgilanmagan band — topshirilmaydi
    for it in items:
        it["ok"] = True
    items[0]["ok"] = False
    r = client.post(f"{B}/handovers", {**body, "items": items}, content_type="application/json", **h)
    assert r.status_code == 400 and "izoh" in r.json()["detail"]
    items[0]["note"] = "Kassada 15 000 kam"
    ho = client.post(f"{B}/handovers", {**body, "items": items}, content_type="application/json", **h).json()
    assert ho["status"] == "sent" and ho["problems"] == 1 and ho["snapshot"]["staff"]["working"] == 1
    # faqat qabul qiluvchi qabul qiladi
    assert client.post(f"{B}/handovers/{ho['id']}/accept", {"note": ""}, content_type="application/json", **h).status_code == 403
    assert client.post(f"{B}/handovers/{ho['id']}/accept", {"note": "Qabul"}, content_type="application/json", **setup["hm2"]).status_code == 200
    # qabul qiluvchi (boshqa filial direktori) — o'ziga topshirilgan dalolatni ochadi va qabul qiladi
    g = client.get(f"{B}/handovers/{ho['id']}", **setup["hm2"]).json()
    assert g["status"] in ("sent", "accepted")
    with schema_context("lazzat"):
        from modules.shift.models import Handover
        assert Handover.objects.get(pk=ho["id"]).status == "accepted"
    # qoralama: saqlash, o'zgartirish, o'chirish
    dr = client.post(f"{B}/handovers", {**body, "send": False, "kind": "close"}, content_type="application/json", **h).json()
    assert dr["status"] == "draft"
    assert client.delete(f"{B}/handovers/{dr['id']}", **h).status_code == 200
    # davomat hisoboti
    rep = api.get(f"{B}/report?branch_id={setup['b1']}").json()
    row = next(x for x in rep["rows"] if x["id"] == setup["sm"])
    assert row["days"] == 1 and row["late"] == 0 and row["score"] == 100 and rep["total"]["handovers"] == 1 and rep["total"]["handover_problems"] == 1


@pytest.mark.django_db
def test_late_alert_once_and_module_off(api, setup, tenant):
    from modules.shift import services as svc
    with schema_context("lazzat"):
        from modules.shift.models import Duty
        n = svc.late_alerts(tenant, _at(9, 20))                         # 20 daqiqa: oshpaz, kassir, ofitsiant kelmagan
        assert n == 3 and Duty.objects.filter(alerted_at__isnull=False).count() == 3
        assert svc.late_alerts(tenant, _at(9, 25)) == 0                 # ikkinchi marta yuborilmaydi
        assert svc.late_alerts(tenant, _at(11, 0)) == 0                 # «kelmadi» vaqti o'tgan — kechikish xabari emas
    from public.services import set_modules
    set_modules(tenant, [m for m in tenant.enabled_modules if m != "shift"])
    assert api.get(f"{B}/board").status_code == 404


@pytest.mark.django_db
def test_demo_history_keeps_existing_past_plans(setup, tenant):
    """Serverdagi holat: eski xodimning o'tgan kunlarga rejasi bor, lekin davomati yo'q (jonli demo hali yurmagan) —
    demo tarixi yangi reja yaratmay, bor rejaga davomat yozishi kerak (oldin unique xatosi bilan to'xtardi)."""
    from modules.hr.models import Attendance, Employee, ShiftPlan
    from modules.shift import demo
    with schema_context("lazzat"):
        e = Employee.objects.get(pk=setup["wait"])
        Employee.objects.filter(pk=e.pk).update(hire_date=timezone.localdate() - timedelta(days=60))
        e.refresh_from_db()
        made = 0
        for k in range(1, 11):
            d = timezone.localdate() - timedelta(days=k)
            p = demo.pattern(e, d)
            if p:
                ShiftPlan.objects.create(employee=e, branch=e.branch, date=d, start=p[0], end=p[1])
                made += 1
        assert made > 0
        before = ShiftPlan.objects.filter(employee=e, date__lt=timezone.localdate()).count()
        demo.history(tenant, days=10)
        assert ShiftPlan.objects.filter(employee=e, date__lt=timezone.localdate()).count() == before
        assert Attendance.objects.filter(employee=e, check_in__date__lt=timezone.localdate()).exists()
