"""TV menyu-bord: kategoriyalar sahifalarga to'g'ri bo'linadi (ko'p taomli kategoriya — bir necha sahifa)."""
from website.views import TV_PAGE, tv_pages


def _cat(name, n, inactive=0):
    items = [{"id": i, "name": {"uz": f"{name} {i}"}, "price": 1000} for i in range(n)]
    items += [{"id": 100 + i, "name": {"uz": "eski"}, "price": 1, "is_active": False} for i in range(inactive)]
    return {"name": {"uz": name}, "products": items}


def test_tv_pages_split_and_skip_empty():
    menu = {"categories": [_cat("Osh", 4), _cat("Bo'sh", 0), _cat("Ichimliklar", TV_PAGE + 3, inactive=2)]}
    pages = tv_pages(menu)
    assert [(p["cat"]["name"]["uz"], len(p["items"]), p["part"], p["parts"]) for p in pages] == [
        ("Osh", 4, 1, 1), ("Ichimliklar", TV_PAGE, 1, 2), ("Ichimliklar", 3, 2, 2)]
    assert pages[1]["cat_index"] == 2 and pages[1]["total"] == TV_PAGE + 3     # nofaol taomlar sanalmaydi
    assert tv_pages({"categories": []}) == [] and tv_pages({}) == []
