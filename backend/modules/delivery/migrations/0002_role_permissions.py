"""Mavjud restoranlar rollariga «Yetkazib berish» ruxsatlari (yangi restoranlarda SYSTEM_ROLES orqali).
Filial menejeri va kassir — taxtani ko'radi, buyurtma oladi va kuryerga beradi; kuryer — faqat o'z buyurtmalari."""
from django.db import migrations

GRANTS = {"manager": ["delivery.view", "delivery.manage"], "cashier": ["delivery.view", "delivery.manage"], "courier": ["delivery.courier"]}


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    for code, perms in GRANTS.items():
        for r in Role.objects.filter(code=code):
            cur = list(r.permissions or [])
            add = [p for p in perms if p not in cur and "delivery.*" not in cur]
            if add:
                r.permissions = cur + add
                r.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("delivery", "0001_initial"), ("core", "0001_initial")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
