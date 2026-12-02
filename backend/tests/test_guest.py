"""Mehmonlar fikri: QR nuqta, mehmon sahifasi (ro'yxatsiz), past baho → shikoyat, hal qilish, vazifa, filial bo'yicha ruxsat, QR chop etish."""
import pytest
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"
B = "/api/v1/guest"


def _user(phone, name, role_code="manager", branch=None):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    m, _ = Membership.objects.get_or_create(user=u, role=Role.objects.get(code=role_code))
    if branch is not None:
        m.branches.set([branch])
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


@pytest.fixture
def setup(api, tenant):
    from django.core.cache import cache

    from core.models import Branch
    from public.services import set_modules
    cache.clear()
    with schema_context("lazzat"):
        if "guest" not in tenant.enabled_modules:
            set_modules(tenant, [*tenant.enabled_modules, "guest"])
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Ikkinchi filial", defaults={"address": "Sergeli"})
        _, h1 = _user("+998900005901", "Malika Yusupova", branch=b1)
        _, h2 = _user("+998900005902", "Umar Bekzodov", branch=b2)
        _, hc = _user("+998900005903", "Oshpaz Test", role_code="cook", branch=b1)
    return {"b1": b1.pk, "b2": b2.pk, "h1": h1, "h2": h2, "hc": hc}


def _point(api, branch_id, label="Stol 5"):
    r = api.post(f"{B}/points", {"branch_id": branch_id, "label": label, "kind": "table"})
    assert r.status_code == 200, r.content
    return r.json()


def _path(p):
    return "/f/" + p["url"].split("/f/")[1]


@pytest.mark.django_db
def test_guest_page_good_and_low_rating(api, client, setup):
    p = _point(api, setup["b1"])
    assert client.get(_path(p), HTTP_HOST=H0).status_code == 200
    # bahosiz yuborilmaydi
    r = client.post(_path(p), {"comment": "x"}, HTTP_HOST=H0)
    assert "yulduzcha" in r.content.decode()
    assert api.get(f"{B}/list").json()["total"] == 0
    # yaxshi baho — darhol yopiq, shikoyat emas
    r = client.post(_path(p), {"rating": "5", "a_food": "5", "a_speed": "9", "comment": "Zo'r"}, HTTP_HOST=H0)
    assert "Rahmat" in r.content.decode()
    # past baho — shikoyat, «yangi»
    client.post(_path(p), {"rating": "2", "comment": "Sovuq keldi", "name": "Aziz", "phone": "90 123 45 67"}, HTTP_HOST=H0)
    # spam (yashirin maydon) — saqlanmaydi
    client.post(_path(p), {"rating": "1", "website": "http://spam"}, HTTP_HOST=H0)
    rows = api.get(f"{B}/list").json()["rows"]
    assert [x["rating"] for x in rows] == [2, 5]
    low, good = rows
    assert low["complaint"] and low["status"] == "new" and low["phone"] == "+998901234567" and low["place"] == "Stol 5"
    assert not good["complaint"] and good["status"] == "done" and good["aspects"] == {"food": 5}
    h = api.get(f"{B}/home").json()
    assert h["count"] == 2 and h["avg"] == 3.5 and h["open"] == 1 and h["five_pct"] == 50
    assert next(x for x in h["dist"] if x["rating"] == 2)["count"] == 1
    assert api.get(f"{B}/list?kind=open").json()["total"] == 1


