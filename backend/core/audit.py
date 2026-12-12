"""Audit yozuvi yordamchisi — API xizmatlari har o'zgarishda chaqiradi."""
from django.forms.models import model_to_dict

from .models import AuditLog


def snapshot(instance) -> dict | None:
    if instance is None:
        return None
    from django.db.models.fields.files import FieldFile

    data = model_to_dict(instance)
    for k, v in list(data.items()):
        if isinstance(v, FieldFile):
            data[k] = v.name or None
        elif isinstance(v, (list, tuple)):
            data[k] = [getattr(x, "pk", x) if not isinstance(x, (str, int, float, bool, dict)) else x for x in v]
        elif not isinstance(v, (str, int, float, bool, dict, type(None))):
            data[k] = str(v)
    return data


def record(request, action: str, instance=None, *, before=None, after=None, model: str | None = None, object_id=None):
    user = getattr(request, "auth", None)
    if user is not None and not hasattr(user, "pk"):
        user = None
    AuditLog.objects.create(
        actor=user,
        action=action,
        model=model or (instance.__class__.__name__ if instance is not None else ""),
        object_id=str(object_id or (getattr(instance, "pk", "") or "")),
        before=before,
        after=after if after is not None else snapshot(instance),
        request_id=getattr(request, "request_id", ""),
        ip=request.META.get("REMOTE_ADDR"),
    )


# ------------------------------------------------------------------ odam tushunadigan tavsif
MODEL_UZ = {
    "Product": "Taom", "Category": "Kategoriya", "Branch": "Filial", "User": "Foydalanuvchi", "Role": "Rol", "Tenant": "Restoran sozlamalari", "ModuleSettings": "Modul sozlamalari",
    "Task": "Vazifa", "Course": "Kurs", "Lesson": "Dars", "Assignment": "Topshiriq", "Standard": "Standart", "Employee": "Xodim",
    "Ingredient": "Xomashyo", "Recipe": "Tex-karta", "Expense": "Chiqim", "Order": "Buyurtma", "Table": "Stol", "Reservation": "Bron",
    "Shift": "Kassa smenasi", "CashShift": "Kassa smenasi", "Supplier": "Ta'minotchi", "PurchaseOrder": "Zakup", "Trip": "Bozorlik", "MarketTrip": "Bozorlik",
    "Customer": "Mijoz", "Promo": "Promo-kod", "Broadcast": "Ommaviy xabar", "Vacancy": "Vakansiya", "Application": "Nomzod", "Project": "Loyiha",
    "Position": "Lavozim", "Payroll": "Oylik", "Training": "O'qitish", "MenuSnapshot": "Menyu", "SiteSection": "Sayt bo'limi", "SiteSettings": "Sayt",
    "Holiday": "Bayram", "Market": "Bozor", "Zone": "Zal", "KbSpace": "Baza bo'limi (standart, marketing, ichki qoida)", "CompanyCulture": "Kompaniya qadriyatlari", "AlertSub": "Telegram hisobot ulanishi", "Audit": "Audit", "AuditForm": "Audit shabloni", "ChecklistTemplate": "Chek-list shabloni", "Asset": "Aktiv", "Duty": "Smena o'rni", "Handover": "Smena topshirish", "Station": "Ish joyi", "Attendance": "Davomat", "Delivery": "Yetkazish", "Courier": "Kuryer", "Feedback": "Mehmon fikri", "QrPoint": "QR kod (fikr uchun)", "Count": "Dalolatnoma", "Loss": "Yo'qotish",
}
ACTION_UZ = {
    "check_in": "keldi deb belgiladi", "absent": "kelmadi deb belgiladi", "replace": "o'rniga odam chaqirdi", "accept": "qabul qildi",
    "create": "qo'shdi", "update": "o'zgartirdi", "delete": "o'chirdi", "deactivate": "o'chirdi", "archive": "arxivladi", "publish": "e'lon qildi",
    "modules": "modullarni o'zgartirdi", "new_version": "yangi versiya chiqardi", "pay": "to'lovni qabul qildi", "cancel": "bekor qildi",
    "close": "yopdi", "open": "ochdi", "shift_open": "smenani ochdi", "shift_close": "smenani yopdi", "receive": "qabul qildi", "import": "import qildi",
    "hire": "ishga oldi", "fire": "ishdan bo'shatdi", "review": "tekshirdi", "move": "ko'chirdi", "reorder": "tartibini o'zgartirdi",
    "standard_remind": "eslatma yubordi", "training_remind": "eslatma yubordi", "cash_move": "kassa harakati", "kpi_bonus": "bonus belgiladi",
    "payroll_status": "oylik holatini o'zgartirdi", "crm_message": "mijozlarga xabar yubordi", "upload": "fayl yukladi", "logout_all": "hamma qurilmadan chiqardi",
    "sign": "imzoladi", "grant_support": "yordamga ruxsat berdi", "revoke_support": "yordam ruxsatini oldi", "ack": "tanishdi",
}
FIELD_UZ = {
    "price": "narxi", "cost": "tannarxi", "is_active": "holati", "in_stop_list": "stop-list", "stock": "qoldiq", "min_stock": "minimal qoldiq",
    "status": "holati", "title": "nomi", "name": "nomi", "salary_rate": "stavka", "rate": "stavka", "amount": "summa", "total": "summa",
    "phone": "telefon", "category": "bo'limi", "due_at": "muddati", "priority": "muhimligi", "assignee": "ijrochi", "seats": "o'rinlar",
    "guests": "mehmonlar", "starts_at": "vaqti", "description": "tavsifi", "discount": "chegirma", "position": "lavozimi", "branch": "filiali",
}
_NAME_KEYS = ("title", "name", "full_name", "subject", "number", "phone")


def _txt(v) -> str:
    if isinstance(v, dict):
        v = v.get("uz") or next((x for x in v.values() if x), "")
    if isinstance(v, bool):
        return "yoqilgan" if v else "o'chirilgan"
    if isinstance(v, int) and abs(v) >= 1000:
        return f"{v:,}".replace(",", " ")
    s = "" if v is None else str(v)
    return s[:40] + ("…" if len(s) > 40 else "")


def describe(a) -> str:
    """«Taom «To'y oshi»: narxi 45 000 → 48 000» kabi bir qatorli tavsif."""
    snap = a.after if isinstance(a.after, dict) else a.before if isinstance(a.before, dict) else {}
    out = MODEL_UZ.get(a.model, a.model or "")
    nm = next((snap.get(k) for k in _NAME_KEYS if snap.get(k) not in (None, "", {})), None)
    if nm is not None:
        out += f" #{nm}" if nm == snap.get("number") else f" «{_txt(nm)}»"      # raqam (#9454) — bo'shliqsiz
    elif a.object_id:
        out += f" #{a.object_id[:8]}"
    if a.action == "update" and isinstance(a.before, dict) and isinstance(a.after, dict):
        ch = [k for k in a.after if k in a.before and a.before[k] != a.after[k] and k not in ("updated_at", "created_at", "id")]
        if ch:
            out += ": " + ", ".join(f"{FIELD_UZ.get(k, k)} {_txt(a.before[k])} → {_txt(a.after[k])}" for k in ch[:3])
    return out.strip()
