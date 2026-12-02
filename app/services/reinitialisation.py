"""Service Réinitialiser tout (v1.0.6) : remise à zéro complète de l'appli.

Pour une nouvelle clinique : l'application redevient vide, prête à
l'emploi — comme si elle venait d'être installée.

Ce qui se passe, dans l'ordre :
1. SAUVEGARDE AUTOMATIQUE d'abord : un dossier daté est créé dans
   Sauvegardes (base + logo, comme la sauvegarde de fermeture, avec
   copie sur la clé USB si elle est branchée) — pour que rien ne soit
   vraiment perdu. Si la sauvegarde échoue, RIEN n'est effacé.
2. Toutes les données métier sont effacées (patients, consultations,
   ordonnances, factures, rendez-vous, stock, planning, actes,
   clôtures…) et tous les comptes sauf les administrateurs.
3. Tous les réglages sont remis par défaut (nom de clinique, logo,
   couleurs, téléphone…) — les lignes de réglages sont supprimées, les
   valeurs par défaut s'appliquent. Le marqueur « demo_auto_charge_faite »
   n'est JAMAIS effacé : une appli réinitialisée ne se recharge pas
   toute seule au redémarrage.
4. Le journal est effacé, puis UNE SEULE ligne est écrite :
   « Application réinitialisée par <admin> le <date> ».

C'est différent du bouton « Vider les données de démo » (qui reste) :
celui-ci ne vide que les données de démo et garde le journal ; la
réinitialisation efface TOUT (données réelles comprises) et remet les
réglages par défaut.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app.config import DATA_DIR
from app.models import (
    Acte, Appointment, AuditLog, CashClosing, Consultation, Invoice,
    Medication, Patient, Practitioner, Prescription, Setting, User,
)
from app.services import backup as backup_service
from app.services.demo_data import (
    DEMO_AUTO_KEY, DEMO_LOGO_FILENAME, vider_donnees_demo,
)

# Modèles comptés (dans le même ordre que l'affichage).
_MODELES_COMPTEES = (
    (Patient, "patients"),
    (Consultation, "consultations"),
    (Prescription, "ordonnances"),
    (Invoice, "factures"),
    (Appointment, "rendez_vous"),
    (Medication, "medicaments"),
    (Practitioner, "praticiens"),
    (Acte, "actes"),
    (CashClosing, "clotures"),
)


def apercu_reinitialisation(db: Session) -> dict:
    """Ce qui sera effacé (compteurs) + ce qui est gardé."""
    compteurs = {}
    for modele, nom in _MODELES_COMPTEES:
        nombre = db.query(modele).count()
        if nombre:
            compteurs[nom] = nombre
    comptes = db.query(User).filter(User.role != "admin").count()
    if comptes:
        compteurs["comptes"] = comptes
    lignes_journal = db.query(AuditLog).count()
    return {"compteurs": compteurs, "journal": lignes_journal}


def reinitialiser_application(db: Session, user: User) -> dict:
    """Réinitialise TOUTE l'application (voir la docstring du module).

    Renvoie le dossier de sauvegarde créé + les compteurs de ce qui a
    été effacé. Lève une exception si la sauvegarde échoue : dans ce
    cas, rien n'est effacé.
    """
    # 1. Sauvegarde automatique AVANT tout effacement.
    dossier = backup_service.do_auto_backup()
    try:
        backup_service.copy_backup_to_usb(dossier)
    except Exception:
        pass  # La clé USB est un bonus, pas un blocage.

    # 2. Toutes les données métier + comptes de démo + réglages de démo.
    compteurs = vider_donnees_demo(db, user)

    # 3. Tous les autres comptes non-admin (médecins, infirmiers,
    # réception, caisse…) : leurs lignes de journal perdent leur
    # auteur au lieu de bloquer la suppression.
    for compte in db.query(User).filter(User.role != "admin").all():
        db.query(AuditLog).filter(
            AuditLog.user_id == compte.id).update(
                {"user_id": None}, synchronize_session=False)
        db.query(AuditLog).filter(
            AuditLog.created_by == compte.id).update(
                {"created_by": None}, synchronize_session=False)
        db.delete(compte)
        compteurs["comptes"] = compteurs.get("comptes", 0) + 1

    # 4. Tous les réglages remis par défaut (sauf le marqueur de
    # chargement automatique, jamais effacé).
    db.query(Setting).filter(Setting.key != DEMO_AUTO_KEY).delete(
        synchronize_session=False)

    # 5. Fichiers de logo supprimés (la sauvegarde en garde une copie).
    for nom in backup_service.LOGO_NAMES + (DEMO_LOGO_FILENAME,):
        try:
            chemin = DATA_DIR / nom
            if chemin.is_file():
                chemin.unlink()
        except OSError:
            pass

    # 6. Journal effacé, puis UNE SEULE ligne de trace (c'est la
    # seule ligne qui survit à la réinitialisation).
    db.query(AuditLog).delete(synchronize_session=False)
    phrase = (
        f"Application réinitialisée par {user.full_name} "
        f"le {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    )
    entree = AuditLog(
        user_id=user.id,
        action="app.reinitialiser",
        entity_type="app",
        entity_id=None,
        details=phrase,
        created_by=user.id,
    )
    db.add(entree)
    db.commit()
    return {"sauvegarde": str(dossier), "supprime": compteurs}
