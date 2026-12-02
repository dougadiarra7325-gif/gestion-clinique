"""Journal d'audit : enregistre toute action sensible (dont la lecture d'un dossier).

Le journal ne s'efface JAMAIS par les actions ordinaires : aucune route,
aucun service, aucune restauration ne supprime de ligne de audit_log.
Seule exception, à la demande du propriétaire de la clinique : la
réinitialisation explicite du journal par l'administrateur
(« journal.reset », page /admin/journal/reinitialiser, avec confirmation),
qui efface toutes les lignes puis écrit aussitôt la ligne de
réinitialisation elle-même — la réinitialisation reste donc visible et
traçable. La page /admin/journal (pour l'administrateur / gérant) permet
de consulter tout l'historique, avec pagination et filtres.
"""
import json

from sqlalchemy.orm import Session

from app.models import AuditLog, User

# Libellés français des actions, pour la page du journal.
# (Sans apostrophe : Jinja échappe les variables dans le HTML.)
ACTION_LABELS = {
    "auth.login": "Connexion",
    "auth.logout": "Déconnexion",
    "auth.login_failed": "Échec de connexion",
    "auth.locked": "Compte verrouillé (trop d'échecs)",
    "auth.password_change": "Mot de passe changé",
    "patient.create": "Patient créé",
    "patient.update": "Patient modifié",
    "patient.read": "Lecture du dossier patient",
    "patient.archive": "Patient archivé",
    "consultation.create": "Consultation créée",
    "consultation.archive": "Consultation archivée",
    "prescription.create": "Ordonnance créée",
    "prescription.dispense": "Ordonnance dispensée",
    "invoice.create": "Facture créée",
    "invoice.payment": "Paiement enregistré",
    "invoice.cancel": "Facture annulée",
    "invoice.credit_note": "Avoir créé",
    "invoice.archive": "Facture archivée",
    "invoice.pdf": "Facture exportée en PDF",
    "invoice.ticket": "Ticket de caisse imprimé",
    "invoice.ticket_80mm": "Ticket 80 mm imprimé",
    "appointment.create": "Rendez-vous créé",
    "appointment.status": "Statut de rendez-vous modifié",
    "medication.create": "Médicament créé",
    "stock.adjust": "Stock ajusté",
    "stock.fefo": "Sortie de stock (FEFO)",
    "supplier.create": "Fournisseur créé",
    "supplier_order.create": "Commande fournisseur créée",
    "supplier_order.deliver": "Livraison reçue",
    "supplier_order.cancel": "Commande fournisseur annulée",
    "certificate.pdf": "Certificat exporté en PDF",
    "consent.pdf": "Consentement exporté en PDF",
    "cash.close": "Clôture de caisse",
    "vaccination.create": "Vaccin ajouté au carnet",
    "vaccination.done": "Vaccin marqué comme fait",
    "vaccination.archive": "Vaccin archivé",
    "patient.dossier_pdf": "Dossier patient exporté en PDF",
    "report.csv_export": "Rapport exporté en CSV",
    "report.pdf_export": "Rapport exporté en PDF",
    "report.health_pdf": "Rapport sanitaire exporté en PDF",
    "report.health_csv": "Rapport sanitaire exporté en CSV",
    "report.accounting_xlsx": "Export comptable Excel",
    "report.accounting_csv": "Export comptable CSV",
    "report.xlsx_export": "Rapport exporté en Excel",
    "user.create": "Compte utilisateur créé",
    "user.email_change": "E-mail du compte changé",
    "user.name_change": "Nom du compte modifié",
    "user.desactiver": "Compte désactivé",
    "user.reactiver": "Compte réactivé",
    "user.password_reset": "Mot de passe réinitialisé par l'admin",
    "practitioner.create": "Praticien créé",
    "settings.save": "Paramètres modifiés",
    "logo.upload": "Logo de la clinique téléversé",
    "backup.create": "Sauvegarde manuelle",
    "backup.usb": "Sauvegarde copiée sur clé USB",
    "backup.auto": "Sauvegarde automatique modifiée",
    "backup.download": "Sauvegarde téléchargée",
    "backup.restore": "Sauvegarde restaurée",
    "demo.charger": "Données de démo chargées",
    "backup.auto_restore": "Restauration automatique",
    "journal.reset": "Journal réinitialisé",
    "leave.create": "Congé de praticien enregistré",
    "planning.horaires": "Horaires de travail modifiés",
    "planning.tache": "Tâche créée",
    "planning.tache_faite": "Tâche terminée",
    "planning.tache_reouverte": "Tâche remise à faire",
    "planning.conge": "Congé / absence enregistré",
    "planning.conge_supprime": "Congé / absence supprimé",
    "planning.conge_praticien_supprime": "Congé de praticien supprimé",
    "planning.tache_supprimee": "Tâche supprimée",
    # Suppressions en cascade (v1.0.5) : l'élément et tout ce qui est lié.
    "patient.supprimer": "Patient supprimé (avec son historique)",
    "consultation.supprimer": "Consultation supprimée",
    "prescription.supprimer": "Ordonnance supprimée",
    "appointment.supprimer": "Rendez-vous supprimé",
    "invoice.supprimer": "Facture supprimée",
    "medication.supprimer": "Médicament supprimé",
    "medication_lot.supprimer": "Lot de médicament supprimé",
    "practitioner.supprimer": "Médecin supprimé (désactivé, ancien comportement)",
    "medecin.supprimer": "Médecin supprimé (avec son compte)",
    "infirmier.supprimer": "Infirmier supprimé (avec son compte)",
    "acte.supprimer": "Acte supprimé (définitivement)",
    "acte.archive": "Acte archivé",
    "acte.restore": "Acte restauré des archives",
    "template.supprimer": "Modèle d'ordonnance supprimé (définitivement)",
    "interaction.delete": "Interaction médicamenteuse supprimée (définitivement)",
    "actes.tout_supprimer": "Tous les actes supprimés",
    "archives.vider": "Archives vidées (réinitialisation)",
    "cloture.supprimer": "Clôture de caisse supprimée",
    "planning.horaire_supprime": "Horaire supprimé",
    "partie.vider": "Partie vidée entièrement",
    "app.reinitialiser": "Application réinitialisée",
    "insurance.supprimer": "Assurance supprimée",
    "package.supprimer": "Forfait supprimé",
    "subscription.supprimer": "Abonnement supprimé",
    "supplier.supprimer": "Fournisseur supprimé",
    "supplier_order.supprimer": "Commande fournisseur supprimée",
    "certificate.supprimer": "Certificat supprimé",
    "consent.supprimer": "Consentement supprimé",
    "admission.supprimer": "Hospitalisation supprimée",
    "nursing_care.supprimer": "Soin infirmier supprimé",
    "lab.supprimer": "Analyse supprimée",
    "waiting.supprimer": "Inscription en liste d'attente supprimée",
    "vaccination.supprimer": "Vaccin supprimé",
    "expense.supprimer": "Charge supprimée",
    "satisfaction.supprimer": "Avis de satisfaction supprimé",
    "recurring.supprimer": "Suivi récurrent supprimé",
}


def action_label(action: str) -> str:
    """Libellé français d'une action (l'action brute sinon)."""
    return ACTION_LABELS.get(action, action)


def log_action(
    db: Session,
    user: User | None,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    details: dict | None = None,
) -> None:
    """Écrit une ligne d'audit. Aucune donnée sensible en clair dans les détails."""
    entry = AuditLog(
        user_id=user.id if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=json.dumps(details or {}, ensure_ascii=False),
        created_by=user.id if user else None,
    )
    db.add(entry)
    db.flush()


def log_journal_reset(db: Session, user: User) -> None:
    """Écrit la ligne de réinitialisation du journal, juste après l'effacement.

    Seule ligne qui survit à une réinitialisation : elle dit qui a
    réinitialisé et quand. Ses détails sont une phrase en clair (pas du
    JSON) pour être lisible telle quelle sur la page du journal.
    """
    from datetime import datetime

    phrase = (
        f"Journal réinitialisé par {user.full_name} "
        f"le {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    entry = AuditLog(
        user_id=user.id,
        action="journal.reset",
        entity_type="journal",
        entity_id=None,
        details=phrase,
        created_by=user.id,
    )
    db.add(entry)
    db.flush()
