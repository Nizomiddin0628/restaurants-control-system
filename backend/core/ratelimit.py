"""Oddiy so'rovlar cheklovi (Redis/kesh orqali): kirish kodi va ro'yxatdan o'tishni ko'p marta so'rab spam qilishning oldini oladi."""
from __future__ import annotations

from django.core.cache import cache


def client_ip(request) -> str:
    """Mijoz manzili. v73: X-Forwarded-For'ning BIRINCHI qiymatini mijoz o'zi yozib yubora oladi (cheklovni aylanib o'tish),
    shuning uchun o'z proksimiz (nginx/Caddy) qo'shgan OXIRGI qiymat olinadi."""
    fwd = [p.strip() for p in (request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",") if p.strip()]
    return (fwd[-1] if fwd else (request.META.get("REMOTE_ADDR") or ""))[:64]


def hit(key: str, limit: int, window: int) -> bool:
    """Bitta urinishni sanaydi. True — mumkin; False — oynada limitdan oshdi. Kesh ishlamasa — to'smaydi."""
    try:
        n = cache.get(key) or 0
        if n >= limit:
            return False
        if not cache.add(key, 1, window):
            cache.incr(key)
        return True
    except Exception:
        return True
