"""
Vazifalar moduli testlari — asosiy qoidalar buzilmasligi uchun:
dalilsiz tekshiruvga o'tmaydi, bajaruvchi o'z ishini o'zi yopmaydi, rad etish qaytaradi,
o'chirilgan modul 404, statistika to'g'ri sanaydi, takroriy vazifa ochiladi.
"""
import io

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

from modules.tasks.models import ColumnKind, Task, TaskColumn, TaskRecurrence
from modules.tasks.services import ensure_setup


def _png() -> io.BytesIO:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 120, 80)).save(buf, format="PNG")
    buf.seek(0)
    buf.name = "proof.png"
    return buf


@pytest.fixture
def board(tenant):
    with schema_context("lazzat"):
        ensure_setup()
        yield {c.kind: c for c in TaskColumn.objects.all()}


@pytest.mark.django_db
def test_create_task_applies_category_rules(api, owner_token, board):
    """Tur tanlansa: muddat (SLA), bosqichlar, bo'lim va dalil talabi avtomatik qo'yiladi."""
    with schema_context("lazzat"):
        from modules.tasks.models import TaskCategory
        cat = TaskCategory.objects.get(code="furniture")
    r = api.post("/api/v1/tasks/tasks", {"title": "Divanni remont qilish", "category_id": cat.pk})
    assert r.status_code == 200, r.content
    d = r.json()
    assert d["number"] >= 1201 and d["due_at"] and d["requires_proof"] is True
    assert len(d["steps"]) == 5 and d["department"]["name"]["uz"] == "Xo'jalik"


@pytest.mark.django_db
def test_review_requires_proof_and_owner_cannot_self_close(api, client, owner_token, board):
    """Dalilsiz «Tekshiruvda»ga o'tkazib bo'lmaydi; dalil bo'lsa — o'tadi va tasdiqlanadi."""
    r = api.post("/api/v1/tasks/tasks", {"title": "Chiroqni almashtirish"})
    tid = r.json()["id"]
    review = board[ColumnKind.REVIEW].pk

    bad = api.post(f"/api/v1/tasks/tasks/{tid}/move", {"column_id": review})
    assert bad.status_code == 400 and "Dalil" in bad.json()["detail"]

    up = client.post(f"/api/v1/tasks/tasks/{tid}/attachments?kind=proof", {"file": _png()},
                     HTTP_HOST="lazzat.testserver", HTTP_AUTHORIZATION=f"Bearer {owner_token}")
    assert up.status_code == 200, up.content

    ok = api.post(f"/api/v1/tasks/tasks/{tid}/submit", {})
    assert ok.status_code == 200 and ok.json()["status"] == "review"

    done = api.post(f"/api/v1/tasks/tasks/{tid}/approve", {"note": "Zo'r"})
    assert done.status_code == 200 and done.json()["status"] == "done" and done.json()["approved_at"]


@pytest.mark.django_db
def test_reject_returns_task_and_counts_rework(api, owner_token, board):
    r = api.post("/api/v1/tasks/tasks", {"title": "Stolni tozalash", "requires_proof": False})
    tid = r.json()["id"]
    api.post(f"/api/v1/tasks/tasks/{tid}/submit", {})
    back = api.post(f"/api/v1/tasks/tasks/{tid}/reject", {"reason": "Yarmi kir qolgan"})
    assert back.status_code == 200
    d = back.json()
    assert d["status"] == "active" and d["rework_count"] == 1
    comments = api.get(f"/api/v1/tasks/tasks/{tid}/comments").json()
    assert any("Yarmi kir qolgan" in c["body"] and c["is_system"] for c in comments)


@pytest.mark.django_db
def test_board_stats_count_each_task_once(api, owner_token, board):
    """Izohlar bilan JOIN statistikani ikkilantirmasligi kerak."""
    r = api.post("/api/v1/tasks/tasks", {"title": "Sanoq testi"})
    tid = r.json()["id"]
    for i in range(3):
        api.post(f"/api/v1/tasks/tasks/{tid}/comments", {"body": f"izoh {i}"})
    b = api.get("/api/v1/tasks/board").json()
    assert b["stats"]["total"] == sum(c["count"] for c in b["stats"]["by_column"])
    card = [t for c in b["columns"] for t in c["tasks"] if t["id"] == tid][0]
    assert card["comments_count"] == 3


