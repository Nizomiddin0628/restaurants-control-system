"""Mavjud restoranlarga: yangi «Smena menejeri» roli va «Smena boshqaruvi» ruxsatlari (yangi restoranlarda SYSTEM_ROLES orqali).
Filial menejeri — hammasi; buxgalter — ko'radi (ish soatlari)."""
from django.db import migrations

GRANTS = {"manager": ["shift.*"], "accountant": ["shift.view"]}
SHIFT_MANAGER = ["shift.*", "pos.*", "delivery.*", "kds.*", "tables.*", "reservations.*", "core.dashboard.view", "catalog.view", "inventory.view",
                 "crm.view", "guest.view", "tasks.view", "tasks.create", "tasks.edit", "hr.view", "training.view", "projects.view"]


def grant(apps, schema_editor):
    Role = apps.get_model("core", "Role")
    if not Role.objects.exists():                     # public sxema yoki hali rol yaratilmagan restoran
        return
    Role.objects.get_or_create(code="shift_manager", defaults={
        "name": "Smena menejeri", "permissions": SHIFT_MANAGER, "is_system": True, "level": 30,
        "description": "Smenani boshqaradi: kim keldi, kim qayerda, kassa, yetkazish; smenani topshiradi va qabul qiladi"})
    for code, perms in GRANTS.items():
        for r in Role.objects.filter(code=code):
            cur = list(r.permissions or [])
            add = [p for p in perms if p not in cur and "*" not in cur]
            if add:
                r.permissions = cur + add
                r.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("shift", "0001_initial"), ("core", "0007_join_password")]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
