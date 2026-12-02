"""
Smena boshqaruvi — smena menejeri ekrani (HR dagi jadval va davomat ustiga):

Station  — filialdagi ish joyi (kassa, issiq sex, zal, yetkazish…) va kamida necha kishi kerakligi.
Duty     — xodimning shu kungi o'rni va holati: qaysi joyda, kelmagan bo'lsa sababi, kimning o'rniga chiqqani.
           Yozuv faqat menejer o'zgartirganda yoki ogohlantirish yuborilganda yaratiladi; bo'lmasa joy lavozimdan olinadi.
Break    — tanaffus (boshlandi / tugadi).
Handover — smena topshirish-qabul qilish dalolati: avtomatik ko'rsatkichlar (savdo, xodimlar, kamchiliklar), tekshiruv bandlari,
           izohlar; topshiruvchi «Topshirdim» → qabul qiluvchi «Qabul qildim».
"""
from __future__ import annotations

from django.db import models
from django.utils import timezone

from core.models import Branch, TimeStamped, User
from modules.hr.models import Employee


class StationKind(models.TextChoices):
    CASH = "cash", "Kassa"
    KITCHEN = "kitchen", "Oshxona"
    HALL = "hall", "Zal"
    DELIVERY = "delivery", "Yetkazish va call"
    CLEAN = "clean", "Tozalik"
    LEAD = "lead", "Boshqaruv"
    OTHER = "other", "Boshqa"


class Station(TimeStamped):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="stations")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=StationKind.choices, default=StationKind.OTHER)
    need = models.PositiveSmallIntegerField(default=1, help_text="ish vaqtida kamida necha kishi turishi kerak")
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["branch_id", "sort_order", "id"]

    def __str__(self) -> str:
        return self.name


class Absence(models.TextChoices):
    NONE = "", "—"
    SICK = "sick", "Kasal"
    LEAVE = "leave", "Ruxsat bilan"
    NOSHOW = "noshow", "Sababsiz kelmadi"


class Duty(TimeStamped):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="duties")
    date = models.DateField(db_index=True)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    station = models.ForeignKey(Station, null=True, blank=True, on_delete=models.SET_NULL, related_name="duties")
    absence = models.CharField(max_length=8, choices=Absence.choices, blank=True, default="")
    covers = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="kimning o'rniga chiqdi")
    note = models.CharField(max_length=160, blank=True)
    alerted_at = models.DateTimeField(null=True, blank=True, help_text="kechikish haqida xabar yuborilgan vaqt")

    class Meta:
        unique_together = [("employee", "date")]
        ordering = ["date", "id"]


class Break(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="breaks")
    date = models.DateField(db_index=True)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["started_at"]

    @property
    def minutes(self) -> int:
        return int(((self.ended_at or timezone.now()) - self.started_at).total_seconds() // 60)


class HandoverKind(models.TextChoices):
    CHANGE = "change", "Smena almashuvi"
    CLOSE = "close", "Kunni yopish"


class HandoverStatus(models.TextChoices):
    DRAFT = "draft", "Qoralama"
    SENT = "sent", "Qabul kutilmoqda"
    ACCEPTED = "accepted", "Qabul qilindi"


class Handover(TimeStamped):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="handovers")
    date = models.DateField(db_index=True)
    kind = models.CharField(max_length=8, choices=HandoverKind.choices, default=HandoverKind.CHANGE)
    status = models.CharField(max_length=8, choices=HandoverStatus.choices, default=HandoverStatus.DRAFT, db_index=True)
    from_user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    to_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    snapshot = models.JSONField(default=dict, blank=True, help_text="topshirish paytidagi ko'rsatkichlar (o'zgarmaydi)")
    items = models.JSONField(default=list, blank=True, help_text='[{"code", "label", "ok": true|false|null, "note"}]')
    note = models.TextField(blank=True, help_text="smenada nima bo'ldi")
    next_note = models.TextField(blank=True, help_text="keyingi smenaga topshiriq")
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accept_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
