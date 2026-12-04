"""
v65: filial direktori moliyada faqat o'z filialini ko'radi; hr.edit'siz xodim faqat o'z filiali xodimlarini, boshqalarning telefoni yashirin.
"""
import pytest
from django_tenants.utils import schema_context

H = {"HTTP_HOST": "lazzat.testserver"}


@pytest.fixture
def scoped(tenant):
    from public.services import set_modules
    with schema_context("public"):
        set_modules(tenant, sorted({*tenant.enabled_modules, "finance", "pos", "hr"}))
    with schema_context("lazzat"):
        from core.auth import issue_token
        from core.models import Branch, Membership, Role, User
        from modules.hr.models import Employee
        b1 = Branch.objects.filter(deleted_at__isnull=True).order_by("id").first()
        b2, _ = Branch.objects.get_or_create(name="T: Boshqa filial")
        mgr_role = Role.objects.get(code="manager")
        mgr, _ = User.objects.get_or_create(phone="+998900000901", defaults={"full_name": "Direktor T"})
        m, _ = Membership.objects.get_or_create(user=mgr, role=mgr_role)
        m.branches.set([b1])
        w_role, _ = Role.objects.get_or_create(code="waiter", defaults={"name": "Ofitsiant", "permissions": ["hr.view"]})
        if "hr.view" not in w_role.permissions:
            w_role.permissions = [*w_role.permissions, "hr.view"]
            w_role.save()
        w, _ = User.objects.get_or_create(phone="+998900000902", defaults={"full_name": "Ofitsiant T"})
        mw, _ = Membership.objects.get_or_create(user=w, role=w_role)
        mw.branches.set([b1])
        other, _ = User.objects.get_or_create(phone="+998900000903", defaults={"full_name": "Boshqa filial xodimi"})
        mate, _ = User.objects.get_or_create(phone="+998900000904", defaults={"full_name": "Hamkasb T"})
        Employee.objects.get_or_create(user=w, defaults={"branch": b1})
        Employee.objects.get_or_create(user=other, defaults={"branch": b2})
        Employee.objects.get_or_create(user=mate, defaults={"branch": b1})
        yield {"b1": b1, "b2": b2, "mgr": {**H, "HTTP_AUTHORIZATION": f"Bearer {issue_token(mgr, 'lazzat')}"},
               "w": {**H, "HTTP_AUTHORIZATION": f"Bearer {issue_token(w, 'lazzat')}"}}


@pytest.mark.django_db
def test_branch_manager_sees_only_own_branch_finance(client, api, scoped):
    h = scoped["mgr"]
    assert client.get("/api/v1/finance/losses", {"branch_id": scoped["b2"].pk}, **h).status_code == 403
    assert client.get("/api/v1/finance/cashflow", {"branch_id": scoped["b2"].pk}, **h).status_code == 403
    assert client.get("/api/v1/finance/losses", **h).status_code == 200
    rows = client.get("/api/v1/finance/branches", **h).json()["rows"]
    assert {r["branch_id"] for r in rows} == {scoped["b1"].pk}
    # egasi — hamma filial
    assert {r["branch_id"] for r in api.get("/api/v1/finance/branches").json()["rows"]} >= {scoped["b1"].pk, scoped["b2"].pk}


@pytest.mark.django_db
def test_staff_list_scoped_and_phones_hidden(client, api, scoped):
    rows = client.get("/api/v1/hr/employees", **scoped["w"]).json()
    names = {r["full_name"]: r for r in rows}
    assert "Boshqa filial xodimi" not in names and "Hamkasb T" in names
    assert "•" in names["Hamkasb T"]["phone"] and names["Ofitsiant T"]["phone"] == "+998900000902"
    # egasi — hamma va to'liq raqam
    allr = {r["full_name"]: r for r in api.get("/api/v1/hr/employees").json()}
    assert allr["Boshqa filial xodimi"]["phone"] == "+998900000903"
