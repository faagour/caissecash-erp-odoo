from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOrganisation(TransactionCase):
    """Rôle « Organisation & secrétariat » : réunions (ordre du jour, compte
    rendu, tâches décidées), suivi des tâches, Mon espace et récap du lundi."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group_user = cls.env.ref("base.group_user")

        def user(login, name, *groups):
            new = cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": name, "login": login, "email": f"{login}@example.com",
                "group_ids": [(6, 0, [group_user.id, *(cls.env.ref(g).id for g in groups)])],
            })
            cls.env["hr.employee"].create({"name": name, "user_id": new.id})
            return new

        cls.organiser = user("orga.test", "Mohamed Test", "caissecash_erp.group_direction",
                             "caissecash_espace.group_organisation")
        cls.director = user("direction.orga", "Driss Test", "caissecash_erp.group_direction")
        cls.technician = user("tech.orga", "Younes Test", "caissecash_erp.group_technicien")
        cls.project = cls.env["project.project"].create({"name": "Projet organisation"})
        now = fields.Datetime.now()
        cls.late_task = cls.env["project.task"].create({
            "name": "Tâche en retard test", "project_id": cls.project.id,
            "user_ids": [(6, 0, cls.director.ids)], "date_deadline": now - timedelta(days=3),
        })
        cls.undated_task = cls.env["project.task"].create({
            "name": "Tâche sans date test", "project_id": cls.project.id, "user_ids": [(6, 0, cls.technician.ids)],
        })
        cls.general = cls.env.ref("mail.channel_all_employees")

    def new_meeting(self, user=None, **values):
        Event = self.env["calendar.event"].with_user(user or self.organiser)
        Event = Event.with_context(default_caissecash_is_meeting=True)
        start = fields.Datetime.now() + timedelta(days=2)
        return Event.create({"name": "Point hebdo test", "start": start, "stop": start + timedelta(hours=1), **values})

    def home(self, user):
        return self.env["caissecash.espace"].with_user(user).get_home_data()

    # --- Réunions -------------------------------------------------------
    def test_new_meeting_invites_team_with_agenda(self):
        defaults = self.env["calendar.event"].with_user(self.organiser).with_context(
            default_caissecash_is_meeting=True
        ).default_get(["partner_ids", "caissecash_agenda", "caissecash_is_meeting", "duration"])
        partners = set(defaults["partner_ids"][0][2])
        self.assertTrue({self.organiser.partner_id.id, self.director.partner_id.id, self.technician.partner_id.id} <= partners)
        self.assertNotIn(self.env.ref("base.user_admin").partner_id.id, partners)
        self.assertIn("Tour de table", defaults["caissecash_agenda"])
        self.assertTrue(defaults["caissecash_is_meeting"])
        # Un rendez-vous ordinaire de l'agenda garde le comportement d'Odoo.
        plain = self.env["calendar.event"].with_user(self.organiser).default_get(["partner_ids", "caissecash_agenda"])
        self.assertFalse(plain.get("caissecash_agenda"))

    def test_prepare_agenda_lists_late_tasks_and_previous_meeting(self):
        meeting = self.new_meeting()
        # Juste avant : la réunion précédente, quelles que soient les données en base.
        start = meeting.start - timedelta(hours=3)
        previous = self.new_meeting(start=start, stop=start + timedelta(hours=1))
        decided = self.env["project.task"].create({
            "name": "Décision réunion précédente", "project_id": self.project.id, "caissecash_meeting_id": previous.id,
        })
        meeting.action_caissecash_prepare_agenda()
        agenda = str(meeting.caissecash_agenda)
        self.assertIn(self.late_task.name, agenda)
        self.assertIn(decided.name, agenda)
        self.assertIn("sans date limite", agenda)

    def test_tasks_decided_in_meeting(self):
        meeting = self.new_meeting()
        meeting.write({"caissecash_task_ids": [(0, 0, {
            "name": "Appeler le comptable", "project_id": self.project.id,
            "user_ids": [(6, 0, self.director.ids)],
        })]})
        self.assertEqual(meeting.caissecash_task_count, 1)
        task = meeting.caissecash_task_ids
        self.assertEqual(task.caissecash_meeting_id, meeting)
        action = meeting.action_caissecash_view_tasks()
        self.assertEqual(self.env["project.task"].search(action["domain"]), task)
        # La personne qui note les tâches n'en devient pas responsable (Odoo
        # assigne sinon une tâche sans projet à celui qui la saisit).
        Task = self.env["project.task"].with_user(self.organiser)
        quiet = Task.with_context(caissecash_no_default_user=True)
        self.assertFalse(quiet.new(quiet.default_get(["user_ids"])).user_ids)
        draft = quiet.new({"name": "Note"})
        draft._onchange_project_id()
        self.assertFalse(draft.user_ids)
        # Ailleurs, le comportement d'Odoo ne change pas (to-do personnel).
        draft = Task.new({"name": "To-do"})
        draft._onchange_project_id()
        self.assertEqual(draft.user_ids._origin, self.organiser)

    def test_send_minutes(self):
        meeting = self.new_meeting()
        with self.assertRaises(UserError):
            meeting.action_caissecash_send_minutes()
        meeting.write({
            "caissecash_minutes": "<p>On lance la campagne Maarif.</p>",
            "caissecash_task_ids": [(0, 0, {"name": "Préparer les flyers", "project_id": self.project.id,
                                            "user_ids": [(6, 0, self.technician.ids)]})],
        })
        before = self.general.message_ids
        result = meeting.action_caissecash_send_minutes()
        self.assertEqual(result["params"]["type"], "success")
        self.assertTrue(meeting.caissecash_minutes_sent)
        posted = self.general.message_ids - before
        self.assertEqual(len(posted), 1)
        self.assertIn("campagne Maarif", str(posted.body))
        self.assertIn("Préparer les flyers", str(posted.body))
        self.assertEqual(posted.author_id, self.organiser.partner_id)
        note = meeting.message_ids.filtered(lambda m: "campagne Maarif" in str(m.body))
        self.assertIn(self.director.partner_id, note.partner_ids)
        self.assertNotIn(self.organiser.partner_id, note.partner_ids)

    def test_recurring_meeting_keeps_meeting_fields(self):
        start = fields.Datetime.now() + timedelta(days=2)
        weekday = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][start.weekday()]
        meeting = self.new_meeting(start=start, stop=start + timedelta(hours=1), recurrency=True,
                                   rrule_type="weekly", interval=1, end_type="count", count=3, **{weekday: True})
        occurrences = meeting.recurrence_id.calendar_event_ids
        self.assertEqual(len(occurrences), 3)
        self.assertTrue(all(occurrences.mapped("caissecash_is_meeting")))
        self.assertTrue(all("Tour de table" in str(agenda) for agenda in occurrences.mapped("caissecash_agenda")))

    # --- Mon espace -------------------------------------------------------
    def test_home_for_organiser(self):
        start = fields.Datetime.now() + timedelta(minutes=5)
        meeting = self.new_meeting(start=start, stop=start + timedelta(hours=1))
        data = self.home(self.organiser)
        self.assertEqual(data["guide"]["role"], "Organisation")
        self.assertIn("meeting", {s["key"] for s in data["create"]})
        orga = data["organisation"]
        self.assertEqual(orga["next_meeting"]["id"], meeting.id)
        self.assertGreaterEqual(orga["late"], 1)
        self.assertGreaterEqual(orga["no_deadline"], 1)
        for step in data["guide"]["steps"]:
            self.assertTrue(self.env.ref(step["action"]))

    def test_home_for_others(self):
        self.assertEqual(self.home(self.director)["guide"]["role"], "Direction")
        self.assertFalse(self.home(self.director)["organisation"])
        technician = self.home(self.technician)
        self.assertFalse(technician["organisation"])
        self.assertNotIn("meeting", {s["key"] for s in technician["create"]})

    def test_minutes_to_send_counter(self):
        before = self.home(self.organiser)["organisation"]["minutes_to_send"]
        start = fields.Datetime.now() - timedelta(days=2)
        meeting = self.new_meeting(start=start, stop=start + timedelta(hours=1))
        self.assertEqual(self.home(self.organiser)["organisation"]["minutes_to_send"], before + 1)
        meeting.caissecash_minutes = "<p>Rien de spécial.</p>"
        meeting.action_caissecash_send_minutes()
        self.assertEqual(self.home(self.organiser)["organisation"]["minutes_to_send"], before)

    # --- Suivi des tâches et menus -----------------------------------------
    def test_task_follow_actions(self):
        for xmlid, expected in (
            ("caissecash_espace.action_caissecash_task_follow", {self.late_task, self.undated_task}),
            ("caissecash_espace.action_caissecash_task_late", {self.late_task}),
        ):
            action = self.env.ref(xmlid)
            tasks = self.env["project.task"].with_user(self.organiser).search(
                eval(action.domain) + [("project_id", "=", self.project.id)]
            )
            self.assertTrue(expected <= set(tasks), xmlid)
        self.late_task.state = "1_done"
        open_tasks = self.env["project.task"].search(
            eval(self.env.ref("caissecash_espace.action_caissecash_task_follow").domain)
        )
        self.assertNotIn(self.late_task, open_tasks)

    def test_menus(self):
        follow = self.env.ref("caissecash_espace.menu_caissecash_task_follow")
        visible = self.env["ir.ui.menu"].with_user(self.organiser)._visible_menu_ids()
        self.assertIn(follow.id, visible)
        self.assertIn(self.env.ref("caissecash_espace.menu_caissecash_meetings").id, visible)
        self.assertNotIn(follow.id, self.env["ir.ui.menu"].with_user(self.technician)._visible_menu_ids())
        root = self.env.ref("caissecash_espace.menu_caissecash_meetings")
        self.assertIn("reunions.svg", root.web_icon)

    # --- Récap du lundi -----------------------------------------------------
    def test_weekly_recap(self):
        self.new_meeting()
        before = self.general.message_ids
        self.env["caissecash.espace"]._cron_weekly_recap()
        posted = self.general.message_ids - before
        self.assertEqual(len(posted), 1)
        body = str(posted.body)
        self.assertIn("Point hebdo test", body)
        self.assertIn(self.late_task.name, body)
        self.assertIn("Driss", body)
        self.assertEqual(posted.author_id, self.env.ref("base.partner_root"))

    def test_weekly_recap_setting(self):
        cron = self.env.ref("caissecash_espace.ir_cron_weekly_recap")
        self.assertTrue(cron.active)
        settings = self.env["res.config.settings"].create({})
        self.assertTrue(settings.caissecash_weekly_recap)
        settings.caissecash_weekly_recap = False
        settings.execute()
        self.assertFalse(cron.active)
        self.assertFalse(self.env["res.config.settings"].create({}).caissecash_weekly_recap)
