"""v67: mavjud restoranlar rollariga «Zagotovka tayyorlash» ruxsati (yangi restoranlarda — SYSTEM_ROLES orqali).
Oshpaz va smena menejeri partiyani boshlaydi va «tayyor» deydi; filial menejerida inventory.* allaqachon bor."""
from django.db import migrations

GRANTS = {"cook": ["inventory.produce"], "shift_manager": ["inventory.produce"]}


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    for code, perms in GRANTS.items():
        for r in Role.objects.filter(code=code):
            cur = list(r.permissions or [])
            add = [p for p in perms if p not in cur and "inventory.*" not in cur and "*" not in cur]
            if add:
                r.permissions = cur + add
                r.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_production"), ("core", "0001_initial")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
