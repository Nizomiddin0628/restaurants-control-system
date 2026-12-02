"""
Demo restoranning bo'sh bo'limlarini to'ldirish (standartlar, o'zgarishlar tarixi, yordam murojaatlari).
    python manage.py demo_fill                  (namuna, lazzat va settings["demo"] = True bo'lganlar)
    python manage.py demo_fill --slug namuna
Idempotent: har qadam bir marta. Haqiqiy restoranlarga tegmaydi. Batafsil: public/demo_fill.py
"""
from django.core.management.base import BaseCommand
from django.db import connection
from django_tenants.utils import schema_context


class Command(BaseCommand):
    help = "Demo restoran: bo'sh qolgan bo'limlarni haqiqiy ishlayotgandek to'ldirish"

    def add_arguments(self, parser):
        parser.add_argument("--slug", action="append", default=[], help="faqat shu restoran")
        parser.add_argument("--redo", action="append", default=[], choices=["standards", "kb", "audits", "checklists", "assets", "guest", "shift"], help="shu qadamni qaytadan (bir xil natija beradi)")

    def handle(self, *args, **o):
        from public.demo_fill import fill
        from public.demo_refresh import demo_tenants
        ts = [t for t in demo_tenants(o["slug"] or None) if t.slug == "namuna" or o["slug"]]
        if not ts:
            self.stdout.write("Demo restoran topilmadi — hech narsa o'zgarmadi.")
            return
        for t in ts:
            with schema_context(t.schema_name):
                connection.set_tenant(t)
                if o["redo"]:
                    from public.models import Tenant
                    st = dict(t.settings or {}); df = dict(st.get("demo_fill") or {})
                    for k in o["redo"]:
                        df.pop(k, None)
                    st["demo_fill"] = df; Tenant.objects.filter(pk=t.pk).update(settings=st); t.settings = st
                try:
                    r = fill(t)
                except Exception as e:   # bitta restorandagi xato boshqalarini to'xtatmasin
                    self.stdout.write(self.style.WARNING(f"{t.slug}: xato — {e}"))
                    continue
            self.stdout.write(f"{t.slug}: " + ", ".join(f"{k} {v}" for k, v in r.items()))
        self.stdout.write(self.style.SUCCESS("Demo to'ldirildi."))
