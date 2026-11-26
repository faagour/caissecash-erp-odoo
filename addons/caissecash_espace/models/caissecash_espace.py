from collections import defaultdict, Counter
from datetime import datetime, time, timedelta

import pytz
from markupsafe import Markup

from odoo import api, fields, models
from odoo.tools import format_datetime

from .calendar_event import OPEN_TASKS, WAITING_TASKS, task_line
from .project_task import DONE, first_name
from .res_config_settings import DEFAULT_QUOTES, QUOTES_PARAM, WEEKLY_GOAL_PARAM

DEFAULT_TZ = "Africa/Casablanca"
ORGANISATION_GROUP = "caissecash_espace.group_organisation"
ORGANISATION = (ORGANISATION_GROUP, "caissecash_erp.group_direction")


def iso_utc(dt):
    return dt and dt.isoformat() + "Z"


# Guide « Bien démarrer », selon le rôle : (groupe, rôle, étapes). Chaque étape :
# (icône, titre, explication, action ouverte au clic). Le premier rôle trouvé
# l'emporte (la direction hérite de tous les autres ; l'organisation passe avant,
# car elle se cumule avec la direction).
ROLE_GUIDES = [
    (ORGANISATION_GROUP, "Organisation", [
        ("📅", "Planifier une réunion", "Date, participants et ordre du jour",
         "caissecash_espace.action_caissecash_meeting"),
        ("📋", "Suivre les tâches de l'équipe", "Qui fait quoi, et pour quand",
         "caissecash_espace.action_caissecash_task_follow"),
        ("⏰", "Relancer les tâches en retard", "Changer la date ou la personne si besoin",
         "caissecash_espace.action_caissecash_task_late"),
        ("📨", "Envoyer les comptes rendus", "Les décisions et les tâches de chaque réunion",
         "caissecash_espace.action_caissecash_meeting_minutes"),
    ]),
    ("caissecash_erp.group_direction", "Direction", [
        ("🎯", "Fixer les objectifs de l'année", "Toutes les cibles dans un seul tableau",
         "caissecash_erp.action_caissecash_objective_plan"),
        ("📊", "Suivre le tableau de bord", "Facturé, encaissé, dépenses et objectifs",
         "caissecash_erp.action_caissecash_dashboard_home"),
        ("👥", "Donner les accès à l'équipe", "Un rôle par personne : commercial, technicien…",
         "base.action_res_users"),
        ("⚙️", "Régler CaisseCash", "Objectif de l'équipe, parcours client, seuils de retard",
         "caissecash_espace.action_caissecash_settings"),
    ]),
    ("caissecash_erp.group_comptabilite", "Finance", [
        ("🧾", "Factures à encaisser", "Relancer les clients en retard de paiement",
         "account.action_move_out_invoice"),
        ("💸", "Enregistrer une dépense", "Ticket, facture, frais", "caissecash_erp.action_caissecash_expense"),
        ("📊", "Suivre le tableau de bord", "Facturé, encaissé et dépenses",
         "caissecash_erp.action_caissecash_dashboard_home"),
        ("🏆", "Voir les objectifs", "Où en est l'entreprise sur l'année", "caissecash_erp.action_caissecash_objective"),
    ]),
    ("caissecash_erp.group_commercial", "Commercial", [
        ("🎯", "Ajouter un prospect", "Chaque restaurant intéressé, même à peine", "crm.crm_lead_action_pipeline"),
        ("📝", "Préparer un devis", "À envoyer au client pour validation", "sale.action_quotations_with_onboarding"),
        ("🏪", "Suivre les établissements", "Les restaurants équipés et leur matériel",
         "caissecash_erp.action_caissecash_establishment"),
        ("🏆", "Voir mes objectifs", "Où j'en suis sur l'année", "caissecash_erp.action_caissecash_objective"),
    ]),
    ("caissecash_erp.group_stock", "Stock", [
        ("📥", "Entrée de stock", "Le fournisseur a livré : articles et numéros de série",
         "caissecash_erp.action_caissecash_stock_entry"),
        ("📤", "Sortie de stock", "Le matériel part chez un client ou pour une installation",
         "caissecash_erp.action_caissecash_stock_exit"),
        ("🛒", "Voir ce qu'il faut racheter", "Les articles passés sous leur seuil d'alerte",
         "caissecash_erp.action_caissecash_restock"),
        ("🔧", "Préparer les installations", "Le matériel à sortir pour chaque intervention",
         "caissecash_erp.action_caissecash_installation"),
    ]),
    ("caissecash_erp.group_technicien", "Technicien", [
        ("🔧", "Voir mes installations", "Matériel, checklist, puis « Marquer terminée »",
         "caissecash_erp.action_caissecash_installation"),
        ("🛠️", "Traiter mes tickets SAV", "Diagnostic, actions, solution", "caissecash_erp.action_caissecash_sav_ticket"),
        ("✅", "Terminer mes tâches", "Le bouton ✓ suffit", "caissecash_espace.action_caissecash_my_tasks"),
    ]),
    ("caissecash_erp.group_stagiaire", "Stagiaire", [
        ("🔧", "Voir mes installations", "Celles qui me sont confiées", "caissecash_erp.action_caissecash_installation"),
        ("🛠️", "Voir mes tickets SAV", "Ceux qui me sont confiés", "caissecash_erp.action_caissecash_sav_ticket"),
        ("✅", "Terminer mes tâches", "Le bouton ✓ suffit", "caissecash_espace.action_caissecash_my_tasks"),
    ]),
]
TEAM_GUIDE = ("Équipe", [
    ("✅", "Mes tâches", "Ce que j'ai à faire, le bouton ✓ quand c'est fait",
     "caissecash_espace.action_caissecash_my_tasks"),
    ("💬", "Discussion", "Les canaux de l'équipe", "mail.action_discuss"),
    ("📅", "Agenda", "Rendez-vous et réunions", "calendar.action_calendar_event"),
])

