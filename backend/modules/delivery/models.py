"""
Yetkazib berish — kuryerlar navbati, buyurtmani kuryerga tayinlash, va'da qilingan vaqt, tarix.

Delivery: kassadagi buyurtmaga (pos.Order, turi «yetkazib berish») bog'langan yetkazish yozuvi: manzil, holat, kuryer, vaqtlar.
    tayyorlanmoqda → tayyor → yo'lda → yetkazildi (yoki bekor qilindi)
Courier: kuryer va uning holati: ishda emas / navbatda / yo'lda / qaytmoqda / tanaffusda. Navbat — `state_at` bo'yicha (kim oldin kelgan).
Chek kassada yopiladi: yetkazilgan, lekin to'lovi belgilanmagan buyurtmalar «yopilmagan cheklar»da turadi.
"""
from __future__ import annotations

from django.db import models
from django.utils import timezone

from core.models import Branch, TimeStamped, User
from modules.pos.models import Order


class Transport(models.TextChoices):
    FOOT = "foot", "Piyoda"
    BIKE = "bike", "Velosiped"
    MOTO = "moto", "Moped"
    CAR = "car", "Mashina"


class CourierState(models.TextChoices):
    OFF = "off", "Ishda emas"
    QUEUE = "queue", "Navbatda"
    WAY = "way", "Yo'lda"
    BACK = "back", "Qaytmoqda"
    BREAK = "break", "Tanaffusda"


class Courier(TimeStamped):
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="courier")
    name = models.CharField(max_length=80)
    phone = models.CharField(max_length=20, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="couriers")
    transport = models.CharField(max_length=5, choices=Transport.choices, default=Transport.MOTO)
    is_active = models.BooleanField(default=True)
    state = models.CharField(max_length=5, choices=CourierState.choices, default=CourierState.OFF, db_index=True)
    state_at = models.DateTimeField(default=timezone.now, help_text="holat qachon o'zgargan (navbat tartibi shu bo'yicha)")
    back_at = models.DateTimeField(null=True, blank=True, help_text="taxminan qachon qaytadi")

    class Meta:
        ordering = ["state_at", "id"]

    def __str__(self) -> str:
        return self.name


class Status(models.TextChoices):
    COOKING = "cooking", "Tayyorlanmoqda"
    READY = "ready", "Tayyor"
    WAY = "way", "Yo'lda"
    DONE = "done", "Yetkazildi"
    CANCELLED = "cancelled", "Bekor qilindi"


ACTIVE = (Status.COOKING, Status.READY, Status.WAY)


class Delivery(TimeStamped):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="delivery")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="deliveries")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.COOKING, db_index=True)
    address = models.CharField(max_length=200)
    landmark = models.CharField(max_length=120, blank=True, help_text="mo'ljal, kirish, qavat")
    customer_name = models.CharField(max_length=80, blank=True)
    customer_phone = models.CharField(max_length=20, blank=True, db_index=True)
    note = models.CharField(max_length=200, blank=True)
    pay_method = models.CharField(max_length=10, default="cash", help_text="mijoz qanday to'laydi: cash | card | click | payme")
    change_from = models.BigIntegerField(default=0, help_text="qaysi kupyuradan qaytim kerak")
    fee = models.BigIntegerField(default=0)
    source = models.CharField(max_length=12, default="call", help_text="call | pos | telegram | site")
    operator = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    promised_at = models.DateTimeField(db_index=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    courier = models.ForeignKey(Courier, null=True, blank=True, on_delete=models.SET_NULL, related_name="deliveries")
    picked_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True, db_index=True)
    cancel_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["promised_at", "id"]

    @property
    def minutes(self) -> int | None:
        """Buyurtma olingandan yetkazilguncha, daqiqa."""
        return int((self.delivered_at - self.created_at).total_seconds() // 60) if self.delivered_at else None