@pytest.mark.django_db
def test_resolve_and_task(api, client, setup):
    p = _point(api, setup["b1"])
    client.post(_path(p), {"rating": "1", "comment": "Stol iflos"}, HTTP_HOST=H0)
    f = api.get(f"{B}/list").json()["rows"][0]
    # sababsiz yopilmaydi
    r = api.patch(f"{B}/item/{f['id']}", {"status": "done", "resolution": ""})
    assert r.status_code == 400 and "Nima qilinganini" in r.json()["detail"]
    # vazifa ochiladi (Vazifalar moduli tinglaydi), holat «ishda»
    t = api.post(f"{B}/item/{f['id']}/task").json()
    assert t["task_id"] and t["status"] == "work"
    with schema_context("lazzat"):
        from modules.tasks.models import Task
        task = Task.objects.get(pk=t["task_id"])
        assert "Mehmon shikoyati" in task.title and "Stol iflos" in task.description and task.priority == "urgent"
    assert api.post(f"{B}/item/{f['id']}/task").json()["task_id"] == t["task_id"]        # ikkinchi marta yangi vazifa ochilmaydi
    r = api.patch(f"{B}/item/{f['id']}", {"status": "done", "resolution": "Mehmonga qo'ng'iroq qilindi, uzr so'raldi"}).json()
    assert r["status"] == "done" and r["resolved_by"] and r["resolved_at"]
    assert api.get(f"{B}/home").json()["open"] == 0


@pytest.mark.django_db
def test_branch_scope_and_permissions(api, client, setup):
    p1, p2 = _point(api, setup["b1"]), _point(api, setup["b2"], "Kassa")
    client.post(_path(p1), {"rating": "3"}, HTTP_HOST=H0)
    client.post(_path(p2), {"rating": "4"}, HTTP_HOST=H0)
    # direktor faqat o'z filialini ko'radi
    mine = client.get(f"{B}/list", **setup["h1"]).json()["rows"]
    assert [x["rating"] for x in mine] == [3]
    assert client.get(f"{B}/home?branch_id={setup['b2']}", **setup["h1"]).status_code == 403
    other = client.get(f"{B}/list", **setup["h2"]).json()["rows"][0]
    assert client.patch(f"{B}/item/{other['id']}", {"status": "work"}, content_type="application/json", **setup["h1"]).status_code == 403
    assert client.post(f"{B}/points", {"branch_id": setup["b2"], "label": "Stol 1"}, content_type="application/json", **setup["h1"]).status_code == 403
    # oshpazda ruxsat yo'q
    assert client.get(f"{B}/home", **setup["hc"]).status_code == 403
    # xodim qo'lda yozadi (telefon orqali kelgan shikoyat)
    r = client.post(f"{B}/item", {"branch_id": setup["b1"], "rating": 2, "comment": "Telefon qildi", "source": "phone"}, content_type="application/json", **setup["h1"])
    assert r.status_code == 200 and r.json()["source"] == "phone" and r.json()["status"] == "new"


@pytest.mark.django_db
def test_points_labels_and_disable(api, client, setup, tenant):
    p = _point(api, setup["b1"])
    assert api.post(f"{B}/points", {"branch_id": setup["b1"], "label": "stol 5"}).status_code == 400    # takror nom
    lab = api.get(f"{B}/labels?branch_id={setup['b1']}").json()
    assert len(lab) == 1 and lab[0]["svg"].startswith("<svg") and "/f/" in lab[0]["url"]
    client.post(_path(p), {"rating": "5"}, HTTP_HOST=H0)
    # fikr kelgan QR o'chirilmaydi — o'chirib qo'yiladi, mehmon sahifasi «ishlamaydi» deydi
    assert api.delete(f"{B}/points/{p['id']}").json()["deactivated"] is True
    assert client.get(_path(p), HTTP_HOST=H0).status_code == 404
    assert api.get(f"{B}/list").json()["total"] == 1
    # bo'sh QR butunlay o'chadi
    p2 = _point(api, setup["b1"], "Kassa")
    assert api.delete(f"{B}/points/{p2['id']}").json()["deactivated"] is False
    # sozlama: havola https bilan
    assert api.put(f"{B}/settings", {"notify_low": False, "review_url": "maps.example"}).status_code == 400
    assert api.put(f"{B}/settings", {"notify_low": False, "review_url": "https://maps.example/x"}).json()["review_url"]
    # modul o'chirilsa — panel ham, mehmon sahifasi ham 404
    from public.services import set_modules
    set_modules(tenant, [m for m in tenant.enabled_modules if m != "guest"])
    assert api.get(f"{B}/home").status_code == 404
    assert client.get(_path(p2), HTTP_HOST=H0).status_code == 404