@pytest.mark.django_db
def test_module_disabled_returns_404(api, owner_token, board):
    from public.models import Tenant

    t = Tenant.objects.get(slug="lazzat")
    before = list(t.enabled_modules)
    t.enabled_modules = [m for m in before if m != "tasks"]
    t.save()
    try:
        r = api.get("/api/v1/tasks/board")
        assert r.status_code == 404
    finally:
        t.enabled_modules = before
        t.save()


@pytest.mark.django_db
def test_recurrence_creates_task_once_per_day(tenant):
    with schema_context("lazzat"):
        from modules.tasks.services import run_recurrences

        ensure_setup()
        TaskRecurrence.objects.create(title="Kunlik sanitariya", freq="daily", due_in_hours=6)
        before = Task.objects.count()
        assert run_recurrences() == 1
        assert run_recurrences() == 0          # bir kunda ikki marta ochilmaydi
        assert Task.objects.count() == before + 1
        t = Task.objects.order_by("-id").first()
        assert t.source == "recurring" and t.due_at > timezone.now()


@pytest.mark.django_db
def test_tenant_isolation_for_tasks(api, owner_token, board):
    """Bir restoran vazifasi boshqasida ko'rinmaydi."""
    api.post("/api/v1/tasks/tasks", {"title": "Lazzat ichki ishi"})
    with schema_context("chopar"):
        assert Task.objects.filter(title="Lazzat ichki ishi").count() == 0


@pytest.mark.django_db
def test_audit_flow_score_compare_and_task(client, api):
    """Audit: tayyor shablon → bandlarni belgilash → yakunlash (ball, darajalar) → oldingi audit bilan solishtirish → buzilishdan vazifa."""
    f = api.post("/api/v1/audits/forms/default").json()
    assert f["checks_count"] >= 10 and api.post("/api/v1/audits/forms/default").json()["id"] == f["id"]      # ikki marta qo'shilmaydi
    home = api.get("/api/v1/audits/home").json()
    assert home["can"]["run"] and home["has_default"] and home["branches"]
    bid = home["branches"][0]["id"]

    def run(fail_ids_from=0):
        aid = api.post("/api/v1/audits/start", {"form_id": f["id"], "branch_id": bid}).json()["id"]
        a = api.get(f"/api/v1/audits/{aid}").json()
        assert api.post(f"/api/v1/audits/{aid}/finish").status_code == 400                       # hali belgilanmagan bandlar bor
        for i, r in enumerate(a["results"]):
            api.patch(f"/api/v1/audits/results/{r['id']}", {"result": "fail" if i < fail_ids_from else "ok", "comment": "izoh" if i < fail_ids_from else ""})
        return aid, api.post(f"/api/v1/audits/{aid}/finish").json()

    a1, r1 = run(3)
    assert r1["status"] == "done" and r1["counts"]["fail"] == 3 and 0 < r1["score"] < 100 and r1["previous"] is None
    assert sum(s["fail"] for s in r1["sections"]) == 3
    assert api.patch(f"/api/v1/audits/results/{r1['results'][0]['id']}", {"result": "ok"}).status_code == 400   # yakunlangan — o'zgarmaydi
    a2, r2 = run(0)
    assert r2["score"] == 100 and r2["previous"]["id"] == a1 and r2["previous"]["score"] == r1["score"]
    row = next(x for x in api.get("/api/v1/audits/home").json()["rating"] if x["branch"]["id"] == bid)
    assert row["score"] == 100 and row["prev"] == r1["score"] and row["audits"] == 2

    # buzilishdan vazifa: faqat «fail» band uchun, bir marta
    bad = next(r for r in r1["results"] if r["result"] == "fail")
    good = next(r for r in r1["results"] if r["result"] == "ok")
    assert api.post(f"/api/v1/audits/results/{good['id']}/task", {}).status_code == 400
    t = api.post(f"/api/v1/audits/results/{bad['id']}/task", {}).json()
    assert t["task"]["number"] and api.post(f"/api/v1/audits/results/{bad['id']}/task", {}).status_code == 400

    # qayta ochish → dalil (rasm) → o'chirish
    assert api.post(f"/api/v1/audits/{a1}/reopen").json()["status"] == "draft"
    from django.core.files.uploadedfile import SimpleUploadedFile
    up = client.post(f"/api/v1/audits/results/{bad['id']}/photos", {"file": SimpleUploadedFile("a.png", b"\x89PNG\r\n", content_type="image/png")}, **api.h)
    assert up.status_code == 200 and up.json()["kind"] == "image"
    assert client.post(f"/api/v1/audits/results/{bad['id']}/photos", {"file": SimpleUploadedFile("a.exe", b"x")}, **api.h).status_code == 400
    assert api.delete(f"/api/v1/audits/{a1}").json()["ok"]

    # shablonni tahrirlash: bandlar almashadi, eski audit hisoboti o'zgarmaydi
    r = api.put(f"/api/v1/audits/forms/{f['id']}", {"name": "T audit", "checks": [{"section": "A", "title": "Bitta band", "level": 3}]})
    assert r.status_code == 200 and r.json()["checks_count"] == 1
    assert len(api.get(f"/api/v1/audits/{a2}").json()["results"]) == f["checks_count"]


