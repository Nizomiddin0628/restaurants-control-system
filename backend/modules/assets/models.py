"""
Investitsiya va aktivlar — filial ochilishidan yopilishigacha: nimaga qancha pul ketgan, qaysi jihoz qayerda,
kim uchun javobgar, holati va balans qiymati.

    Toifa → Aktiv (inventar raqami, QR, soni, narxi, sana, holati, mas'ul direktor)
    Investitsiya = aktivlar narxi + boshqa ochilish xarajatlari (ta'mir ishlari, loyiha, ruxsatnomalar…)
    Dalolatnoma (sanash): direktorga topshirish · direktor almashganda qayta qabul · rejali inventarizatsiya
      → har aktiv sanaladi → kamomad va shikast hisoblanadi → ikki tomon imzolaydi → aktivlar va mas'ul yangilanadi
    Ta'mir va servis · Yo'qotishlar (kamomad, shikast, hisobdan chiqarish)

Aktivlar direktorning shaxsiy mulki emas: kompaniya balansida qoladi, direktor dalolatnoma asosida javobgar.
"""
from __future__ import annotations

from django.db import models

from core.models import Branch, TimeStamped, User


class AssetCategory(TimeStamped):
    name = models.CharField(max_length=80)
    code = models.CharField(max_length=6, help_text="inventar raqami boshi: OSH, MEB, IT…")
    icon = models.CharField(max_length=8, blank=True)
    life_months = models.PositiveIntegerField(default=60, help_text="foydali xizmat muddati (oy) — amortizatsiya shu bo'yicha; 0 — eskirmaydi")
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class AssetStatus(models.TextChoices):
    IN_USE = "in_use", "Ishlatilmoqda"
    REPAIR = "repair", "Ta'mirda"
    STORED = "stored", "Omborda"
    LOST = "lost", "Yo'qolgan"
    WRITTEN_OFF = "written_off", "Hisobdan chiqarilgan"


class Condition(models.TextChoices):
    NEW = "new", "Yangi"
    GOOD = "good", "Yaxshi"
    WORN = "worn", "Eskirgan"
    BROKEN = "broken", "Singan"


class Asset(TimeStamped):
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="assets")
    category = models.ForeignKey(AssetCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="assets")
    name = models.CharField(max_length=160)
    inv_no = models.CharField(max_length=30, unique=True)
    qty = models.PositiveIntegerField(default=1, help_text="bir xil buyumlar bitta yozuvda: 48 ta stul")
    unit_cost = models.BigIntegerField(default=0, help_text="bittasining sotib olingan narxi, so'm")
    purchase_date = models.DateField(null=True, blank=True)
    supplier = models.CharField(max_length=120, blank=True)
    serial_no = models.CharField(max_length=80, blank=True)
    warranty_until = models.DateField(null=True, blank=True)
    location = models.CharField(max_length=60, blank=True, help_text="Oshxona, Zal, Bar, Ombor…")
    status = models.CharField(max_length=12, choices=AssetStatus.choices, default=AssetStatus.IN_USE)
    condition = models.CharField(max_length=8, choices=Condition.choices, default=Condition.GOOD)
    photo = models.ImageField(upload_to="assets/photos/", blank=True)
    note = models.TextField(blank=True)
    responsible = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="responsible_assets",
                                    help_text="mas'ul — dalolatnoma bo'yicha qabul qilgan direktor")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["category__sort_order", "name", "id"]

    def __str__(self) -> str:
        return f"{self.inv_no} {self.name}"

    @property
    def total_cost(self) -> int:
        return self.unit_cost * self.qty


class BranchStatus(models.TextChoices):
    PREPARING = "preparing", "Tayyorlanmoqda"
    ACTIVE = "active", "Faol"
    CLOSED = "closed", "Yopilgan"


class BranchInfo(TimeStamped):
    """Filial pasporti: ochilish sanasi, maydon, o'rinlar, hozirgi mas'ul direktor."""

    branch = models.OneToOneField(Branch, on_delete=models.CASCADE, related_name="asset_info")
    status = models.CharField(max_length=10, choices=BranchStatus.choices, default=BranchStatus.ACTIVE)
    opened_on = models.DateField(null=True, blank=True)
    area_m2 = models.PositiveIntegerField(default=0)
    seats = models.PositiveIntegerField(default=0)
    director = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="directed_branches")
    director_since = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)


class ExpenseKind(models.TextChoices):
    WORKS = "works", "Ta'mirlash va qurilish ishlari"
    DESIGN = "design", "Dizayn va loyiha"
    PERMITS = "permits", "Ruxsatnomalar va hujjatlar"
    MARKETING = "marketing", "Ochilish va reklama"
    RENT = "rent", "Ijara depoziti"
    OTHER = "other", "Boshqa xarajat"


