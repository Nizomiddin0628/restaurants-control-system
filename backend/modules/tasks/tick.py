"""
Serverdagi davriy ishlar (har 5 daqiqada, systemd timer → manage.py ai_tick). Celery serverda ishlatilmaydi,
shuning uchun takroriy vazifalar va kechikish xabarlari ham shu yerdan yuritiladi. Har ish o'zi takrorlanishdan himoyalangan:
  • bugungi chek-listlarni ochish (bor bo'lsa — tegmaydi) va muddati o'tganlar haqida mas'ulga xabar (bir marta);
  • takroriy vazifalar — soat 06:00 dan keyin, kuniga bir marta (last_created_on);
  • muddati o'tgan vazifalar — nazoratchiga xabar (20 soatda bir marta; faqat oxirgi 7 kunda kechikkanlar).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

log = logging.getLogger(__name__)


def run(tenant) -> dict:
    from . import checklists, services
    out = {"checklists": 0, "alerts": 0, "recurring": 0, "overdue": 0}
    for key, fn in (("checklists", checklists.ensure_day), ("alerts", lambda: checklists.alert_overdue(tenant))):
        try:
            out[key] = fn()
        except Exception:  # bitta ishdagi xato boshqalarini to'xtatmasin
            log.exception("tick %s: %s", tenant.slug, key)

    class _Req:
        auth = None

    _Req.tenant = tenant
    if timezone.localtime().hour >= 6:
        try:
            out["recurring"] = services.run_recurrences(_Req())
        except Exception:
            log.exception("tick %s: recurring", tenant.slug)
    try:
        out["overdue"] = services.escalate_overdue(_Req(), since=timezone.now() - timedelta(days=7))
    except Exception:
        log.exception("tick %s: overdue", tenant.slug)
    return out
