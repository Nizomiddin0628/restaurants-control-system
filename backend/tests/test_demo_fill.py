"""Demo to'ldiruvchi: bir marta ishlaydi (qayta ishlasa takrorlamaydi); audit tavsifi odam tushunadigan tilda."""
import pytest
from django_tenants.utils import schema_context


def test_audit_describe_price_change():
    from core.audit import describe

    class A:  # AuditLog o'rniga oddiy obyekt
        model, action, object_id = "Product", "update", "7"
        before = {"name": {"uz": "To'y oshi"}, "price": 45000}
        after = {"name": {"uz": "To'y oshi"}, "price": 48000}
    assert describe(A) == "Taom «To'y oshi»: narxi 45 000 → 48 000"
    A.action, A.before, A.after = "create", None, {"number": 9454}
    assert describe(A) == "Taom #9454"


@pytest.mark.django_db
def test_demo_fill_is_idempotent(tenant, api):
    from public.demo_fill import fill
    from public.models import Ticket
    with schema_context("lazzat"):
        from core.models import AuditLog
        from modules.cms.models import SiteSection
        from modules.training.models import Standard
        r = fill(tenant)
        assert r["standards"] == 10 and r["site"] in (0, 1)
        assert Standard.objects.filter(title="Qo'l yuvish qoidasi", version=2).exists()
        assert len(Standard.objects.get(title="Yong'in xavfsizligi").body.splitlines()) == 4     # qadamlar
        # bilimlar bazasi: 9 bo'lim, hech biri bo'sh emas, standartlar bo'lim va mavzuga joylangan, 2 tasi qoralama
        from modules.training.models import KbSpace
        assert r["kb"] == KbSpace.objects.filter(kind="standards").count() >= 10
        assert all(sp.articles.filter(is_active=True).exists() for sp in KbSpace.objects.all())
        hand = Standard.objects.get(title="Qo'l yuvish qoidasi")
        assert hand.space.name == "Xavfsizlik va gigiyena" and hand.category == "Gigiyena"
        assert not Standard.objects.filter(space__isnull=True, is_active=True).exists()
        assert Standard.objects.filter(is_draft=True).count() == 2
        # auditlar: har filialda oldingi va oxirgi audit, bittasi jarayonda
        from modules.tasks.models import Audit
        assert r["audits"] == Audit.objects.count() >= 3 and Audit.objects.filter(status="draft").count() == 1
        assert all(0 < a.score <= 100 for a in Audit.objects.filter(status="done"))
        n_audit, n_std = AuditLog.objects.count(), Standard.objects.count()
        assert SiteSection.objects.filter(type="text").count() == 1
        again = fill(tenant)
        assert set(again.values()) == {"bor"}
        assert AuditLog.objects.count() == n_audit and Standard.objects.count() == n_std
    with schema_context("public"):
        assert Ticket.objects.filter(tenant=tenant).count() >= 3
    # odam tushunadigan tarix
    rows = api.get("/api/v1/audit?limit=300").json()
    assert any("→" in x["summary"] for x in rows) and all("action_label" in x for x in rows)
