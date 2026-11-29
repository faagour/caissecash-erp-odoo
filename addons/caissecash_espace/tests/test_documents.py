import base64

from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import TransactionCase, tagged

PDF = base64.b64encode(b"%PDF-1.4 test")


@tagged("post_install", "-at_install")
class TestDocuments(TransactionCase):
    """Application « Documents » : dossiers, envoi de plusieurs fichiers,
    dossiers réservés à la direction."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group_user = cls.env.ref("base.group_user")

        def user(login, *groups):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": login, "login": login, "email": f"{login}@example.com",
                "group_ids": [(6, 0, [group_user.id, *(cls.env.ref(g).id for g in groups)])],
            })

        cls.director = user("direction.docs", "caissecash_erp.group_direction")
        cls.technician = user("tech.docs", "caissecash_erp.group_technicien")
        cls.intern = user("stagiaire.docs", "caissecash_erp.group_stagiaire")
        cls.employee = user("employe.docs")
        cls.folder = cls.env["caissecash.document.folder"].create({"name": "Dossier test"})

    def upload(self, user, name, res_id):
        """Ce que fait le bouton « Ajouter des fichiers » (/web/binary/upload_attachment)."""
        return self.env["ir.attachment"].with_user(user).create({
            "name": name, "datas": PDF, "res_model": "caissecash.document.folder", "res_id": res_id,
        })

    def test_upload_several_files(self):
        folder = self.folder.with_user(self.technician)
        uploads = self.upload(self.technician, "Business plan.pdf", folder.id) | self.upload(
            self.technician, "Devis caisse.xlsx", folder.id
        )
        folder.write({"upload_ids": [Command.link(a.id) for a in uploads]})
        documents = folder.document_ids
        self.assertEqual(set(documents.mapped("name")), {"Business plan", "Devis caisse"})
        self.assertEqual(set(documents.mapped("file_type")), {"pdf", "sheet"})
        self.assertEqual(documents.filtered(lambda d: d.file_type == "pdf").file, PDF)
        self.assertEqual(documents.create_uid, self.technician)
        self.assertFalse(uploads.exists(), "les fichiers envoyés deviennent des documents")
        self.assertFalse(folder.upload_ids)
        self.assertEqual(folder.document_count, 2)
        self.assertTrue(folder.last_document_date)

    def test_upload_in_new_folder(self):
        upload = self.upload(self.director, "Statuts.pdf", 0)
        folder = self.env["caissecash.document.folder"].with_user(self.director).create({
            "name": "Nouveau dossier", "upload_ids": [Command.link(upload.id)],
        })
        self.assertEqual(folder.document_ids.name, "Statuts")
        self.assertFalse(upload.exists())

    def test_other_attachments_are_not_taken(self):
        partner = self.env["res.partner"].create({"name": "Client pièce jointe"})
        other = self.env["ir.attachment"].create({
            "name": "facture.pdf", "datas": PDF, "res_model": "res.partner", "res_id": partner.id,
        })
        self.folder.write({"upload_ids": [Command.link(other.id)]})
        self.assertTrue(other.exists())
        self.assertFalse(self.folder.document_ids)

    def test_file_types(self):
        Document = self.env["caissecash.document"]
        for file_name, expected in (("photo.JPG", "image"), ("pitch.pptx", "slides"), ("note.docx", "text"),
                                    ("archive.zip", "archive"), ("sans_extension", "other")):
            document = Document.create({"name": file_name, "folder_id": self.folder.id, "file": PDF,
                                        "file_name": file_name})
            self.assertEqual(document.file_type, expected, file_name)
            self.assertTrue(document.file_icon)

    def test_folder_with_documents_cannot_be_deleted(self):
        self.env["caissecash.document"].create({"name": "Doc", "folder_id": self.folder.id, "file": PDF,
                                                "file_name": "doc.pdf"})
        with self.assertRaises(UserError):
            self.folder.with_user(self.director).unlink()
        empty = self.env["caissecash.document.folder"].create({"name": "Vide"})
        with self.assertRaises(AccessError):
            empty.with_user(self.technician).unlink()
        empty.with_user(self.director).unlink()
        self.assertFalse(empty.exists())

    def test_direction_only_folder(self):
        secret = self.env["caissecash.document.folder"].create({"name": "Pacte", "direction_only": True})
        document = self.env["caissecash.document"].create({"name": "Pacte d'associés", "folder_id": secret.id,
                                                           "file": PDF, "file_name": "pacte.pdf"})
        for user in (self.technician, self.intern):
            self.assertNotIn(secret, self.env["caissecash.document.folder"].with_user(user).search([]))
            self.assertNotIn(document, self.env["caissecash.document"].with_user(user).search([]))
            self.assertIn(self.folder, self.env["caissecash.document.folder"].with_user(user).search([]))
        self.assertIn(secret, self.env["caissecash.document.folder"].with_user(self.director).search([]))
        self.assertIn(document, self.env["caissecash.document"].with_user(self.director).search([]))

    def test_access_and_menus(self):
        # Sans rôle CaisseCash (ex. comptable externe) : pas d'accès aux documents.
        self.assertFalse(self.env["caissecash.document"].with_user(self.employee).has_access("read"))
        self.assertFalse(self.env["caissecash.document"].with_user(self.intern).has_access("unlink"))
        root = self.env.ref("caissecash_espace.menu_caissecash_documents")
        self.assertIn("documents.svg", root.web_icon)
        Menu = self.env["ir.ui.menu"]
        self.assertIn(root.id, Menu.with_user(self.technician)._visible_menu_ids())
        self.assertNotIn(root.id, Menu.with_user(self.employee)._visible_menu_ids())
        self.assertTrue(self.env.ref("caissecash_espace.document_folder_financement").active)

    def test_open_documents_of_folder(self):
        action = self.folder.action_open_documents()
        self.assertEqual(action["res_model"], "caissecash.document")
        self.assertEqual(action["context"]["searchpanel_default_folder_id"], self.folder.id)
        self.assertEqual(action["context"]["default_folder_id"], self.folder.id)
        document = self.env["caissecash.document"].create({"name": "Doc", "folder_id": self.folder.id, "file": PDF,
                                                           "file_name": "doc.pdf"})
        download = document.action_download()
        self.assertEqual(download["target"], "download")
        self.assertIn(f"/web/content/caissecash.document/{document.id}/file?download=true", download["url"])
