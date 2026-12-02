"""
Mehmonlar fikri — stoldagi QR kod orqali baho va fikr, shikoyatni hal qilish.

QrPoint: QR kod turadigan joy (stol, kassa, yetkazib berish paketi). Mehmon telefon kamerasi bilan o'qiydi → /f/<token>/ sahifasi.
Feedback: umumiy baho 1–5, yo'nalishlar bo'yicha baho (taom, xizmat, tozalik, tezlik), izoh, xohlasa ism va telefon.
Baho 1–3 bo'lsa — bu shikoyat: holati «yangi» → «ishda» → «hal qilindi» (nima qilingani yoziladi), vazifaga aylantirish mumkin.
"""
from __future__ import annotations

import uuid

from django.db import models

from core.models import Branch, TimeStamped, User

ASPECTS = [("food", "Taom"), ("service", "Xizmat"), ("clean", "Tozalik"), ("speed", "Tezlik")]
LOW = 3     # shu va undan past baho — shikoyat


class PointKind(models.TextChoices):
    TABLE = "table", "Stol"
    CASHIER = "cashier", "Kassa"
    DELIVERY = "delivery", "Yetkazib berish"
    OTHER = "other", "Boshqa joy"


class QrPoint(TimeStamped):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="guest_points")
    kind = models.CharField(max_length=10, choices=PointKind.choices, default=PointKind.TABLE)
    label = models.CharField(max_length=60, help_text="mehmonga va hisobotda ko'rinadigan nom: «Stol 5», «Kassa»")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    table_id = models.PositiveIntegerField(null=True, blank=True, help_text="zal xaritasidagi stol (bo'lsa)")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["branch_id", "id"]

    def __str__(self) -> str:
        return self.label


class Status(models.TextChoices):
    NEW = "new", "Yangi"
    WORK = "work", "Ishda"
    DONE = "done", "Hal qilindi"


class Source(models.TextChoices):
    QR = "qr", "QR kod"
    STAFF = "staff", "Xodim yozdi"
    PHONE = "phone", "Telefon"


class Feedback(TimeStamped):
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="guest_feedback")
    point = models.ForeignKey(QrPoint, null=True, blank=True, on_delete=models.SET_NULL, related_name="feedback")
    place = models.CharField(max_length=60, blank=True, help_text="joy nomi (snapshot): «Stol 5»")
    rating = models.PositiveSmallIntegerField(db_index=True)
    aspects = models.JSONField(default=dict, blank=True, help_text='{"food": 5, "service": 4, "clean": 5, "speed": 3}')
    comment = models.TextField(blank=True)
    name = models.CharField(max_length=80, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    source = models.CharField(max_length=6, choices=Source.choices, default=Source.QR)
    status = models.CharField(max_length=5, choices=Status.choices, default=Status.DONE, db_index=True,
                              help_text="faqat shikoyat (past baho) uchun ma'noli; yaxshi baho darhol «hal qilindi»")
    resolution = models.TextField(blank=True, help_text="nima qilindi (mehmonga qo'ng'iroq, kompensatsiya, xodim bilan suhbat…)")
    resolved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    task_id = models.PositiveIntegerField(null=True, blank=True, help_text="shikoyatdan ochilgan vazifa")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_complaint(self) -> bool:
        return self.rating <= LOW