@pytest.mark.django_db
def test_checklist_daily_runs_marking_and_monitoring(client, api, tenant):
    """Chek-list: shablon → har filialga bugungi chek-list → bajaruvchi belgilaydi (rasm majburiy band, muammo izohi) →
    100% bo'lganda yakunlanadi → muammodan vazifa; rahbar ko'rsatkichlarni ko'radi; o'zgargan shablon boshlanmagan chek-listni yangilaydi."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from core.auth import issue_token
    from core.models import Branch, Membership, Role, User
    with schema_context("lazzat"):
        role, _ = Role.objects.get_or_create(code="cook", defaults={"name": "Oshpaz", "permissions": ["tasks.view", "tasks.create"]})
        cook, _ = User.objects.get_or_create(phone="+998900000777", defaults={"full_name": "Test Oshpaz"})
        Membership.objects.get_or_create(user=cook, role=role)
        other, _ = User.objects.get_or_create(phone="+998900000778", defaults={"full_name": "Kassir"})
        crole, _ = Role.objects.get_or_create(code="cashier", defaults={"name": "Kassir", "permissions": ["tasks.view"]})
        Membership.objects.get_or_create(user=other, role=crole)
        nb = Branch.objects.filter(deleted_at__isnull=True).count()
        H = {"HTTP_HOST": "lazzat.testserver", "HTTP_AUTHORIZATION": f"Bearer {issue_token(cook, 'lazzat')}"}
        H2 = {"HTTP_HOST": "lazzat.testserver", "HTTP_AUTHORIZATION": f"Bearer {issue_token(other, 'lazzat')}"}

    body = {"name": "T: Oshxona", "kind": "cleaning", "roles": ["cook"], "freq": "daily", "due_time": "23:59", "items": [
        {"text": "Oshxona", "is_heading": True}, {"text": "Pol yuvildi", "photo_required": True}, {"text": "Axlat chiqarildi"}]}
    assert api.post("/api/v1/checklists/templates", {**body, "due_time": "25:99"}).status_code == 400
    assert api.post("/api/v1/checklists/templates", {**body, "items": [{"text": "Faqat sarlavha", "is_heading": True}]}).status_code == 400
    assert client.post("/api/v1/checklists/templates", body, content_type="application/json", **H).status_code == 403   # xodim shablon tuza olmaydi
    t = api.post("/api/v1/checklists/templates", body).json()
    assert t["items_count"] == 2 and t["photos"] == 1 and t["schedule"] == "Har kuni · 23:59 gacha"

    mine = client.get("/api/v1/checklists/home", **H).json()
    runs = [r for r in mine["mine"] if r["template_id"] == t["id"]]
    assert len(runs) == nb and not mine["can"]["monitor"] and "kpi" not in mine
    assert not [r for r in client.get("/api/v1/checklists/home", **H2).json()["mine"] if r["template_id"] == t["id"]]   # kassirga tegishli emas
    rid = runs[0]["id"]
    assert client.get(f"/api/v1/checklists/runs/{rid}", **H2).status_code == 403

    # shablon o'zgarsa — hali boshlanmagan bugungi chek-list yangilanadi
    api.put(f"/api/v1/checklists/templates/{t['id']}", {**body, "items": [*body["items"], {"text": "Plita tozalandi"}]})
    run = client.get(f"/api/v1/checklists/runs/{rid}", **H).json()
    assert run["total"] == 3 and run["can_edit"] and run["status"] == "todo"
    head, photo_item, trash, stove = run["items"]
    p = lambda iid, d: client.patch(f"/api/v1/checklists/items/{iid}", d, content_type="application/json", **H)  # noqa: E731
    assert p(head["id"], {"state": "done"}).status_code == 400                        # sarlavha belgilanmaydi
    assert p(photo_item["id"], {"state": "done"}).status_code == 400                  # rasm majburiy
    assert p(trash["id"], {"state": "problem"}).status_code == 400                    # muammo — izoh bilan
    up = client.post(f"/api/v1/checklists/items/{photo_item['id']}/photos", {"file": SimpleUploadedFile("p.jpg", b"\xff\xd8\xff")}, **H)
    assert up.status_code == 200
    assert p(photo_item["id"], {"state": "done"}).json()["run"]["percent"] == 33
    r = p(trash["id"], {"state": "problem", "comment": "Chelak to'lib qolgan"}).json()
    assert r["run"]["status"] == "progress" and r["run"]["problems"] == 1
    r = p(stove["id"], {"state": "done"}).json()["run"]
    assert r["status"] == "done" and r["completed_by"] == "Test Oshpaz" and r["percent"] == 67

    # muammodan vazifa — bir marta
    task = client.post(f"/api/v1/checklists/items/{trash['id']}/task", {}, content_type="application/json", **H)
    assert task.status_code == 200 and task.json()["task"]["number"]
    assert client.post(f"/api/v1/checklists/items/{trash['id']}/task", {}, content_type="application/json", **H).status_code == 400
    assert client.post(f"/api/v1/checklists/items/{stove['id']}/task", {}, content_type="application/json", **H).status_code == 400
    # rasm o'chirilsa — rasmsiz «bajarildi» qolmaydi
    d = client.delete(f"/api/v1/checklists/photos/{up.json()['id']}", **H).json()
    assert d["run"]["status"] != "done"

    # rahbar: nazorat ko'rsatkichlari, 7 kunlik dinamika, filiallar, e'tibor
    h = api.get("/api/v1/checklists/home").json()
    assert h["can"]["monitor"] and h["can"]["manage"] and h["kpi"]["runs"] >= nb and len(h["trend"]) == 7
    assert any(b["today_total"] for b in h["by_branch"]) and any(x["template_id"] == t["id"] for x in h["runs"])
    assert any(p_["code"] == "opening" for p_ in h["presets"])
    assert api.get("/api/v1/checklists/history?days=7").status_code == 200
    assert client.get("/api/v1/checklists/history", **H).status_code == 403

    # tayyor shablonlar; o'chirilgan shablonning boshlanmagan chek-listlari yo'qoladi
    assert api.post("/api/v1/checklists/presets", {"codes": ["opening", "closing"]}).json()["added"] == 2
    assert api.post("/api/v1/checklists/presets", {"codes": ["opening"]}).json()["added"] == 0
    op = next(x for x in api.get("/api/v1/checklists/home").json()["templates"] if x["name"] == "Smena ochilish chek-listi")
    assert op["photos"] == 2 and op["items_count"] == 8
    assert api.delete(f"/api/v1/checklists/templates/{op['id']}").json()["ok"]
    with schema_context("lazzat"):
        from modules.tasks.models import ChecklistRun
        assert not ChecklistRun.objects.filter(template_id=op["id"]).exists()


@pytest.mark.django_db
def test_checklist_schedule_and_tick(api, tenant):
    """Jadval: haftalik — faqat tanlangan kunlarda; server tick — chek-list ochadi va kechikkanni bir marta belgilaydi."""
    from datetime import date, time, timedelta

    from modules.tasks import checklists as cl
    from modules.tasks.models import ChecklistRun, ChecklistTemplate
    from modules.tasks.tick import run as tick
    with schema_context("lazzat"):
        t = ChecklistTemplate(name="T: haftalik", freq="weekly", weekdays=[0], due_time=time(0, 1))
        mon = date(2026, 11, 30)
        assert cl.due_on(t, mon) and not cl.due_on(t, mon + timedelta(days=1))
        m = ChecklistTemplate(name="T: oylik", freq="monthly", day_of_month=31, due_time=time(9, 0))
        assert cl.due_on(m, date(2026, 11, 28)) and not cl.due_on(m, date(2026, 11, 30))
        d = ChecklistTemplate.objects.create(name="T: har kuni", due_time=time(0, 1))
        d.items.create(text="Bitta band")
        out = tick(tenant)
        assert out["checklists"] >= 1 and ChecklistRun.objects.filter(template=d, date=timezone.localdate()).exists()
        assert tick(tenant)["checklists"] == 0                                    # ikkinchi marta — takror yo'q
        r = ChecklistRun.objects.filter(template=d).first()
        assert cl.status(r) == "overdue" and r.alerted_at is not None             # 00:01 o'tgan — kechikkan, belgilangan
