"""
Audit — restoran standartlar bo'yicha ishlayaptimi: auditor filialga borib, shablon bo'yicha har bandni tekshiradi,
buzilishni foto/video bilan qayd etadi. Natija: ball (0–100), darajalar bo'yicha buzilishlar soni, oldingi audit bilan solishtirish.
Buzilishdan bir tugma bilan vazifa ochiladi (mas'ul, muddat, dalil) — tuzatilgani «Vazifalar»da kuzatiladi.
"""
from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from .models import Audit, AuditCheck, AuditForm, AuditResult, AuditStatus

# buzilish og'irligi: kichik — 1, jiddiy — 3, kritik — 5 ball
AUDIT_WEIGHT = {1: 1, 2: 3, 3: 5}
LEVELS = [{"value": 1, "code": "L1", "label": "Kichik"}, {"value": 2, "code": "L2", "label": "Jiddiy"}, {"value": 3, "code": "L3", "label": "Kritik"}]

# Tayyor shablon: (bo'lim, band, mezonlar, daraja)
DEFAULT_FORM = {
    "name": "Filial auditi",
    "description": "Oziq-ovqat xavfsizligi, xizmat va brend standartlari bo'yicha to'liq tekshiruv",
    "checks": [
        ("Oziq-ovqat xavfsizligi", "Sovuq saqlash uskunalari toza va harorati me'yorda",
         ["Sovutgichlarda harorat +1…+4 °C, muzlatgichlarda −18 °C va past", "Har uskunada ishlaydigan termometr bor", "Ichi toza, muz qotmagan, eshik rezinasi butun"], 3),
        ("Oziq-ovqat xavfsizligi", "Mahsulotlar yorliqlangan, muddati o'tgani yo'q",
         ["Har ochilgan mahsulotda sana va vaqt yozilgan yorliq bor", "Muddati o'tgan mahsulot topilmadi", "Xom va tayyor mahsulot alohida saqlanadi"], 3),
        ("Oziq-ovqat xavfsizligi", "Xodimlar gigiyena va forma qoidalariga amal qiladi",
         ["Forma toza, bosh kiyim kiyilgan, soch yopiq", "Tirnoq qisqa, taqinchoq yo'q", "Qo'l yuvish joyida sovun, antiseptik va qog'oz sochiq bor"], 2),
        ("Oziq-ovqat xavfsizligi", "Ichimlik uskunalari va muz generatori toza",
         ["Kofe mashina, blender, muz generatori soz va toza", "Muz uchun alohida toza kurakcha ishlatiladi"], 2),
        ("Oziq-ovqat xavfsizligi", "Zararkunandalar kirishi uchun yo'l yopiq",
         ["Devor, pol va eshiklarda tirqish yo'q", "Zararkunanda izlari topilmadi", "Dezinseksiya jurnali yuritiladi"], 3),
        ("Oziq-ovqat xavfsizligi", "Ish joylari va inventar toza",
         ["Tokcha, stellaj va ish stollari toza", "Taxta va pichoqlar rang bo'yicha ajratilgan", "Tozalash jadvali to'ldirilgan"], 1),
        ("Xavfsizlik", "Yong'in xavfsizligi talablari bajariladi",
         ["O't o'chirgichlar joyida, muddati o'tmagan", "Evakuatsiya yo'llari va chiqish eshiklari bo'sh", "Menejerlar yong'in xavfsizligi bo'yicha o'qitilgan"], 3),
        ("Xavfsizlik", "Elektr va gaz jihozlari xavfsiz holatda",
         ["Ochiq sim va nosoz rozetka yo'q", "Gaz kranlari va shlanglar soz", "Uskunalar yo'riqnomasi ko'rinadigan joyda"], 2),
        ("Xizmat va zal", "Zal, kirish va hojatxona toza",
         ["Stol, stul va pol toza", "Hojatxonada sovun, qog'oz va sochiq bor", "Kirish joyi va vitrina toza"], 1),
        ("Xizmat va zal", "Mehmonni kutib olish standarti bajariladi",
         ["Mehmon 30 soniya ichida salomlashib kutib olinadi", "Buyurtma 5 daqiqa ichida olinadi", "Xodim menyu va allergenlarni biladi"], 2),
        ("Xizmat va zal", "Taom chiqish vaqti va ko'rinishi standartga mos",
         ["Taom belgilangan vaqtda chiqadi", "Ko'rinishi va og'irligi tex-kartaga mos", "Issiq taom issiq, sovuq taom sovuq beriladi"], 2),
        ("Brend standartlari", "Xodimlar uchun ajratilgan joylar toza",
         ["Kiyinish xonasi va shkaflar toza", "Shaxsiy buyumlar ish zonasida emas"], 1),
        ("Brend standartlari", "Uskunalar soz va sozlamalari to'g'ri",
         ["Hamma uskuna ishlaydi", "Harorat va vaqt sozlamalari standart bo'yicha"], 2),
        ("Brend standartlari", "Kassa va hujjatlar tartibda",
         ["Kassa smenasi tizimda ochilgan", "Kassadagi naqd pul tizim bilan mos", "Harorat va tozalash jurnallari kunlik to'ldirilgan"], 1),
    ],
}


