"""
v73: modul sozlamalari — bitta joydan.

Har modul `module.json` dagi `settings_schema` bilan o'z sozlamalarini e'lon qiladi (jami 100 dan ortiq: aylanma solig'i foizi,
ertangi ro'yxat zaxirasi, kechikishga ruxsat, oshxona ekrani ogohlantirishi…). Qiymatlar `tenant.settings["modules"][<kod>]` da turadi
va kod ularni allaqachon o'qiydi, lekin ilgari ko'pini panelda o'zgartirib bo'lmasdi — faqat standart qiymat ishlardi.
Bu yerda: sxemadan forma uchun maydonlar ro'yxati, qiymatni tekshirish va saqlash.

Sirlar (bot tokeni, AI kaliti) bu yerdan ko'rinmaydi ham, o'zgarmaydi ham — ular o'z sahifasida (Telegram, AI Kotib, Integratsiyalar).
"""
from __future__ import annotations

from core import modules as modreg

SECRET_PROPS = {"bot_token", "api_key", "webhook_secret"}
TYPES = {"integer", "number", "boolean", "string"}
MAX_TEXT = 500
MAX_NUMBER = 10**12


def _props(info) -> dict:
    props = (info.settings_schema or {}).get("properties") or {}
    return {k: p for k, p in props.items() if k not in SECRET_PROPS and isinstance(p, dict) and p.get("type") in TYPES}


def has_settings(info) -> bool:
    return bool(info and info.implemented and _props(info))


def _saved(tenant, code: str) -> dict:
    return dict((((tenant.settings or {}).get("modules") or {}).get(code)) or {})


def fields(tenant, code: str) -> list[dict]:
    """Forma maydonlari: sxema + hozirgi qiymat (saqlanmagan bo'lsa — standart)."""
    info = modreg.get(code)
    if not has_settings(info):
        return []
    saved = _saved(tenant, code)
    out = []
    for key, p in _props(info).items():
        f = {"key": key, "type": p["type"], "title": p.get("title") or key, "description": p.get("description") or "",
             "default": p.get("default"), "value": saved.get(key, p.get("default")), "changed": key in saved and saved[key] != p.get("default")}
        if p.get("enum"):
            labels = p.get("enum_labels") or {}
            f["options"] = [{"value": v, "label": labels.get(str(v), str(v))} for v in p["enum"]]
        if key.endswith("_percent"):
            f["suffix"] = "%"
        out.append(f)
    return out


def _clean_one(key: str, p: dict, v):
    title = p.get("title") or key
    kind = p["type"]
    if kind == "boolean":
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.strip().lower() in ("true", "false", "1", "0"):
            return v.strip().lower() in ("true", "1")
        raise ValueError(f"«{title}»: ha yoki yo'q tanlang.")
    if kind in ("integer", "number"):
        if isinstance(v, bool) or v is None or (isinstance(v, str) and not v.strip()):
            raise ValueError(f"«{title}»: son kiriting.")
        try:
            n = float(str(v).replace(",", ".").replace(" ", ""))
        except (TypeError, ValueError):
            raise ValueError(f"«{title}»: son kiriting.") from None
        if n != n or abs(n) > MAX_NUMBER:          # NaN yoki haddan katta
            raise ValueError(f"«{title}»: son juda katta.")
        if kind == "integer":
            if n != int(n):
                raise ValueError(f"«{title}»: butun son kiriting (kasrsiz).")
            n = int(n)
        elif n == int(n):
            n = int(n)                              # 4.0 → 4 (ekranda va Excelda chiroyli ko'rinsin)
        if key.endswith("_percent") and not 0 <= n <= 100:
            raise ValueError(f"«{title}»: foiz 0 dan 100 gacha bo'lsin.")
        if "minimum" in p and n < p["minimum"]:
            raise ValueError(f"«{title}»: eng kami {p['minimum']}.")
        if "maximum" in p and n > p["maximum"]:
            raise ValueError(f"«{title}»: eng ko'pi {p['maximum']}.")
        return n
    s = "" if v is None else str(v).strip()
    if p.get("enum"):
        if s not in [str(x) for x in p["enum"]]:
            raise ValueError(f"«{title}»: ro'yxatdagi qiymatlardan birini tanlang.")
        return s
    if len(s) > MAX_TEXT:
        raise ValueError(f"«{title}»: matn juda uzun (eng ko'pi {MAX_TEXT} belgi).")
    return s


def clean(code: str, data: dict) -> dict:
    """Kelgan qiymatlarni sxema bo'yicha tekshiradi. Noma'lum yoki sirli kalit — xato (jimgina yutilmaydi)."""
    info = modreg.get(code)
    props = _props(info) if info else {}
    out = {}
    for key, v in (data or {}).items():
        if key not in props:
            raise ValueError(f"«{key}» — bu modulda bunday sozlama yo'q.")
        out[key] = _clean_one(key, props[key], v)
    return out


def save(tenant, code: str, values: dict) -> dict:
    """Faqat berilgan kalitlar o'zgaradi; moduldagi boshqa qiymatlar (token, webhook siri…) joyida qoladi. → nima o'zgargani."""
    s = dict(tenant.settings or {})
    mods = dict(s.get("modules") or {})
    cur = dict(mods.get(code) or {})
    info = modreg.get(code)
    defaults = {k: p.get("default") for k, p in _props(info).items()} if info else {}
    changes = {k: {"old": cur.get(k, defaults.get(k)), "new": v} for k, v in values.items() if cur.get(k, defaults.get(k)) != v}
    if not changes:
        return {}
    cur.update(values)
    mods[code] = cur
    s["modules"] = mods
    tenant.settings = s
    tenant.save(update_fields=["settings"])
    return changes
