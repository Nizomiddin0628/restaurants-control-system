"""Jonli demo (yangi bo'limlar): mehmon fikri, kirishlar, yetkazish, nazorat, ta'mir — xatosiz to'ldiradi va takrorlamaydi;
5 daqiqalik `ai_tick` faqat `demo_live` yoqilgan restoranda ishlatadi."""
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone
from django_tenants.utils import schema_context


@pytest.mark.django_db
def test_live_extras_fill_and_are_idempotent(tenant):
    import random

    from public import live
    from public.services import set_modules
    with schema_context("lazzat"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "guest", "delivery", "assets", "hr", "shift"}))
        from core.models import Branch, LoginEvent
        from modules.guest.models import Feedback, QrPoint
        b = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        QrPoint.objects.create(branch=b, label="Stol 1")
        now = timezone.localtime().replace(hour=21, minute=30)
        start = now - timedelta(days=3)
        rnd = random.Random(1)
        n1 = live._guest(tenant, start, now, rnd)
        assert n1 >= 4 and Feedback.objects.count() == n1
        assert live._guest(tenant, start, now, rnd) == 0                                     # ikkinchi marta qo'shmaydi
        assert not Feedback.objects.filter(rating__lte=3, created_at__lt=now - timedelta(days=2)).exclude(status="done").exists()
        m1 = live._logins(tenant, start, now, rnd)
        assert m1 >= 1 and LoginEvent.objects.filter(at__gt=now).count() == 0
        assert live._logins(tenant, start, now, rnd) == 0
        for fn in (live._delivery, live._control, live._repairs, live._smena):
            assert fn(tenant, start, now, rnd) >= 0
        # davomat: kelish/ketish vaqti hech qachon kelajakda yozilmaydi
        from modules.hr.models import Attendance
        real_now = timezone.localtime()
        live._people(real_now.date(), real_now, rnd)
        assert not Attendance.objects.filter(check_in__gt=real_now).exists()
        assert not Attendance.objects.filter(check_out__gt=real_now).exists()


@pytest.mark.django_db
def test_ai_tick_runs_live_only_when_enabled(tenant, capsys):
    from public.live import KEY, is_live
    assert not is_live(tenant)
    call_command("ai_tick", slug="lazzat")
    assert "jonli demo" not in capsys.readouterr().out
    tenant.settings = {**(tenant.settings or {}), KEY: True}
    tenant.save(update_fields=["settings"])
    call_command("ai_tick", slug="lazzat")                                                   # savdo tarixi yo'q — jim o'tadi, xato bermaydi
    assert "jonli demo —" not in capsys.readouterr().err
