"""v71 demo: buxgalteriya — shu oyning avans kuni (10-sana) xodimlarning yarmiga avans.

Faqat namuna/lazzat demo to'ldirish va jonli demo uchun. Qayta ishga tushsa takrorlamaydi:
shu oyga avans yozilgan bo'lsa hech narsa qilmaydi. To'langan oylarga tegmaydi.
"""
from __future__ import annotations

import random

from django.utils import timezone

ADVANCE_DAY = 10
NOTES = ("Avans", "Avans", "Avans", "Oila uchun", "Ijara uchun", "Bayramga")


def advances(rnd: random.Random | None = None, *, today=None) -> int:
    """Shu oyning 10-sanasidan keyin: qoralama oyligi bor xodimlarning taxminan yarmiga oylikning 30–40% avans."""
    from modules.hr.models import PayrollStatus, Payslip, SalaryAdvance

    from .accounting import add_advance
    rnd = rnd or random.Random(71)
    today = today or timezone.localdate()
    if today.day < ADVANCE_DAY:
        return 0
    first = today.replace(day=1)
    if SalaryAdvance.objects.filter(date__gte=first, date__lte=today).exists():
        return 0
    slips = list(Payslip.objects.filter(period=first, status=PayrollStatus.DRAFT, total__gt=0).select_related("employee").order_by("id"))
    n = 0
    for sl in slips:
        if not sl.employee.is_active or rnd.random() > 0.55:
            continue
        gross = sl.total + sl.advance
        amount = int(round(gross * rnd.choice((0.3, 0.35, 0.4)) / 100_000) * 100_000)
        if amount <= 0:
            continue
        add_advance(employee_id=sl.employee_id, amount=amount, day=first.replace(day=ADVANCE_DAY),
                    method=rnd.choice(("cash", "cash", "card")), note=rnd.choice(NOTES))
        n += 1
    return n
