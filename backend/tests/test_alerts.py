"""
v64: Rahbar hisobotlari Telegram'da (AIDA uslubida): /hisobotlar → turi → filiallar → «Qo'llash»;
voqea ogohlantirishi faqat mos filial chatiga; jadvaldagi hisobot bir vaqtda bir marta; xodim sozlay olmaydi; panel ro'yxati va namuna.
"""
import json
import os
from datetime import timedelta

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context

H = {"HTTP_HOST": "lazzat.testserver"}


@pytest.fixture
def tg(tenant, monkeypatch):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "telegram", "pos", "catalog", "guest"}))
    calls = []

    def fake_call(method, payload, token=None):
        calls.append((method, payload))
        return {"ok": True, "result": {"message_id": 77}}
    import integrations.telegram as itg
    monkeypatch.setattr(itg, "call", fake_call)
    from django.core.cache import cache
    cache.clear()
    with schema_context("lazzat"):
        from core.models import Branch, Membership, Role, User
        from modules.telegram.models import AlertSub
        AlertSub.objects.all().delete()
        owner = User.objects.get(phone="+998901234567")
        User.objects.filter(telegram_id=7001).exclude(pk=owner.pk).update(telegram_id=None)
        owner.telegram_id = 7001
        owner.save(update_fields=["telegram_id"])
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Ikkinchi filial")
        w_role, _ = Role.objects.get_or_create(code="waiter", defaults={"name": "Ofitsiant", "permissions": ["pos.sell"]})
        waiter, _ = User.objects.get_or_create(phone="+998900000555", defaults={"full_name": "Ofitsiant T"})
        Membership.objects.get_or_create(user=waiter, role=w_role)
        User.objects.filter(pk=waiter.pk).update(telegram_id=7002)
        yield {"calls": calls, "b1": b1, "b2": b2}


def _use_tenant():
    from django.db import connection

    from public.models import Tenant
    t = Tenant.objects.get(slug="lazzat")
    connection.set_tenant(t)
    return t


def _hook(client, update):
    return client.post("/api/v1/telegram/webhook", data=json.dumps(update), content_type="application/json",
                       HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=os.environ.get("TELEGRAM_WEBHOOK_SECRET", "restopos"), **H)


def _cmd(chat, text, frm=None, title=None):
    c = {"id": chat, "type": "group" if chat < 0 else "private", **({"title": title} if title else {})}
    return {"update_id": 1, "message": {"message_id": 5, "chat": c, "from": {"id": frm or chat}, "text": text}}


def _btn(chat, data, frm=None):
    return {"update_id": 2, "callback_query": {"id": "q1", "from": {"id": frm or chat}, "data": data,
                                               "message": {"message_id": 77, "chat": {"id": chat, "type": "group" if chat < 0 else "private", "title": "Rahbarlar"}}}}


def _texts(calls, method="sendMessage"):
    return [p.get("text", "") for m, p in calls if m == method]


@pytest.mark.django_db
def test_connect_flow_in_group_and_staff_refused(client, tg):
    _hook(client, _cmd(-100500, "/hisobotlar@restopos_bot", frm=7001, title="Rahbarlar"))
    menu = [p for m, p in tg["calls"] if m == "sendMessage"][-1]
    assert "Hisobot va ogohlantirishlar" in menu["text"]
    codes = [r[0]["callback_data"] for r in menu["reply_markup"]["inline_keyboard"][:-1]]
    assert "al:k:cancel" in codes and "al:k:revenue" in codes and len(codes) == 10
    # «Bekor qilingan cheklar» → faqat 1-filial → Qo'llash
    _hook(client, _btn(-100500, "al:k:cancel", frm=7001))
    _hook(client, _btn(-100500, f"al:b:cancel:{tg['b2'].pk}", frm=7001))       # 2-filialni olib tashlash
    _hook(client, _btn(-100500, "al:ok:cancel", frm=7001))
    # «Tarmoq tushumi» → hammasi → darhol namuna keladi
    _hook(client, _btn(-100500, "al:k:revenue", frm=7001))
    _hook(client, _btn(-100500, "al:ok:revenue", frm=7001))
    assert any("Namuna" in t and "Tarmoq tushumi" in t for t in _texts(tg["calls"]))
    with schema_context("lazzat"):
        from modules.telegram.models import AlertSub
        c = AlertSub.objects.get(chat_id=-100500, kind="cancel")
        r = AlertSub.objects.get(chat_id=-100500, kind="revenue")
        assert c.chat_title == "Rahbarlar" and tg["b2"].pk not in c.branch_ids and tg["b1"].pk in c.branch_ids
        assert r.branch_ids == [] and r.enabled
    # ofitsiant: na menyu, na tugma
    _hook(client, _cmd(7002, "/hisobotlar"))
    assert "faqat rahbarlar" in _texts(tg["calls"])[-1]
    _hook(client, _btn(-100500, "al:del:cancel", frm=7002))
    assert any(m == "answerCallbackQuery" and p.get("show_alert") for m, p in tg["calls"])
    with schema_context("lazzat"):
        assert AlertSub.objects.get(chat_id=-100500, kind="cancel").enabled
    # rahbar o'chiradi
    _hook(client, _btn(-100500, "al:del:cancel", frm=7001))
    with schema_context("lazzat"):
        assert not AlertSub.objects.get(chat_id=-100500, kind="cancel").enabled