# Raccourcis « Créer » : (clé, icône, libellé, modèle, valeurs par défaut, action
# à ouvrir ou None pour la fiche du modèle, rôles ou None pour tous). Chacun
# n'apparaît qu'à ceux qui peuvent créer ce type de fiche.
SALES = ("caissecash_erp.group_commercial", "caissecash_erp.group_direction")
CREATE_SHORTCUTS = [
    ("meeting", "📅", "Réunion", "calendar.event", {"default_caissecash_is_meeting": True},
     "caissecash_espace.action_caissecash_meeting_new", ORGANISATION),
    ("prospect", "🎯", "Prospect", "crm.lead", {"default_type": "opportunity"}, None, None),
    ("customer", "👤", "Client", "res.partner", {}, "caissecash_erp.action_caissecash_customer_new", SALES),
    ("partner", "🤝", "Partenaire", "res.partner", {}, "caissecash_erp.action_caissecash_partner_new", SALES),
    ("installation", "🔧", "Installation", "caissecash.installation", {}, None, None),
    ("sav", "🛠️", "Ticket SAV", "caissecash.sav.ticket", {}, None, None),
    ("stock_entry", "📥", "Entrée de stock", "caissecash.stock.entry", {},
     "caissecash_erp.action_caissecash_stock_entry", None),
    ("stock_exit", "📤", "Sortie de stock", "caissecash.stock.exit", {},
     "caissecash_erp.action_caissecash_stock_exit", None),
    ("expense", "🧾", "Dépense", "caissecash.expense", {}, None, None),
]


