"""Bilimlar bazasi: bo'limlar (KbSpace), standartning bo'limi va «qoralama» holati.
Mavjud standartlar yo'qolmaydi: eski «bo'lim» nomi bo'yicha tayyor bo'limlarga joylanadi, nomi mavzu bo'lib qoladi."""
import django.db.models.deletion
from django.db import migrations, models

# eski bo'lim nomi → (yangi bo'lim, belgi, tavsif)
KNOWN = {
    "Gigiyena": ("Xavfsizlik va gigiyena", "🛡️", "Gigiyena, tozalik, yong'in va mehnat xavfsizligi"),
    "Xavfsizlik": ("Xavfsizlik va gigiyena", "🛡️", "Gigiyena, tozalik, yong'in va mehnat xavfsizligi"),
    "Oshxona": ("Oshxona va ishlab chiqarish", "🍳", "Tayyorlash, saqlash, uskunalar"),
    "Xizmat": ("Xizmat va mijozlar", "🤝", "Mehmonni kutib olish, shikoyatlar, allergenlar"),
    "Kassa": ("Kassa va moliya", "💳", "Kassa ochish-yopish, qaytarish, inkassatsiya"),
    "Yetkazib berish": ("Yetkazib berish", "🛵", "Qadoqlash va kuryerlar ishi"),
}
OTHER = ("Umumiy standartlar", "📘", "Boshqa bo'limlarga kirmagan qoidalar")


def place(apps, schema_editor):
    Standard = apps.get_model("training", "Standard")
    KbSpace = apps.get_model("training", "KbSpace")
    cache = {}
    for s in Standard.objects.filter(space__isnull=True).order_by("sort_order", "id"):
        name, icon, desc = KNOWN.get(s.category, OTHER)
        if name not in cache:
            cache[name] = KbSpace.objects.filter(name=name).first() or KbSpace.objects.create(
                name=name, icon=icon, description=desc, sort_order=KbSpace.objects.count())
        s.space = cache[name]
        s.save(update_fields=["space"])


class Migration(migrations.Migration):
    dependencies = [("training", "0005_demo_video")]
    operations = [
        migrations.CreateModel(
            name="KbSpace",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=80)),
                ("icon", models.CharField(blank=True, help_text="emoji", max_length=16)),
                ("description", models.CharField(blank=True, max_length=200)),
                ("topics", models.JSONField(blank=True, default=list, help_text="['Gigiyena', 'Tozalik', ...]")),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ["sort_order", "id"]},
        ),
        migrations.AddField(
            model_name="standard", name="space",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="articles", to="training.kbspace"),
        ),
        migrations.AddField(
            model_name="standard", name="is_draft",
            field=models.BooleanField(default=False, help_text="qoralama — xodimlar ko'rmaydi (tayyor namunalar shunday qo'shiladi)"),
        ),
        migrations.AlterField(
            model_name="standard", name="category",
            field=models.CharField(blank=True, help_text="bo'lim ichidagi mavzu", max_length=60),
        ),
        migrations.RunPython(place, migrations.RunPython.noop),
    ]
