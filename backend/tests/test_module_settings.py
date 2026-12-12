"""
v73 — modul sozlamalari sahifasi (/module-settings): module.json'dagi settings_schema'dan forma,
qiymat tekshiruvi, saqlash; sirlar ko'rinmaydi va buzilmaydi; saqlangan qiymat haqiqatan ishlaydi (soliq foizi).
"""
import pytest
from django_tenants.utils import schema_context


def _save(t):
    """Restoran (Tenant) yozuvi faqat public sxemada saqlanadi — oldingi test boshqa sxemani qoldirgan bo'lishi mumkin."""
    with schema_context("public"):
        t.save()

H = {"HTTP_HOST": "lazzat.testserver"}


@pytest.fixture
def mods(tenant):
    from public.services import set_modules
    old_settings, old_mods = dict(tenant.settings or {}), list(tenant.enabled_modules)
    with schema_context("public"):
        set_modules(tenant, ["catalog", "cms", "tasks", "pos", "inventory", "hr", "finance", "kds", "telegram", "procurement", "forecast"])
    tenant.settings = {**old_settings, "modules": {"telegram": {"bot_token": "111:BOT-SIR", "webhook_secret": "WH-SIR", "staff_only": True}}}
    _save(tenant)
    yield tenant
    tenant.settings = old_settings
    _save(tenant)
    with schema_context("public"):
        set_modules(tenant, old_mods)


def _card(api, code):
    r = api.get("/api/v1/modules/settings")
    assert r.status_code == 200, r.content
    return next(m for m in r.json()["modules"] if m["code"] == code)


@pytest.mark.django_db
def test_list_shows_defaults_and_hides_secrets(api, mods):
    r = api.get("/api/v1/modules/settings")
    body = r.json()
    assert body["can_edit"] is True and "BOT-SIR" not in r.content.decode() and "WH-SIR" not in r.content.decode()
    codes = [m["code"] for m in body["modules"]]
    assert {"finance", "pos", "kds", "telegram"} <= set(codes) and "crm" not in codes      # crm yoqilmagan
    fin = {f["key"]: f for f in _card(api, "finance")["fields"]}
    assert fin["turnover_tax_percent"]["value"] == 4 and fin["turnover_tax_percent"]["suffix"] == "%" and not fin["turnover_tax_percent"]["changed"]
    tg = [f["key"] for f in _card(api, "telegram")["fields"]]
    assert "bot_token" not in tg and "staff_only" in tg
    kds = {f["key"]: f for f in _card(api, "kds")["fields"]}
    assert kds["create_on"]["options"] == [{"value": "created", "label": "Buyurtma urilganda"}, {"value": "paid", "label": "To'langandan keyin"}]


@pytest.mark.django_db
def test_save_validates_and_takes_effect(api, mods):
    bad = [({"turnover_tax_percent": 140}, "0 dan 100"), ({"turnover_tax_percent": "ko'p"}, "son kiriting"),
           ({"auto_expense_from_purchases": "balki"}, "ha yoki yo'q"), ({"yoq_kalit": 1}, "bunday sozlama yo'q")]
    for values, msg in bad:
        r = api.put("/api/v1/modules/finance/settings", {"values": values})
        assert r.status_code == 400 and msg in r.json()["detail"], r.content
    assert api.put("/api/v1/modules/kds/settings", {"values": {"create_on": "hech-qachon"}}).status_code == 400
    assert api.put("/api/v1/modules/kds/settings", {"values": {"warn_minutes": 7.5}}).status_code == 400      # butun son kerak
    r = api.put("/api/v1/modules/finance/settings", {"values": {"turnover_tax_percent": "3,5", "auto_expense_from_purchases": True}})
    assert r.status_code == 200 and r.json()["changed"] == ["auto_expense_from_purchases", "turnover_tax_percent"]
    f = {x["key"]: x for x in r.json()["fields"]}
    assert f["turnover_tax_percent"]["value"] == 3.5 and f["turnover_tax_percent"]["changed"] is True
    # qiymat haqiqatan ishlatiladi: buxgalteriya hisobotidagi foiz
    assert api.get("/api/v1/finance/accounting/tax").json()["tax_percent"] == 3.5
    # o'zgarmagan qiymat qayta yuborilsa — tarixga yozilmaydi
    assert api.put("/api/v1/modules/finance/settings", {"values": {"turnover_tax_percent": 3.5}}).json()["changed"] == []
    with schema_context("lazzat"):
        from core.models import AuditLog
        logs = AuditLog.objects.filter(model="ModuleSettings", object_id="finance")
        assert logs.count() == 1 and logs.first().before == {"turnover_tax_percent": 4, "auto_expense_from_purchases": False}


@pytest.mark.django_db
def test_secrets_survive_and_cannot_be_set_here(api, mods):
    assert api.put("/api/v1/modules/telegram/settings", {"values": {"bot_token": "o'g'irlangan"}}).status_code == 400
    assert api.put("/api/v1/modules/telegram/settings", {"values": {"staff_only": False, "welcome_text": "Salom!"}}).status_code == 200
    mods.refresh_from_db()
    tg = mods.settings["modules"]["telegram"]
    assert tg["bot_token"] == "111:BOT-SIR" and tg["webhook_secret"] == "WH-SIR" and tg["staff_only"] is False and tg["welcome_text"] == "Salom!"


@pytest.mark.django_db
def test_permissions_and_disabled_module(api, client, mods):
    assert api.put("/api/v1/modules/crm/settings", {"values": {"cashback_percent": 5}}).status_code == 404     # yoqilmagan
    assert api.put("/api/v1/modules/yoq/settings", {"values": {}}).status_code == 404
    api.post("/api/v1/access/users", {"phone": "+998 90 731 00 01", "full_name": "Kassir Ikki", "role_codes": ["cashier"], "branch_ids": []})
    from core.auth import issue_token
    from core.models import User
    with schema_context("lazzat"):
        tok = issue_token(User.objects.get(phone="+998907310001"), "lazzat")
    h = {**H, "HTTP_AUTHORIZATION": f"Bearer {tok}"}
    assert client.get("/api/v1/modules/settings", **h).status_code == 403
    r = client.put("/api/v1/modules/finance/settings", {"values": {"turnover_tax_percent": 1}}, content_type="application/json", **h)
    assert r.status_code == 403


def test_every_schema_default_is_valid():
    """Har modulning standart qiymati o'z sxemasidan o'tadi (aks holda formani ochib «Saqlash» bosganda xato chiqardi)."""
    from core import modsettings
    from core import modules as modreg
    n = 0
    for m in modreg.all_modules():
        for key, p in modsettings._props(m).items():
            assert modsettings.clean(m.code, {key: p.get("default")})[key] == p.get("default"), (m.code, key)
            n += 1
    assert n > 90