class Expense(TimeStamped):
    """Aktiv bo'lmagan ochilish xarajati — investitsiyaga qo'shiladi (aktivlar narxi o'zi hisoblanadi)."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="asset_expenses")
    kind = models.CharField(max_length=10, choices=ExpenseKind.choices, default=ExpenseKind.OTHER)
    title = models.CharField(max_length=160)
    amount = models.BigIntegerField(default=0)
    date = models.DateField()
    supplier = models.CharField(max_length=120, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]


class CountKind(models.TextChoices):
    HANDOVER = "handover", "Direktorga topshirish"
    TAKEOVER = "takeover", "Direktor almashganda qayta qabul"
    INVENTORY = "inventory", "Inventarizatsiya"


class CountStatus(models.TextChoices):
    COUNTING = "counting", "Sanalmoqda"
    REVIEW = "review", "Imzoga tayyor"
    SIGNED = "signed", "Imzolangan"
    CANCELLED = "cancelled", "Bekor qilingan"


class Count(TimeStamped):
    """Dalolatnoma: aktivlar sanaladi, natija ikki tomon imzosi bilan tasdiqlanadi.
    from_user — topshiruvchi (eski direktor yoki brend egasi), to_user — qabul qiluvchi (yangi yoki joriy direktor)."""

    number = models.PositiveIntegerField(default=0)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="asset_counts")
    kind = models.CharField(max_length=10, choices=CountKind.choices, default=CountKind.INVENTORY)
    status = models.CharField(max_length=10, choices=CountStatus.choices, default=CountStatus.COUNTING)
    date = models.DateField()
    from_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="asset_counts_given")
    to_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="asset_counts_taken")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.TextField(blank=True)
    from_sign_name = models.CharField(max_length=120, blank=True)
    from_signed_at = models.DateTimeField(null=True, blank=True)
    from_absent = models.CharField(max_length=300, blank=True, help_text="topshiruvchi imzolay olmasa (ishdan ketgan) — sababi va kim tasdiqlagani")
    to_sign_name = models.CharField(max_length=120, blank=True)
    to_signed_at = models.DateTimeField(null=True, blank=True)
    sign_hash = models.CharField(max_length=64, blank=True, help_text="imzolangan natija izi (sha256) — keyin o'zgartirilmaganini tekshirish uchun")
    totals = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-date", "-number"]


class CountItem(models.Model):
    count = models.ForeignKey(Count, on_delete=models.CASCADE, related_name="items")
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="count_items")
    inv_no = models.CharField(max_length=30, blank=True)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=80, blank=True)
    category_id_snap = models.PositiveIntegerField(null=True, blank=True)
    location = models.CharField(max_length=60, blank=True)
    unit_value = models.BigIntegerField(default=0, help_text="sanash kunidagi balans qiymati (bittasi)")
    unit_cost = models.BigIntegerField(default=0, help_text="xarid narxi (bittasi) — kamomad o'rnini qoplash narxi")
    expected_qty = models.PositiveIntegerField(default=0)
    found_qty = models.PositiveIntegerField(null=True, blank=True, help_text="bo'sh — hali sanalmagan")
    broken_qty = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    is_extra = models.BooleanField(default=False, help_text="ro'yxatda yo'q, sanashda topilgan")
    checked_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    checked_at = models.DateTimeField(null=True, blank=True)
    photo = models.ImageField(upload_to="assets/counts/%Y/%m/", blank=True)

    class Meta:
        ordering = ["category", "name", "id"]


class RepairStatus(models.TextChoices):
    OPEN = "open", "Ta'mirda"
    DONE = "done", "Tuzatildi"


class Repair(TimeStamped):
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, related_name="repairs")
    problem = models.CharField(max_length=300)
    vendor = models.CharField(max_length=120, blank=True, help_text="usta yoki servis markazi")
    cost = models.BigIntegerField(default=0)
    status = models.CharField(max_length=6, choices=RepairStatus.choices, default=RepairStatus.OPEN)
    opened_at = models.DateField()
    closed_at = models.DateField(null=True, blank=True)
    reported_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["status", "-opened_at", "-id"]


class LossReason(models.TextChoices):
    MISSING = "missing", "Kamomad (topilmadi)"
    DAMAGED = "damaged", "Shikastlangan"
    STOLEN = "stolen", "O'g'irlangan"
    WRITTEN_OFF = "written_off", "Eskirgan, hisobdan chiqarildi"


class LossStatus(models.TextChoices):
    OPEN = "open", "Ochiq"
    COMPENSATED = "compensated", "Qoplandi"
    WRITTEN_OFF = "written_off", "Hisobdan chiqarildi"


class Loss(TimeStamped):
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="asset_losses")
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.SET_NULL, related_name="losses")
    count = models.ForeignKey(Count, null=True, blank=True, on_delete=models.SET_NULL, related_name="losses")
    name = models.CharField(max_length=160)
    inv_no = models.CharField(max_length=30, blank=True)
    qty = models.PositiveIntegerField(default=1)
    amount = models.BigIntegerField(default=0)
    reason = models.CharField(max_length=12, choices=LossReason.choices, default=LossReason.MISSING)
    status = models.CharField(max_length=12, choices=LossStatus.choices, default=LossStatus.OPEN)
    responsible = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="asset_losses",
                                    help_text="shu vaqtda javobgar bo'lgan direktor")
    date = models.DateField()
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-date", "-id"]


class DocKind(models.TextChoices):
    RECEIPT = "receipt", "Xarid cheki"
    INVOICE = "invoice", "Hisob-faktura"
    WARRANTY = "warranty", "Kafolat"
    CONTRACT = "contract", "Shartnoma"
    ACT = "act", "Dalolatnoma"
    OTHER = "other", "Boshqa hujjat"


class AssetDoc(TimeStamped):
    asset = models.ForeignKey(Asset, null=True, blank=True, on_delete=models.CASCADE, related_name="docs")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.CASCADE, related_name="asset_docs")
    kind = models.CharField(max_length=10, choices=DocKind.choices, default=DocKind.OTHER)
    title = models.CharField(max_length=160, blank=True)
    file = models.FileField(upload_to="assets/docs/%Y/%m/")
    uploaded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]
