from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestTeamVisibility(TransactionCase):
    """Toute l'équipe voit tout : prospects et devis s'ouvrent sans filtre
    « les miens », et un commercial voit les prospects de ses collègues."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        groups = [cls.env.ref("base.group_user").id, cls.env.ref("caissecash_erp.group_commercial").id]
        cls.karim, cls.salma = cls.env["res.users"].create([
            {"name": "Karim visibilité", "login": "karim.visibilite", "group_ids": [(6, 0, groups)]},
            {"name": "Salma visibilité", "login": "salma.visibilite", "group_ids": [(6, 0, groups)]},
        ])

    def context_of(self, xmlid):
        return safe_eval(self.env.ref(xmlid).context or "{}", {"uid": self.env.uid, "active_id": False})

    def test_lists_open_on_the_whole_team(self):
        prospects = self.env["crm.team"].with_user(self.karim).action_your_pipeline()["context"]
        self.assertNotIn("search_default_assigned_to_me", prospects)
        self.assertEqual(prospects.get("default_type"), "opportunity")
        self.assertNotIn("search_default_assigned_to_me", self.context_of("crm.crm_lead_action_forecast"))
        for xmlid in ("sale.action_quotations_with_onboarding", "sale.action_quotations"):
            self.assertNotIn("search_default_my_quotation", self.context_of(xmlid))

    def test_commercial_sees_colleagues_prospects_and_quotations(self):
        lead = self.env["crm.lead"].with_user(self.salma).create({"name": "Snack de Salma", "type": "opportunity"})
        self.assertEqual(lead.user_id, self.salma)
        self.assertIn(lead, self.env["crm.lead"].with_user(self.karim).search([]))
        customer = self.env["res.partner"].create({"name": "Client de Salma"})
        order = self.env["sale.order"].with_user(self.salma).create({"partner_id": customer.id})
        self.assertIn(order, self.env["sale.order"].with_user(self.karim).search([]))
