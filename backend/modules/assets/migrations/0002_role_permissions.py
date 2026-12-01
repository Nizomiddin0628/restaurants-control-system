"""Mavjud restoranlar rollariga aktivlar ruxsatlari (yangi restoranlarda SYSTEM_ROLES orqali).
Filial menejeri (direktor) — o'z filiali aktivlarini ko'radi, sanaydi va dalolatnomani imzolaydi; buxgalter — ko'radi."""
from django.db import migrations

GRANTS = {"manager": ["assets.view", "assets.count"], "accountant": ["assets.view"]}


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    for code, perms in GRANTS.items():
        for r in Role.objects.filter(code=code):
            cur = list(r.permissions or [])
            add = [p for p in perms if p not in cur]
            if add:
                r.permissions = cur + add
                r.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("assets", "0001_initial"), ("core", "0001_initial")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
