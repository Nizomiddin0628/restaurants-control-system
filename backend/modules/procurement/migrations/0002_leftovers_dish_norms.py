# v70: qoldiq hisobi va ertangi xarid ro'yxati (taom me'yorlari)

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_image_url"),
        ("core", "0002_normalize_phones"),
        ("inventory", "0003_produce_permission"),
        ("procurement", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="LeftoverCount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("number", models.PositiveIntegerField(editable=False, unique=True)),
                ("date", models.DateField(db_index=True, default=django.utils.timezone.localdate)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("branch", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="core.branch")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-date", "-number"]},
        ),
        migrations.CreateModel(
            name="LeftoverLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("qty", models.DecimalField(decimal_places=3, help_text="sanab topilgani, bazaviy birlikda", max_digits=14)),
                ("system_qty", models.DecimalField(decimal_places=3, default=0, help_text="hisob paytida tizimda ko'ringan qoldiq", max_digits=14)),
                ("count", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lines", to="procurement.leftovercount")),
                ("ingredient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="leftover_lines", to="inventory.ingredient")),
            ],
            options={"ordering": ["id"]},
        ),
        migrations.CreateModel(
            name="DishNorm",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("portions", models.DecimalField(decimal_places=2, default=0, help_text="kuniga necha porsiya tayyorlanadi", max_digits=10)),
                ("product", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="daily_norm", to="catalog.product")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
