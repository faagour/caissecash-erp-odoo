{
    "name": "CaisseCash ERP — Mon espace",
    "version": "19.0.1.6.0",
    "category": "Productivity",
    "summary": "Page d'accueil « Mon espace », pointage en un clic, animations et classement de l'équipe",
    "description": """
CaisseCash ERP — Mon espace
===========================
- Page d'accueil « Mon espace » (accueil par défaut de chaque utilisateur) :
  pointage en un clic, mes tâches du jour, messages non lus, raccourcis,
  qui est présent aujourd'hui, classement de la semaine, et le parcours
  client « Du prospect au SAV » avec le nombre de dossiers à chaque étape.
- « Mes objectifs » : les objectifs de l'année dont on est responsable, avec
  l'avancement et ce qui est attendu à date.
- Raccourcis « Créer » (prospect, installation, ticket SAV, dépense) selon les
  droits, et guide « Bien démarrer » adapté au rôle de chacun.
- Paramètres > CaisseCash : objectif de l'équipe, phrases de motivation, étapes
  du parcours client, seuils de retard des objectifs.
- Menu des applications rangé par rubrique (Au quotidien, Du prospect au SAV,
  Gestion), noms clairs (Clients, Stock, Pointage…) ; les applications
  inutilisées n'apparaissent qu'en mode développeur.
- Tâche terminée (bouton ✔, glisser dans « Terminé » ou case « Fait ») :
  animation « Bravo » et annonce dans le canal du pôle.
- Rôle « Organisation & secrétariat » : application « Réunions » (ordre du
  jour préparé automatiquement, compte rendu envoyé aux participants et dans
  « Général », tâches décidées en réunion), « Suivi des tâches » de toute
  l'équipe par personne (en retard, sans date limite, en attente), bloc
  « Organisation de l'équipe » dans Mon espace et récap du lundi dans « Général ».
- Application « Documents » : dossiers partagés de l'équipe (financement,
  administratif, commercial, technique), plusieurs fichiers ajoutés d'un coup,
  aperçu des PDF et des images, recherche, dossiers réservés à la direction.
- Pointage sans géolocalisation.
- Icônes d'applications et tableau des tâches aux couleurs vives.
""",
    "author": "CaisseCash",
    "license": "LGPL-3",
    "depends": ["web", "mail", "bus", "calendar", "hr", "hr_attendance", "project", "caissecash_erp"],
    "data": [
        "security/caissecash_organisation_security.xml",
        "security/ir.model.access.csv",
        "security/caissecash_document_security.xml",
        "views/caissecash_meeting_views.xml",
        "views/caissecash_document_views.xml",
        "data/espace_data.xml",
        "data/caissecash_journey_data.xml",
        "data/caissecash_recap_cron.xml",
        "data/caissecash_document_data.xml",
        "views/project_project_views.xml",
        "views/caissecash_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "caissecash_espace/static/src/**/*.js",
            "caissecash_espace/static/src/**/*.xml",
            "caissecash_espace/static/src/**/*.scss",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": True,
    "auto_install": False,
}