class CaissecashEspace(models.AbstractModel):
    _name = "caissecash.espace"
    _description = "Données de la page d'accueil « Mon espace »"

    @api.model
    def get_home_data(self):
        user = self.env.user
        now = fields.Datetime.now()
        tz = pytz.timezone(user.tz or "Africa/Casablanca")
        today = now.replace(tzinfo=pytz.utc).astimezone(tz).date()
        week_start = (
            tz.localize(datetime.combine(today - timedelta(days=today.weekday()), time.min))
            .astimezone(pytz.utc)
            .replace(tzinfo=None)
        )

        Task = self.env["project.task"]
        open_domain = [("user_ids", "in", user.id), ("project_id", "!=", False), ("is_closed", "=", False)]
        tasks = Task.search(open_domain, order="date_deadline asc, priority desc, id desc", limit=6)

        partner = user.partner_id
        unread = sum(
            self.env["discuss.channel.member"].search([("partner_id", "=", partner.id)]).mapped("message_unread_counter")
        ) + self.env["mail.notification"].sudo().search_count(
            [("res_partner_id", "=", partner.id), ("is_read", "=", False), ("notification_type", "=", "inbox")]
        )

        employees = self._team_employees()

        done_this_week = Task.sudo().search([("caissecash_done_date", ">=", week_start), ("state", "=", DONE)])
        done_by_user = Counter(uid for task in done_this_week for uid in task.user_ids.ids)
        leaderboard = sorted(
            (
                {
                    "user_id": e.user_id.id,
                    "name": first_name(e.user_id),
                    "avatar": f"/web/image/res.users/{e.user_id.id}/avatar_128",
                    "count": done_by_user[e.user_id.id],
                }
                for e in employees
            ),
            key=lambda row: (-row["count"], row["name"]),
        )

        employee = user.employee_id.sudo()
        attendance = employee and {
            "state": employee.attendance_state,
            "last_check_in": iso_utc(employee.last_check_in),
            "hours_previously_today": employee.hours_previously_today,
        }

        create_shortcuts = [
            {"key": key, "icon": icon, "label": label, "model": model, "context": context, "action": action}
            for key, icon, label, model, context, action, groups in CREATE_SHORTCUTS
            if model in self.env and self.env[model].has_access("create")
            and (not groups or any(user.has_group(group) for group in groups))
        ]

        # Étapes affichées (réglables par l'administrateur) que l'utilisateur peut consulter.
        journey = self.env["caissecash.journey.step"]._home_data()

        # Objectifs de l'année dont l'utilisateur est responsable.
        Objective = self.env["caissecash.objective"]
        my_objectives = (
            Objective.search([("user_id", "=", user.id), ("year", "=", today.year)])._caissecash_card_data()
            if Objective.has_access("read") else []
        )

        return {
            "user": {"id": user.id, "first_name": first_name(user), "lang": user.lang},
            "attendance": attendance or False,
            "tasks": [
                {
                    "id": t.id,
                    "name": t.name,
                    "project": t.project_id.name,
                    "deadline": iso_utc(t.date_deadline),
                    "overdue": bool(t.date_deadline and t.date_deadline < now),
                    "priority": t.priority == "1",
                }
                for t in tasks
            ],
            "counts": {
                "tasks": Task.search_count(open_domain),
                "overdue": Task.search_count(open_domain + [("date_deadline", "<", now)]),
                "unread": unread,
                "done_week": done_by_user[user.id],
            },
            "team": [
                {
                    "id": e.id,
                    "name": first_name(e),
                    "avatar": f"/web/image/hr.employee.public/{e.id}/avatar_128",
                    "job": e.job_title or "",
                    "present": e.attendance_state == "checked_in",
                }
                for e in employees
            ],
            "leaderboard": leaderboard,
            "team_done": len(done_this_week),
            "weekly_goal": self._weekly_goal(),
            "create": create_shortcuts,
            "journey": journey,
            "objectives": {
                "year": today.year,
                "items": my_objectives,
                "update_view_id": self.env.ref("caissecash_erp.view_caissecash_objective_update_form").id,
            },
            "quotes": self._quotes(),
            "guide": self._guide(user),
            "organisation": self._organisation_data(user, now),
        }

    @api.model
    def _team_employees(self):
        """Équipe : employés liés à un utilisateur interne, hors compte
        administrateur. sudo limité au nom, à la photo et à la présence du jour."""
        admin = self.env.ref("base.user_admin")
        return self.env["hr.employee"].sudo().search(
            [("user_id", "!=", False), ("user_id.share", "=", False), ("user_id", "!=", admin.id)], order="name"
        )

    @api.model
    def _team_users(self):
        return self._team_employees().user_id.sudo(False)

    @api.model
    def _organisation_data(self, user, now):
        """Bloc « Organisation de l'équipe » de Mon espace (rôle Organisation)."""
        if not user.has_group(ORGANISATION_GROUP):
            return False
        Task = self.env["project.task"]
        Event = self.env["calendar.event"]
        next_meeting = Event.search(
            [("caissecash_is_meeting", "=", True), ("start", ">=", now)], order="start asc", limit=1
        )
        return {
            "next_meeting": {
                "id": next_meeting.id,
                "name": next_meeting.name,
                "start": iso_utc(next_meeting.start),
            } if next_meeting else False,
            "late": Task.search_count(OPEN_TASKS + [("date_deadline", "<", now)]),
            "no_deadline": Task.search_count(OPEN_TASKS + [("date_deadline", "=", False)]),
            "waiting": Task.search_count(OPEN_TASKS + WAITING_TASKS),
            "minutes_to_send": Event.search_count(self._minutes_to_send_domain(now)),
        }

    @api.model
    def _minutes_to_send_domain(self, now):
        """Réunions des 30 derniers jours dont le compte rendu n'est pas parti."""
        return [
            ("caissecash_is_meeting", "=", True),
            ("start", "<", now),
            ("start", ">=", now - timedelta(days=30)),
            ("caissecash_minutes_sent", "=", False),
        ]

    # ------------------------------------------------------------------
    # Récap du lundi (tâche planifiée)
    # ------------------------------------------------------------------
    @api.model
    def _cron_weekly_recap(self):
        channel = self.env.ref("mail.channel_all_employees", raise_if_not_found=False)
        if not channel:
            return
        channel.sudo().message_post(
            body=self._weekly_recap_body(),
            author_id=self.env.ref("base.partner_root").id,
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )

    @api.model
    def _weekly_recap_body(self):
        now = fields.Datetime.now()
        Task = self.env["project.task"].sudo()
        langs = [code for code, _name in self.env["res.lang"].get_installed()]
        lang = "fr_FR" if "fr_FR" in langs else self.env.lang

        meetings = self.env["calendar.event"].sudo().search(
            [("caissecash_is_meeting", "=", True), ("start", ">=", now), ("start", "<", now + timedelta(days=7))],
            order="start asc",
        )
        parts = [Markup("<p><b>📋 Récap de la semaine</b></p><p><b>Réunions prévues</b></p>")]
        if meetings:
            parts.append(Markup("<ul>%s</ul>") % Markup("").join(
                Markup("<li>%s : <a href='/odoo/reunions/%s'>%s</a></li>")
                % (format_datetime(self.env, m.start, tz=DEFAULT_TZ, dt_format="EEEE d MMMM 'à' HH:mm", lang_code=lang),
                   m.id, m.name)
                for m in meetings
            ))
        else:
            parts.append(Markup("<p><i>Aucune réunion prévue cette semaine.</i></p>"))

        late = Task.search(OPEN_TASKS + [("date_deadline", "<", now)], order="date_deadline asc")
        parts.append(Markup("<p><b>Tâches en retard</b></p>"))
        if late:
            by_person = defaultdict(lambda: Task.browse())
            for task in late:
                for user in task.user_ids or [self.env["res.users"]]:
                    by_person[user] |= task
            items = []
            for user, tasks in sorted(by_person.items(), key=lambda item: first_name(item[0]) or "~"):
                lines = Markup(", ").join(task_line(task) for task in tasks[:5])
                more = Markup(" … et %s autre(s)") % (len(tasks) - 5) if len(tasks) > 5 else ""
                items.append(
                    Markup("<li><b>%s</b> (%s) : %s%s</li>")
                    % (first_name(user) or "Sans responsable", len(tasks), lines, more)
                )
            parts.append(Markup("<ul>%s</ul>") % Markup("").join(items))
        else:
            parts.append(Markup("<p><i>Aucune tâche en retard. Bravo à toute l'équipe !</i></p>"))

        no_deadline = Task.search_count(OPEN_TASKS + [("date_deadline", "=", False)])
        if no_deadline:
            parts.append(Markup("<p>%s tâche(s) ouverte(s) n'ont pas encore de date limite.</p>") % no_deadline)
        done = Task.search_count([("caissecash_done_date", ">=", now - timedelta(days=7)), ("state", "=", DONE)])
        parts.append(Markup("<p>✅ %s tâche(s) terminée(s) ces 7 derniers jours.</p>") % done)
        return Markup("").join(parts)

    @api.model
    def _weekly_goal(self):
        try:
            return max(1, int(self.env["ir.config_parameter"].sudo().get_param(WEEKLY_GOAL_PARAM, 15)))
        except (TypeError, ValueError):
            return 15

    @api.model
    def _quotes(self):
        text = self.env["ir.config_parameter"].sudo().get_param(QUOTES_PARAM) or ""
        quotes = [line.strip() for line in text.splitlines() if line.strip()]
        return quotes or DEFAULT_QUOTES

    @api.model
    def _guide(self, user):
        """Guide « Bien démarrer » du rôle de l'utilisateur, limité aux écrans
        qu'il a le droit d'ouvrir."""
        role, steps = next(
            ((role, steps) for group, role, steps in ROLE_GUIDES if user.has_group(group)), TEAM_GUIDE
        )
        visible = []
        for icon, title, hint, xmlid in steps:
            action = self.env.ref(xmlid, raise_if_not_found=False)
            if not action:
                continue
            model = action._name == "ir.actions.act_window" and action.sudo().res_model
            if model and (model not in self.env or not self.env[model].has_access("read")):
                continue
            visible.append({"icon": icon, "title": title, "hint": hint, "action": xmlid})
        return {"role": role, "steps": visible, "hidden": user.caissecash_hide_guide}

    @api.model
    def set_guide_hidden(self, hidden=True):
        """Masque ou réaffiche le guide « Bien démarrer » de l'utilisateur."""
        self.env.user.sudo().caissecash_hide_guide = bool(hidden)
        return True
