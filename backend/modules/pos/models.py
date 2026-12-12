"""
Kassa (POS) moduli — buyurtma, to'lov, kassa smenasi.

Order: ochiq → to'langan / bekor. Har qatorda narx va tannarx SNAPSHOT (keyin narx o'zgarsa hisobot buzilmaydi).
To'langanda `pos.order_paid` hodisasi: ombor xomashyoni yechadi, moliya savdoni ko'radi, CRM bonus yozadi (keyin).
Fiskal chek (Soliq) — alohida `fiscal` moduli (keyingi bosqich): u ham shu hodisani tinglaydi.
"""
from __future__ import annotations

from django.db import models
from django.utils import timezone

from core.models import Branch, TimeStamped, User
from modules.catalog.models import Product


class OrderType(models.TextChoices):
    DINE_IN = "dine_in", "Zalda"
    TAKEAWAY = "takeaway", "Olib ketish"
    DELIVERY = "delivery", "Yetkazib berish"


class OrderStatus(models.TextChoices):
    OPEN = "open", "Ochiq"
    PAID = "paid", "To'langan"
    CANCELLED = "cancelled", "Bekor qilingan"


class PayMethod(models.TextChoices):
    CASH = "cash", "Naqd"
    CARD = "card", "Karta (terminal)"
    CLICK = "click", "Click"
    PAYME = "payme", "Payme"
    UZUM = "uzum", "Uzum"
    TRANSFER = "transfer", "O'tkazma"
    AGGREGATOR = "aggregator", "Agregator orqali"


