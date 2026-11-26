from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import is_html_empty

from .project_task import first_name

# Tâches ouvertes des projets (les to-do personnels sans projet sont exclus).
OPEN_TASKS = [("project_id", "!=", False), ("is_closed", "=", False)]
WAITING_TASKS = [("stage_id.name", "=ilike", "%attente%")]
LIST_LIMIT = 15

AGENDA_TEMPLATE = Markup(
    "<ol>"
    "<li><b>Tour de table</b> : où en est chacun ?</li>"
    "<li><b>Tâches en retard ou en attente</b></li>"
    "<li><b>Décisions à prendre</b></li>"
    "<li><b>Prochaines étapes</b> : qui fait quoi, et pour quand</li>"
    "</ol>"
)


def task_line(task):
    """« Tâche — Prénom (échéance) », avec un lien vers la tâche."""
    people = ", ".join(first_name(user) for user in task.user_ids) or "personne"
    line = Markup("<a href='/odoo/project.task/%s'>%s</a> — %s") % (task.id, task.name, people)
    if task.date_deadline:
        deadline = fields.Datetime.context_timestamp(task, task.date_deadline)
        line += Markup(" (pour le %s)") % deadline.strftime("%d/%m")
    return line


def task_list(tasks, empty):
    if not tasks:
        return Markup("<p><i>%s</i></p>") % empty
    items = Markup("").join(Markup("<li>%s</li>") % task_line(task) for task in tasks[:LIST_LIMIT])
    more = len(tasks) - LIST_LIMIT
    if more > 0:
        items += Markup("<li>… et %s autre(s)</li>") % more
    return Markup("<ul>%s</ul>") % items


