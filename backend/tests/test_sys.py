"""Xavfsizlik (kirish tarixi, yangi qurilma, Telegram'siz rahbar) va Integratsiyalar (holatlar, kalitlar ko'rinmaydi)."""
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H0 = "lazzat.testserver"


def _user(phone, name, role_code):
    from core.auth import issue_token
    from core.models import Membership, Role, User
    u, _ = User.objects.get_or_create(phone=phone, defaults={"full_name": name})
    Membership.objects.get_or_create(user=u, role=Role.objects.get(code=role_code))
    return u, {"HTTP_HOST": H0, "HTTP_AUTHORIZATION": f"Bearer {issue_token(u, 'lazzat')}"}


@pytest.mark.django_db
def test_security_overview(api, client):
    from core.models import LoginEvent
    with schema_context("lazzat"):
        u, _ = _user("+998900006001", "Sardor Aliyev", "cashier")
        _, hc = _user("+998900006002", "Oshpaz Test", "cook")
        now = timezone.now()
        for dev, ago, method in [("Chrome · Windows", 20, "telegram"), ("Chrome · Windows", 3, "telegram"), ("Safari · iPhone", 1, "password")]:
            e = LoginEvent.objects.create(user=u, method=method, device=dev, ip="84.54.70.2")
            LoginEvent.objects.filter(pk=e.pk).update(at=now - timedelta(days=ago))
        old, _ = _user("+998900006003", "Eski Xodim", "waiter")
        e = LoginEvent.objects.create(user=old, method="telegram", device="Chrome · Android")
        LoginEvent.objects.filter(pk=e.pk).update(at=now - timedelta(days=45))
    d = api.get("/api/v1/sys/security?days=7").json()
    mine = [x for x in d["logins"] if x["user"] == "Sardor Aliyev"]
    assert [x["new_device"] for x in mine] == [True, False]                 # iPhone — yangi; Windows — odatdagi
    assert d["kpi"]["new_devices"] == 1 and d["kpi"]["by_password"] >= 1 and d["kpi"]["stale"] == 1
    titles = [x["title"] for x in d["attention"]]
    assert any("Sardor Aliyev — yangi qurilmadan kirdi" in t for t in titles)
    assert any("Eski Xodim" in t and "kundan beri kirmagan" in t for t in titles)
    assert next(x for x in d["attention"] if "yangi qurilmadan" in x["title"])["action"] == "logout"
    row = next(p for p in d["people"] if p["name"] == "Sardor Aliyev")
    assert row["devices"] == 2 and row["telegram"] is False and row["full"] is False
    assert client.get("/api/v1/sys/security", **hc).status_code == 403    # oshpaz ko'rmaydi


@pytest.mark.django_db
def test_integrations_status_hides_keys(api, client, tenant):
    d = api.get("/api/v1/sys/integrations").json()
    items = {i["code"]: i for g in d["groups"] for i in g["items"]}
    assert items["payme"]["status"] == "setup" and items["excel"]["status"] == "auto" and items["fiscal"]["status"] == "none"
    api.put("/api/v1/payments/settings", {"payme_merchant_id": "m-123", "payme_key": "juda-maxfiy-kalit", "click_service_id": "", "click_merchant_id": "",
                                          "click_merchant_user_id": "", "click_secret_key": ""})
    r = api.get("/api/v1/sys/integrations")
    items = {i["code"]: i for g in r.json()["groups"] for i in g["items"]}
    assert items["payme"]["status"] == "on" and items["click"]["status"] == "setup"
    assert "juda-maxfiy-kalit" not in r.content.decode() and "m-123" not in r.content.decode()
    with schema_context("lazzat"):
        _, hc = _user("+998900006004", "Oshpaz Ikki", "cook")
    assert client.get("/api/v1/sys/integrations", **hc).status_code == 403