@pytest.mark.django_db
def test_cancel_alert_goes_only_to_matching_branch(client, api, tg, django_capture_on_commit_callbacks):
    with schema_context("lazzat"):
        t = _use_tenant()
        from modules.telegram.models import AlertSub
        AlertSub.objects.create(chat_id=-1, kind="cancel", branch_ids=[tg["b1"].pk])
        AlertSub.objects.create(chat_id=-2, kind="cancel", branch_ids=[tg["b2"].pk])
        AlertSub.objects.create(chat_id=-3, kind="cancel", branch_ids=[], enabled=False)
        from core.events import emit
        from modules.pos.models import Order
        o = Order.objects.create(number=99001, branch=tg["b1"], total=52000, subtotal=52000, cancel_reason="Mijoz voz kechdi")
        with django_capture_on_commit_callbacks(execute=True):
            emit("pos.order_cancelled", {"order_id": o.pk, "number": o.number}, tenant=t)
    sends = [p for m, p in tg["calls"] if m == "sendMessage"]
    assert [p["chat_id"] for p in sends] == [-1] and "52 000" in sends[0]["text"] and "Mijoz voz kechdi" in sends[0]["text"]


@pytest.mark.django_db
def test_scheduled_report_sent_once_per_slot(tg):
    with schema_context("lazzat"):
        t = _use_tenant()
        from modules.telegram import alerts
        from modules.telegram.models import AlertSub
        s = AlertSub.objects.create(chat_id=-9, kind="revenue")
        now = timezone.localtime().replace(hour=15, minute=7, second=0, microsecond=0)
        assert alerts.tick(t, now) == 1
        assert alerts.tick(t, now + timedelta(minutes=5)) == 0          # shu vaqt allaqachon yuborilgan
        assert alerts.tick(t, now.replace(hour=14)) == 0                 # vaqti hali kelmagan
        s.refresh_from_db()
        assert any(k.endswith("T1500") for k in s.sent) and s.last_sent_at
    assert any("Tarmoq tushumi" in t and "LFL" in t for t in _texts(tg["calls"]))


@pytest.mark.django_db
def test_panel_list_preview_and_toggle(client, api, tg):
    with schema_context("lazzat"):
        from modules.telegram.models import AlertSub
        s = AlertSub.objects.create(chat_id=-77, chat_title="Rahbarlar", kind="daily", branch_ids=[tg["b1"].pk])
    r = api.get("/api/v1/bot/alerts").json()
    assert len(r["kinds"]) == 10 and r["subs"][0]["title"] == "Kunlik hisobot" and r["subs"][0]["group"] is True
    assert "Kunlik hisobot" in api.get("/api/v1/bot/alerts/preview?kind=daily").json()["text"]
    assert api.get("/api/v1/bot/alerts/preview?kind=xyz").status_code == 404
    assert api.patch(f"/api/v1/bot/alerts/{s.pk}", {"enabled": False}).json()["enabled"] is False
    assert api.delete(f"/api/v1/bot/alerts/{s.pk}").json()["ok"]
