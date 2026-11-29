import os

from odoo import api, fields, models
from odoo.exceptions import UserError

# Type de fichier selon l'extension : pour l'icône, les filtres et l'aperçu.
FILE_TYPES = [
    ("pdf", "PDF"),
    ("image", "Image"),
    ("text", "Texte"),
    ("sheet", "Tableur"),
    ("slides", "Présentation"),
    ("archive", "Archive"),
    ("other", "Autre"),
]
EXTENSIONS = {
    "pdf": "pdf",
    **dict.fromkeys(("png", "jpg", "jpeg", "gif", "webp", "svg"), "image"),
    **dict.fromkeys(("doc", "docx", "odt", "rtf", "txt"), "text"),
    **dict.fromkeys(("xls", "xlsx", "ods", "csv"), "sheet"),
    **dict.fromkeys(("ppt", "pptx", "odp"), "slides"),
    **dict.fromkeys(("zip", "rar", "7z"), "archive"),
}
ICONS = {"pdf": "📕", "image": "🖼️", "text": "📝", "sheet": "📊", "slides": "📽️", "archive": "🗜️", "other": "📎"}


def file_type(filename):
    extension = os.path.splitext(filename or "")[1].lower().lstrip(".")
    return EXTENSIONS.get(extension, "other")


class CaissecashDocumentFolder(models.Model):
    """Dossier partagé de l'équipe (financement, administratif…). On y ajoute
    plusieurs fichiers d'un coup ; chacun devient un document du dossier."""

    _name = "caissecash.document.folder"
    _description = "Dossier de documents"
    _order = "sequence, name, id"

    name = fields.Char("Nom du dossier", required=True)
    description = fields.Text("Description", help="Ce que l'on range dans ce dossier.")
    sequence = fields.Integer(default=10)
    color = fields.Integer("Couleur")
    active = fields.Boolean(default=True)
    direction_only = fields.Boolean(
        "Réservé à la direction",
        help="Coché : seuls la direction et l'organisation voient ce dossier et ses documents.",
    )
    document_ids = fields.One2many("caissecash.document", "folder_id", string="Documents")
    document_count = fields.Integer("Nombre de documents", compute="_compute_document_stats")
    last_document_date = fields.Datetime("Dernier ajout", compute="_compute_document_stats")
    upload_ids = fields.Many2many(
        "ir.attachment", string="Ajouter des fichiers",
        compute="_compute_upload_ids", inverse="_inverse_upload_ids",
    )

    def _compute_document_stats(self):
        stats = {
            folder.id: (count, last)
            for folder, count, last in self.env["caissecash.document"]._read_group(
                [("folder_id", "in", self.ids)], ["folder_id"], ["__count", "create_date:max"]
            )
        }
        for folder in self:
            folder.document_count, folder.last_document_date = stats.get(folder.id, (0, False))

    def _compute_upload_ids(self):
        # Zone d'envoi : toujours vide à l'ouverture, les fichiers envoyés
        # deviennent des documents à l'enregistrement (_inverse_upload_ids).
        self.upload_ids = False

    def _inverse_upload_ids(self):
        Document = self.env["caissecash.document"]
        for folder in self:
            # Seulement les fichiers que l'utilisateur vient d'envoyer dans ce
            # dossier : jamais la pièce jointe d'une autre fiche.
            uploads = folder.upload_ids.filtered(
                lambda a: a.res_model == self._name and a.res_id in (0, folder.id)
                and not a.res_field and a.create_uid == self.env.user
            )
            if uploads:
                Document.create([{
                    "folder_id": folder.id,
                    "name": os.path.splitext(attachment.name)[0] or attachment.name,
                    "file": attachment.datas,
                    "file_name": attachment.name,
                } for attachment in uploads])
                uploads.unlink()
        self.invalidate_recordset(["upload_ids", "document_ids", "document_count", "last_document_date"])

    @api.ondelete(at_uninstall=False)
    def _unlink_only_empty(self):
        for folder in self.with_context(active_test=False):
            if folder.document_ids:
                raise UserError(
                    f"Le dossier « {folder.name} » contient encore {len(folder.document_ids)} document(s). "
                    "Déplacez-les ou supprimez-les d'abord, ou archivez le dossier."
                )

    def action_store_uploads(self):
        """Bouton « Ranger dans le dossier » : l'enregistrement qui précède
        l'appel range les fichiers envoyés (_inverse_upload_ids)."""
        return True

    def action_open_documents(self):
        """Les documents du dossier, en vignettes (application Documents)."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("caissecash_espace.action_caissecash_document")
        action["name"] = self.name
        action["context"] = {"searchpanel_default_folder_id": self.id, "default_folder_id": self.id}
        return action


class CaissecashDocument(models.Model):
    _name = "caissecash.document"
    _description = "Document"
    _order = "create_date desc, id desc"

    name = fields.Char("Nom", required=True)
    folder_id = fields.Many2one(
        "caissecash.document.folder", string="Dossier", required=True, index=True, ondelete="restrict",
    )
    file = fields.Binary("Fichier", attachment=True, required=True)
    file_name = fields.Char("Nom du fichier")
    file_type = fields.Selection(FILE_TYPES, string="Type", compute="_compute_file_type", store=True)
    file_icon = fields.Char("Icône", compute="_compute_file_icon")
    note = fields.Text("Note")

    @api.depends("file_name")
    def _compute_file_type(self):
        for document in self:
            document.file_type = file_type(document.file_name)

    @api.depends("file_type")
    def _compute_file_icon(self):
        for document in self:
            document.file_icon = ICONS.get(document.file_type, ICONS["other"])

    def action_download(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/file?download=true&filename_field=file_name",
            "target": "download",
        }

    @api.onchange("file_name")
    def _onchange_file_name(self):
        if self.file_name and not self.name:
            self.name = os.path.splitext(self.file_name)[0] or self.file_name