class CalendarEvent(models.Model):
    """Réunion d'équipe : un événement de l'agenda avec un ordre du jour, un
    compte rendu, et les tâches décidées pendant la réunion."""

    _inherit = "calendar.event"

    caissecash_is_meeting = fields.Boolean(
        "Réunion d'équipe", index=True,
        help="Coché pour les réunions internes (application Réunions), décoché pour les autres rendez-vous.",
    )
    caissecash_agenda = fields.Html("Ordre du jour")
    caissecash_minutes = fields.Html("Compte rendu", copy=False)
    caissecash_task_ids = fields.One2many("project.task", "caissecash_meeting_id", string="Tâches décidées", copy=False)
    caissecash_task_count = fields.Integer("Tâches", compute="_compute_caissecash_task_count")
    caissecash_minutes_sent = fields.Datetime("Compte rendu envoyé le", copy=False, readonly=True)
    caissecash_channel_id = fields.Many2one(
        "discuss.channel", string="Canal du compte rendu", domain=[("channel_type", "=", "channel")],
        default=lambda self: self.env.ref("mail.channel_all_employees", raise_if_not_found=False),
        help="Le compte rendu y est publié pour toute l'équipe, en plus de la notification envoyée aux participants.",
    )

    @api.depends("caissecash_task_ids")
    def _compute_caissecash_task_count(self):
        for event in self:
            event.caissecash_task_count = len(event.caissecash_task_ids)

    @api.model
    def default_get(self, fields_list):
        """Nouvelle réunion d'équipe : toute l'équipe invitée et un ordre du jour type."""
        defaults = super().default_get(fields_list)
        context = self.env.context
        if not context.get("default_caissecash_is_meeting"):
            return defaults
        if "partner_ids" in fields_list and "default_partner_ids" not in context:
            partners = self.env["caissecash.espace"]._team_users().partner_id | self.env.user.partner_id
            defaults["partner_ids"] = [Command.set(partners.ids)]
        if "caissecash_agenda" in fields_list and "default_caissecash_agenda" not in context:
            defaults["caissecash_agenda"] = AGENDA_TEMPLATE
        if "duration" in fields_list and "default_duration" not in context:
            defaults["duration"] = 1.0
        return defaults

    # ------------------------------------------------------------------
    # Ordre du jour
    # ------------------------------------------------------------------
    def _caissecash_previous_meeting(self):
        self.ensure_one()
        return self.search([
            ("caissecash_is_meeting", "=", True),
            ("start", "<", self.start or fields.Datetime.now()),
            ("id", "!=", self.id or 0),
        ], order="start desc", limit=1)

    def _caissecash_agenda_html(self):
        """Ordre du jour prêt à l'emploi : le modèle, plus les tâches à aborder."""
        self.ensure_one()
        Task = self.env["project.task"]
        now = fields.Datetime.now()
        late = Task.search(OPEN_TASKS + [("date_deadline", "<", now)], order="date_deadline asc")
        waiting = Task.search(OPEN_TASKS + WAITING_TASKS, order="date_deadline asc, id")
        no_deadline = Task.search_count(OPEN_TASKS + [("date_deadline", "=", False)])

        parts = [Markup("<ol>"), Markup("<li><b>Tour de table</b> : où en est chacun ?</li>")]
        previous = self._caissecash_previous_meeting()
        if previous:
            started = fields.Datetime.context_timestamp(self, previous.start).strftime("%d/%m")
            follow_up = previous.caissecash_task_ids.filtered(lambda t: not t.is_closed)
            parts.append(
                Markup("<li><b>Suivi de la réunion du %s</b> : tâches décidées pas encore terminées%s</li>")
                % (started, task_list(follow_up, "Toutes les tâches décidées sont terminées."))
            )
        parts += [
            Markup("<li><b>Tâches en retard</b>%s</li>") % task_list(late, "Aucune tâche en retard."),
            Markup("<li><b>Tâches en attente</b>%s</li>") % task_list(waiting, "Aucune tâche en attente."),
            Markup("<li><b>Décisions à prendre</b> : </li>"),
            Markup("<li><b>Prochaines étapes</b> : qui fait quoi, et pour quand</li>"),
            Markup("</ol>"),
        ]
        if no_deadline:
            parts.append(
                Markup("<p><i>%s tâche(s) ouverte(s) sans date limite : à fixer pendant la réunion.</i></p>")
                % no_deadline
            )
        return Markup("").join(parts)

    def action_caissecash_prepare_agenda(self):
        """Bouton « Préparer l'ordre du jour »."""
        for event in self:
            event.caissecash_agenda = event._caissecash_agenda_html()
        return True

    # ------------------------------------------------------------------
    # Compte rendu
    # ------------------------------------------------------------------
    def _caissecash_minutes_body(self):
        self.ensure_one()
        started = fields.Datetime.context_timestamp(self, self.start)
        attendees = ", ".join(first_name(p) for p in self.partner_ids) or "—"
        tasks = self.caissecash_task_ids
        return (
            Markup("<p><b>📝 Compte rendu : %s</b><br/>Réunion du %s · Participants : %s</p>")
            % (self.name, started.strftime("%d/%m/%Y à %H:%M"), attendees)
            + Markup(self.caissecash_minutes or "")
            + Markup("<p><b>Tâches décidées</b></p>")
            + task_list(tasks, "Aucune tâche décidée pendant cette réunion.")
            + Markup("<p><a href='/odoo/reunions/%s'>Ouvrir la réunion</a></p>") % self.id
        )

    def action_caissecash_send_minutes(self):
        """Bouton « Envoyer le compte rendu » : notification aux participants et
        publication dans le canal choisi (« Général » par défaut)."""
        self.ensure_one()
        if is_html_empty(self.caissecash_minutes):
            raise UserError("Rédigez d'abord le compte rendu (onglet « Compte rendu »), puis envoyez-le.")
        body = self._caissecash_minutes_body()
        author = self.env.user.partner_id
        self.message_post(
            body=body,
            partner_ids=(self.partner_ids - author).ids,
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        if self.caissecash_channel_id:
            self.caissecash_channel_id.sudo().message_post(
                body=body, author_id=author.id, message_type="comment", subtype_xmlid="mail.mt_comment",
            )
        self.caissecash_minutes_sent = fields.Datetime.now()
        where = f" et publié dans « {self.caissecash_channel_id.name} »" if self.caissecash_channel_id else ""
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": f"Compte rendu envoyé aux participants{where}.",
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_caissecash_view_tasks(self):
        """Bouton « Tâches » de la réunion."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("caissecash_espace.action_caissecash_task_follow")
        action.update({
            "name": f"Tâches : {self.name}",
            "domain": [("caissecash_meeting_id", "=", self.id)],
            "context": {"default_caissecash_meeting_id": self.id, "caissecash_no_default_user": True},
        })
        return action
