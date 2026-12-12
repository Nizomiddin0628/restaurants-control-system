"""
v73: fayl ombori — xavfli fayllarni qabul qilmaydi.

Yuklangan fayllar /media/ dan restoran saytining o'z manzilida beriladi. Ilgari ko'p joyda fayl nomi tekshirilmasdan
saqlanardi: xodim «rasm» o'rniga .html yoki .svg yuklasa, uni ochgan rahbarning brauzerida begona kod ishlab,
kirish tokenini o'g'irlashi mumkin edi. Tekshiruv bitta joyda — omborning o'zida, shuning uchun hech bir yuklash chetda qolmaydi.
"""
from __future__ import annotations

import os

from django.core.exceptions import SuspiciousFileOperation
from django_tenants.files.storage import TenantFileSystemStorage

# brauzerda kod sifatida ochiladigan yoki serverda/kompyuterda ishga tushadigan turlar
BLOCKED = {
    "html", "htm", "xhtml", "shtml", "xht", "svg", "svgz", "xml", "xsl", "xslt", "js", "mjs", "cjs", "css", "wasm",
    "php", "phtml", "py", "pl", "rb", "cgi", "jsp", "asp", "aspx", "sh", "bash", "bat", "cmd", "ps1", "vbs",
    "exe", "msi", "dll", "com", "scr", "jar", "apk", "hta", "swf", "htaccess",
}


class UnsafeUpload(SuspiciousFileOperation):
    """Xavfli turdagi fayl — API 400 qaytaradi (api/api.py dagi tutqich)."""


def check_name(name: str) -> None:
    base = os.path.basename(str(name or "")).lower().strip().rstrip(". ")
    parts = base.split(".")
    # «rasm.html.jpg» emas, aynan oxirgi kengaytma hal qiladi; nomsiz «.htaccess» ham ushlanadi
    ext = parts[-1] if len(parts) > 1 else ""
    if ext in BLOCKED or (base.startswith(".") and base.lstrip(".") in BLOCKED):
        raise UnsafeUpload(f"«.{ext or base.lstrip('.')}» turidagi faylni yuklab bo'lmaydi. Rasm, video, PDF yoki hujjat (Word, Excel) yuklang.")


class SafeTenantStorage(TenantFileSystemStorage):
    def get_available_name(self, name, max_length=None):
        check_name(name)
        return super().get_available_name(name, max_length=max_length)

    def _save(self, name, content):
        check_name(name)
        return super()._save(name, content)