def add_default_form() -> AuditForm:
    """Tayyor «Filial auditi» shabloni (shu nomli bo'lsa — o'shani qaytaradi)."""
    f = AuditForm.objects.filter(name=DEFAULT_FORM["name"], is_active=True).first()
    if f:
        return f
    f = AuditForm.objects.create(name=DEFAULT_FORM["name"], description=DEFAULT_FORM["description"], sort_order=AuditForm.objects.count())
    AuditCheck.objects.bulk_create([
        AuditCheck(form=f, section=sec, title=title, criteria="\n".join(crit), level=lvl, sort_order=i)
        for i, (sec, title, crit, lvl) in enumerate(DEFAULT_FORM["checks"])])
    return f


def start(form: AuditForm, branch, auditor, date=None) -> Audit:
    """Yangi audit: shablon bandlari nusxalanadi — keyin shablon o'zgarsa ham bu audit hisoboti o'zgarmaydi."""
    a = Audit.objects.create(form=form, form_name=form.name, branch=branch, auditor=auditor, date=date or timezone.localdate())
    AuditResult.objects.bulk_create([
        AuditResult(audit=a, check_ref=c, section=c.section, title=c.title, criteria=c.criteria, level=c.level,
                    standard_id=c.standard_id, sort_order=i) for i, c in enumerate(form.checks.all())])
    return a


def tally(a: Audit) -> dict:
    """Natijalarni sanaydi: ball = joyida bandlar og'irligi / tekshirilgan bandlar og'irligi."""
    c = {"total": 0, "ok": 0, "fail": 0, "na": 0, "todo": 0, "l1": 0, "l2": 0, "l3": 0}
    good = allw = 0
    for r in a.results.all():
        c["total"] += 1
        if r.result == "ok":
            c["ok"] += 1
            good += AUDIT_WEIGHT.get(r.level, 1)
            allw += AUDIT_WEIGHT.get(r.level, 1)
        elif r.result == "fail":
            c["fail"] += 1
            c[f"l{r.level}"] += 1
            allw += AUDIT_WEIGHT.get(r.level, 1)
        elif r.result == "na":
            c["na"] += 1
        else:
            c["todo"] += 1
    c["score"] = round(100 * good / allw) if allw else 0
    return c


def finish(a: Audit) -> Audit:
    c = tally(a)
    a.counts, a.score, a.status, a.finished_at = c, c["score"], AuditStatus.DONE, timezone.now()
    a.save(update_fields=["counts", "score", "status", "finished_at", "updated_at"])
    return a


def previous(a: Audit) -> Audit | None:
    """Shu filialda shu shablon bo'yicha oldingi yakunlangan audit — solishtirish uchun."""
    if not a.branch_id:
        return None
    return (Audit.objects.filter(branch_id=a.branch_id, form_name=a.form_name, status=AuditStatus.DONE)
            .filter(Q(date__lt=a.date) | Q(date=a.date, pk__lt=a.pk)).order_by("-date", "-id").first())
