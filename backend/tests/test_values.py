"""
v64: Kompaniya qadriyatlari (missiya, vizyon, qadriyatlar, ichki qoidalar, hujjatlar xaritasi) va marketing bazasi.
Bazalar bir-biriga aralashmaydi; marketolog faqat marketing bazasini boshqaradi; xodim faqat o'qiydi va «Tanishdim» bosadi.
"""
import pytest
from django_tenants.utils import schema_context

H = {"HTTP_HOST": "lazzat.testserver"}


@pytest.fixture
def people(tenant):
    from public.services import set_modules

    with schema_context("public"):
        set_modules(tenant, [*tenant.enabled_modules, "training"])
    with schema_context("lazzat"):
        from core.auth import issue_token
        from core.models import Membership, Role, User
        from modules.training.models import CompanyCulture, KbSpace

        CompanyCulture.objects.all().delete()
        KbSpace.objects.filter(kind__in=["marketing", "values"]).delete()
        w_role, _ = Role.objects.get_or_create(code="waiter", defaults={"name": "Ofitsiant", "permissions": ["training.view"]})
        if "training.view" not in w_role.permissions:
            w_role.permissions = [*w_role.permissions, "training.view"]
            w_role.save()
        waiter, _ = User.objects.get_or_create(phone="+998900000222", defaults={"full_name": "Ofitsiant"})
        Membership.objects.get_or_create(user=waiter, role=w_role)
        m_role, _ = Role.objects.get_or_create(code="marketer", defaults={"name": "Marketolog", "permissions": ["crm.*", "training.view"]})
        m_role.permissions = sorted({*m_role.permissions, "crm.*", "training.view"})
        m_role.save()
        mk, _ = User.objects.get_or_create(phone="+998900000333", defaults={"full_name": "Marketolog"})
        Membership.objects.get_or_create(user=mk, role=m_role)
        yield {"waiter": {**H, "HTTP_AUTHORIZATION": f"Bearer {issue_token(waiter, 'lazzat')}"},
               "marketer": {**H, "HTTP_AUTHORIZATION": f"Bearer {issue_token(mk, 'lazzat')}"}}


def _post(client, url, data, h):
    return client.post(url, data=data, content_type="application/json", **h)


@pytest.mark.django_db
def test_bases_are_separate_and_marketer_manages_only_marketing(client, api, people):
    m = _post(client, "/api/v1/training/kb/spaces", {"name": "T: Aksiyalar", "kind": "marketing", "topics": ["Joriy"]}, people["marketer"])
    assert m.status_code == 200 and m.json()["kind"] == "marketing"
    # marketolog standartlar bazasiga bo'lim ochib ham, ofitsiant marketingga yozib ham bo'lmaydi
    assert _post(client, "/api/v1/training/kb/spaces", {"name": "T: Oshxona"}, people["marketer"]).status_code == 403
    assert _post(client, "/api/v1/training/kb/spaces", {"name": "T: X", "kind": "marketing"}, people["waiter"]).status_code == 403
    art = _post(client, "/api/v1/training/standards", {"title": "T: Tug'ilgan kun aksiyasi", "everyone": True, "body": "Bonus ×2",
                                                         "space_id": m.json()["id"], "category": "Joriy"}, people["marketer"])
    assert art.status_code == 200, art.content
    # standartlar bazasida marketing materiali ko'rinmaydi, marketing bazasida — ko'rinadi
    std = api.get("/api/v1/training/kb").json()
    assert all(a["id"] != art.json()["id"] for a in std["articles"]) and all(s["kind"] == "standards" for s in std["spaces"])
    mkt = api.get("/api/v1/training/kb?kind=marketing").json()
    assert [s["name"] for s in mkt["spaces"]] == ["T: Aksiyalar"] and mkt["articles"][0]["title"] == "T: Tug'ilgan kun aksiyasi"
    assert {p["code"] for p in mkt["presets"]} >= {"m_promo", "m_campaigns", "m_cases"}
    # ofitsiant materialni ko'radi va tanishadi, lekin boshqara olmaydi
    w = client.get("/api/v1/training/kb", {"kind": "marketing"}, **people["waiter"]).json()
    assert not w["can_manage"] and w["articles"][0]["must_ack"] is True
    # ichida material bor marketing bo'limini o'chirib bo'lmaydi (bo'limsiz material yo'qolib qolardi)
    assert client.delete(f"/api/v1/training/kb/spaces/{m.json()['id']}", **people["marketer"]).status_code == 400


@pytest.mark.django_db
def test_company_values_template_edit_and_map(client, api, people):
    # bo'sh: xodim ko'radi, lekin tahrirlay olmaydi; xarita faqat rahbarga
    w = client.get("/api/v1/training/values", **people["waiter"]).json()
    assert w["culture"]["filled"] is False and not w["can_manage"] and w["map"] == []
    assert client.put("/api/v1/training/values", data={"mission": "x"}, content_type="application/json", **people["waiter"]).status_code == 403
    # «Namuna bilan boshlash»: missiya, vizyon, 6 ta qadriyat va ichki qoidalarning 5 ta bo'limi (qoralama)
    r = api.post("/api/v1/training/values/template").json()
    assert r["culture"]["filled"] and len(r["culture"]["values"]) == 6 and r["articles"] >= 10
    home = api.get("/api/v1/training/values").json()
    names = [s["name"] for s in home["rules"]["spaces"]]
    assert names[:3] == ["Kompaniya falsafasi", "Korporativ kodeks", "Ichki mehnat tartibi"]
    assert all(a["is_draft"] for a in home["rules"]["articles"])
    assert len(home["map"]) == 12 and home["map"][0]["tone"] == "ok" and home["map"][1]["tone"] == "empty"   # kodeks hali qoralama
    # qayta bosilsa — yozilganlar ustidan yozilmaydi, hujjatlar takrorlanmaydi
    api.put("/api/v1/training/values", {"slogan": "T: Shior", "mission": "Mehmonga xizmat", "vision": "Eng yaxshi",
                                        "values": [{"icon": "🤝", "title": "Halollik", "do": ["rost gapirish", " "], "dont": []}, {"title": " "}]})
    again = api.post("/api/v1/training/values/template").json()
    assert again["articles"] == 0 and again["culture"]["slogan"] == "T: Shior" and len(again["culture"]["values"]) == 1
    assert again["culture"]["values"][0]["do"] == ["rost gapirish"]
    # kodeksni e'lon qilsa — xodim ko'radi va xaritada «bor» bo'ladi
    code = next(a for a in home["rules"]["articles"] if a["title"] == "Korporativ kodeks")
    api.put(f"/api/v1/training/standards/{code['id']}", {"title": code["title"], "body": code["body"], "everyone": True, "is_draft": False,
                                                          "space_id": code["space_id"], "category": code["category"]})
    w = client.get("/api/v1/training/values", **people["waiter"]).json()
    assert [a["title"] for a in w["rules"]["articles"]] == ["Korporativ kodeks"] and w["culture"]["slogan"] == "T: Shior"
    assert next(m for m in api.get("/api/v1/training/values").json()["map"] if m["n"] == 2)["tone"] == "part"
    # ichki qoidalar standartlar bazasida chiqmaydi
    assert all(a["title"] != "Korporativ kodeks" for a in api.get("/api/v1/training/kb").json()["articles"])