class CashShift(TimeStamped):
    """Kassa smenasi: ochildi (boshlang'ich naqd) → kirim/chiqim → yopildi va TOPSHIRILDI.

    Topshirish: naqd kupyuralar bo'yicha sanaladi (counted), terminal (Z) summasi solishtiriladi,
    bir qismi keyingi smenaga qoldiriladi (left_amount), qolgani kimgadir topshiriladi (handed_to, handed_amount).
    Farq bo'lsa — sababi yoziladi. Qabul qiluvchi Telegram'da yoki panelda «Qabul qildim» deydi (accepted_at).
    """

    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="cash_shifts")
    opened_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="opened_shifts")
    closed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="closed_shifts")
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    cash_start = models.BigIntegerField(default=0)
    cash_end = models.BigIntegerField(null=True, blank=True, help_text="hisoblangan haqiqiy naqd")
    note = models.CharField(max_length=200, blank=True)
    counted = models.JSONField(default=dict, blank=True, help_text='kupyuralar: {"200000": 3, "100000": 5, ...}')
    card_terminal = models.BigIntegerField(null=True, blank=True, help_text="terminal Z-hisoboti bo'yicha karta summasi")
    left_amount = models.BigIntegerField(null=True, blank=True, help_text="kassada keyingi smenaga qoldirilgan naqd")
    handed_amount = models.BigIntegerField(null=True, blank=True, help_text="topshirilgan naqd")
    handed_to = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="received_shifts")
    diff_reason = models.CharField(max_length=200, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-opened_at"]

    @property
    def is_open(self) -> bool:
        return self.closed_at is None

    def totals(self) -> dict:
        qs = self.orders.filter(status=OrderStatus.PAID)
        by = {m.value: 0 for m in PayMethod}
        for o in qs.values("payment_method").annotate(s=models.Sum("total")):
            by[o["payment_method"]] = int(o["s"] or 0)
        total = sum(by.values())
        moves = {k: int(v or 0) for k, v in self.moves.values_list("kind").annotate(s=models.Sum("amount"))}
        cash_in, cash_out = moves.get("in", 0), moves.get("out", 0)
        expected_cash = self.cash_start + by.get("cash", 0) + cash_in - cash_out
        cancelled = self.orders.filter(status=OrderStatus.CANCELLED)
        return {"orders": qs.count(), "total": total, "by_method": by, "expected_cash": expected_cash,
                "cash_in": cash_in, "cash_out": cash_out, "discount": int(qs.aggregate(s=models.Sum("discount"))["s"] or 0),
                "cancelled": cancelled.count(), "refunded": int(cancelled.filter(paid_at__isnull=False).aggregate(s=models.Sum("total"))["s"] or 0),
                "avg_check": int(total / qs.count()) if qs.count() else 0,
                "cash_diff": (self.cash_end - expected_cash) if self.cash_end is not None else None,
                "card_diff": (self.card_terminal - by.get("card", 0)) if self.card_terminal is not None else None}


class CashMove(TimeStamped):
    """Smena davomida kassaga kirim (masalan maydalash uchun pul) yoki chiqim (xarajat, inkassatsiya)."""

    KINDS = [("in", "Kirim"), ("out", "Chiqim")]
    shift = models.ForeignKey(CashShift, on_delete=models.CASCADE, related_name="moves")
    kind = models.CharField(max_length=3, choices=KINDS)
    amount = models.BigIntegerField()
    reason = models.CharField(max_length=160)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class Order(TimeStamped):
    number = models.PositiveIntegerField(editable=False, db_index=True)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    shift = models.ForeignKey(CashShift, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    type = models.CharField(max_length=10, choices=OrderType.choices, default=OrderType.TAKEAWAY)
    status = models.CharField(max_length=10, choices=OrderStatus.choices, default=OrderStatus.OPEN, db_index=True)
    table_no = models.CharField(max_length=12, blank=True)
    customer_phone = models.CharField(max_length=20, blank=True)
    customer_name = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=200, blank=True)

    subtotal = models.BigIntegerField(default=0)
    discount = models.BigIntegerField(default=0)
    total = models.BigIntegerField(default=0)
    cost_total = models.BigIntegerField(default=0, help_text="tannarx yig'indisi (snapshot)")

    payment_method = models.CharField(max_length=10, choices=PayMethod.choices, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    cashier = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    source = models.CharField(max_length=12, default="pos", help_text="pos | site | telegram | app | call | kiosk | uzum | yandex")
    # v66: kassa qurilmasi bergan yagona belgi — internet uzilib qayta yuborilganda chek ikki marta yozilmaydi
    client_id = models.CharField(max_length=40, null=True, blank=True, unique=True)
    # nazorat (v63): kim bekor qildi, kim qo'lda chegirma berdi va nima uchun
    cancelled_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discount_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    discount_reason = models.CharField(max_length=160, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Buyurtma #{self.number}"

    def save(self, *args, **kwargs):
        if self.number:
            return super().save(*args, **kwargs)
        # v73: bir vaqtda urilgan ikki chek bir xil raqam olmasligi uchun raqam berish navbat bilan (tranzaksiya qulfi).
        # Payme/Click buyurtmani aynan shu raqam bo'yicha topadi — takror raqam pulni boshqa chekka yozib qo'yardi.
        from django.db import connection, transaction
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", [f"pos.order.number:{connection.schema_name}"])
            last = Order.objects.order_by("-number").values_list("number", flat=True).first()
            self.number = (last or 1000) + 1
            return super().save(*args, **kwargs)

    def recalc(self) -> None:
        items = list(self.items.all())
        self.subtotal = sum(i.line_total for i in items)
        self.cost_total = sum(i.cost * i.qty for i in items)
        self.total = max(0, self.subtotal - self.discount)

    @property
    def gross_profit(self) -> int:
        return self.total - self.cost_total


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=160)
    qty = models.PositiveIntegerField(default=1)
    price = models.BigIntegerField(help_text="sotuv narxi (snapshot)")
    cost = models.BigIntegerField(default=0, help_text="tannarx (snapshot)")
    modifiers = models.JSONField(default=list, blank=True, help_text='[{"name": "...", "price": 0}]')
    note = models.CharField(max_length=120, blank=True)

    @property
    def line_total(self) -> int:
        extra = sum(int(m.get("price", 0)) for m in self.modifiers or [])
        return (self.price + extra) * self.qty


class EventKind(models.TextChoices):
    DISCOUNT = "discount", "Qo'lda chegirma"
    VOID = "void", "Taom o'chirildi"
    CANCEL = "cancel", "Chek bekor qilindi"
    REFUND = "refund", "Pul qaytarildi"


class OrderEvent(models.Model):
    """Pulga ta'sir qiladigan harakat: kim, qachon, qaysi chekda, qancha. Yo'qotishlar nazorati shundan o'qiydi.

    amount — savdo narxida (mehmon to'lamaydigan summa), cost — tannarx (oshxonaga ketgan mahsulot).
    """

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=EventKind.choices, db_index=True)
    amount = models.BigIntegerField(default=0)
    cost = models.BigIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-at", "-id"]
