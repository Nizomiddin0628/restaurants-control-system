"""Mavjud restoranlar rollariga «Mehmonlar fikri» ruxsatlari (yangi restoranlarda SYSTEM_ROLES orqali).
Filial menejeri — o'z filiali fikrlarini ko'radi va shikoyatni hal qiladi; marketolog — ko'radi."""
from django.db import migrations

GRANTS = {"manager": ["guest.view", "guest.manage"], "marketer": ["guest.view"]}


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    for code, perms in GRANTS.items():
        for r in Role.objects.filter(code=code):
            cur = list(r.permissions or [])
            add = [p for p in perms if p not in cur and "guest.*" not in cur]
            if add:
                r.permissions = cur + add
                r.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("guest", "0001_initial"), ("core", "0001_initial")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
