from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDashboardLinks(TransactionCase):
    """Les liens « Détail des factures / dépenses », « Voir l'historique complet »
    sont ouverts depuis le JavaScript : l'action doit lister ses vues."""

    def test_graph_links_list_their_views(self):
        dashboard = self.env["caissecash.dashboard"]
        for method in ("action_view_invoice_graph", "action_view_expense_graph", "action_view_value_graph"):
            action = getattr(dashboard, method)()
            self.assertEqual([mode for _view, mode in action["views"]], action["view_mode"].split(","), method)
