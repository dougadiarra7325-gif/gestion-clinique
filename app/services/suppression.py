"""Service Suppression (v1.0.5) : supprimer un élément AVEC tout ce qui est lié.

Règles posées par le propriétaire de la clinique :
- administrateur seulement (contrôlé par la route) ;
- confirmation en deux étapes : la page montre EXACTEMENT ce qui sera
  supprimé (l'élément + chaque groupe lié, avec les nombres) ;
- on PEUT supprimer même si l'élément a un historique : la suppression
  se fait en cascade (ex. un patient qui dit non après sa consultation
  et ses factures : on supprime le patient AVEC ses consultations,
  ordonnances, factures, rendez-vous…) ;
- chaque suppression est notée dans le journal d'activité (qui, quand,
  quoi : noms, codes, nombres d'éléments liés supprimés) — rien ne se
  volatilise sans trace ;
- la sauvegarde automatique garde une copie (dossier daté) ;
- l'archive des patients reste un autre chemin (archiver / restaurer).

Exceptions (expliquées sur la page de confirmation) :
- médecin (v1.0.6) : le praticien et son compte sont SUPPRIMÉS
  vraiment. Ce qui reste : ses consultations, ordonnances, avis de
  satisfaction et rendez-vous passés (le nom du médecin est gardé en
  texte sur chacun, pour que le dossier du patient montre toujours
  qui a consulté) ; ses rendez-vous à venir sont annulés. Ce qui
  part avec lui : ses modèles d'ordonnance, ses congés, ses suivis
  récurrents, ses inscriptions en liste d'attente, ses horaires, ses
  tâches et ses congés d'employé, ses recherches récentes.
- acte (v1.0.6, règle finale) : SUPPRIMÉ définitivement (ligne
  effacée), avec ses tarifs conventionnés. « Supprimer » ne désactive
  jamais, dans toute l'application ; pour garder un acte sans le
  supprimer, on l'archive (bouton « Archiver », restaurable depuis
  les Archives).

Suppression physique (lignes effacées de la base), enfants d'abord :
l'ordre suit celui du vidage des données de démo (clés étrangères
vérifiées, PRAGMA foreign_keys=ON).
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import Base
from app.models import (
    Acte, Admission, Appointment, AuditLog, CashClosing, Certificate,
    Consent, Consultation, Expense, Insurance, InsuranceRate, Invoice,
    InvoiceLine, LabRequest, Medication, MedicationLot, NursingCare,
    Package, Patient, Payment, Practitioner, PractitionerLeave,
    Prescription, PrescriptionLine, PrescriptionTemplate,
    RecentSearch, RecurringAppointment, SatisfactionSurvey,
    StaffLeave, StaffTask, StockMovement, Subscription,
    Supplier, SupplierOrder, SupplierOrderLine, User, Vaccination,
    WaitingListEntry, WorkSchedule, DrugInteraction,
)

# Un groupe de l'aperçu : (libellé du groupe, nombre, détail en clair).
Apercu = list[tuple[str, int, str]]


def _n(nombre: int, singulier: str, pluriel: str | None = None) -> str:
    """« 1 consultation » / « 3 consultations » (pluriel correct)."""
    if nombre == 1:
        return f"1 {singulier}"
    return f"{nombre} {pluriel or singulier + 's'}"


def _compter_supprimer(db: Session, requete) -> int:
    """Compte puis supprime les lignes d'une requête (bulk delete)."""
    nombre = requete.count()
    if nombre:
        requete.delete(synchronize_session=False)
    return nombre


def _supprimer_lignes_ordonnance(db: Session, ordonnance_id: int) -> int:
    """Supprime les lignes d'une ordonnance."""
    return _compter_supprimer(
        db, db.query(PrescriptionLine).filter(
            PrescriptionLine.prescription_id == ordonnance_id))


def _supprimer_ordonnance_cascade(db: Session, ordonnance_id: int) -> dict:
    """Supprime une ordonnance et ses lignes. Renvoie les compteurs."""
    compteurs = {"lignes_ordonnance": _supprimer_lignes_ordonnance(
        db, ordonnance_id)}
    _compter_supprimer(db, db.query(Prescription).filter(
        Prescription.id == ordonnance_id))
    return compteurs


def _supprimer_facture_cascade(db: Session, facture_id: int) -> dict:
    """Supprime une facture, ses lignes, ses paiements et ses avoirs."""
    compteurs: dict[str, int] = {}
    # Avoirs de cette facture d'abord (un avoir référence sa facture).
    avoirs = db.query(Invoice).filter(
        Invoice.credit_note_of_id == facture_id).all()
    for avoir in avoirs:
        sous = _supprimer_facture_cascade(db, avoir.id)
        for cle, valeur in sous.items():
            compteurs[cle] = compteurs.get(cle, 0) + valeur
    compteurs["paiements"] = _compter_supprimer(
        db, db.query(Payment).filter(Payment.invoice_id == facture_id))
    compteurs["lignes_facture"] = _compter_supprimer(
        db, db.query(InvoiceLine).filter(
            InvoiceLine.invoice_id == facture_id))
    _compter_supprimer(db, db.query(Invoice).filter(
        Invoice.id == facture_id))
    return compteurs


def _supprimer_consultation_cascade(db: Session, consultation_id: int) -> dict:
    """Supprime une consultation et tout ce qui en dépend."""
    compteurs: dict[str, int] = {}
    compteurs["satisfaction"] = _compter_supprimer(
        db, db.query(SatisfactionSurvey).filter(
            SatisfactionSurvey.consultation_id == consultation_id))
    compteurs["analyses"] = _compter_supprimer(
        db, db.query(LabRequest).filter(
            LabRequest.consultation_id == consultation_id))
    compteurs["certificats"] = _compter_supprimer(
        db, db.query(Certificate).filter(
            Certificate.consultation_id == consultation_id))
    compteurs["consentements"] = _compter_supprimer(
        db, db.query(Consent).filter(
            Consent.consultation_id == consultation_id))
    ordonnances = db.query(Prescription).filter(
        Prescription.consultation_id == consultation_id).all()
    lignes = 0
    for ordonnance in ordonnances:
        sous = _supprimer_ordonnance_cascade(db, ordonnance.id)
        lignes += sous.get("lignes_ordonnance", 0)
    compteurs["lignes_ordonnance"] = lignes
    compteurs["ordonnances"] = len(ordonnances)
    factures = db.query(Invoice).filter(
        Invoice.consultation_id == consultation_id).all()
    paiements = 0
    lignes_facture = 0
    for facture in factures:
        sous = _supprimer_facture_cascade(db, facture.id)
        paiements += sous.get("paiements", 0)
        lignes_facture += sous.get("lignes_facture", 0)
    compteurs["paiements"] = paiements
    compteurs["lignes_facture"] = lignes_facture
    compteurs["factures"] = len(factures)
    _compter_supprimer(db, db.query(Consultation).filter(
        Consultation.id == consultation_id))
    return compteurs


def _fusionner(compteurs: dict[str, int], ajout: dict[str, int]) -> None:
    """Additionne les compteurs d'une suppression dans un total."""
    for cle, valeur in ajout.items():
        compteurs[cle] = compteurs.get(cle, 0) + valeur


# ------------------------------------------------------------------ Patients
def _apercu_patient(db: Session, patient: Patient) -> Apercu:
    """Ce qui sera supprimé avec le patient (lui + tout son historique)."""
    apercu: Apercu = [(
        "Patient", 1,
        f"{patient.first_name} {patient.last_name} ({patient.code})")]
    groupes = [
        ("Consultations", "consultation", db.query(Consultation).filter(
            Consultation.patient_id == patient.id).count()),
        ("Ordonnances", "ordonnance", db.query(Prescription).filter(
            Prescription.patient_id == patient.id).count()),
        ("Factures", "facture", db.query(Invoice).filter(
            Invoice.patient_id == patient.id).count()),
        ("Rendez-vous", "rendez-vous", db.query(Appointment).filter(
            Appointment.patient_id == patient.id).count()),
        ("Hospitalisations", "hospitalisation", db.query(Admission).filter(
            Admission.patient_id == patient.id).count()),
        ("Analyses", "analyse", db.query(LabRequest).filter(
            LabRequest.patient_id == patient.id).count()),
        ("Certificats", "certificat", db.query(Certificate).filter(
            Certificate.patient_id == patient.id).count()),
        ("Consentements", "consentement", db.query(Consent).filter(
            Consent.patient_id == patient.id).count()),
        ("Soins infirmiers", "soin infirmier", db.query(NursingCare).filter(
            NursingCare.patient_id == patient.id).count()),
        ("Vaccins", "vaccin", db.query(Vaccination).filter(
            Vaccination.patient_id == patient.id).count()),
        ("Liste d'attente", "inscription en liste d'attente",
         db.query(WaitingListEntry).filter(
            WaitingListEntry.patient_id == patient.id).count()),
        ("Abonnements", "abonnement", db.query(Subscription).filter(
            Subscription.patient_id == patient.id).count()),
        ("Suivis récurrents", "suivi récurrent",
         db.query(RecurringAppointment).filter(
            RecurringAppointment.patient_id == patient.id).count()),
    ]
    for label, singulier, nombre in groupes:
        if nombre:
            apercu.append((label, nombre, _n(nombre, singulier)))
    return apercu


def _supprimer_patient(db: Session, patient: Patient, user: User) -> dict:
    """Supprime le patient AVEC tout son historique (cascade)."""
    pid = patient.id
    compteurs: dict[str, int] = {}
    compteurs["satisfaction"] = _compter_supprimer(
        db, db.query(SatisfactionSurvey).filter(
            SatisfactionSurvey.patient_id == pid))
    ordonnances = db.query(Prescription).filter(
        Prescription.patient_id == pid).all()
    lignes = 0
    for ordonnance in ordonnances:
        sous = _supprimer_ordonnance_cascade(db, ordonnance.id)
        lignes += sous.get("lignes_ordonnance", 0)
    compteurs["lignes_ordonnance"] = lignes
    compteurs["ordonnances"] = len(ordonnances)
    compteurs["vaccins"] = _compter_supprimer(
        db, db.query(Vaccination).filter(Vaccination.patient_id == pid))
    compteurs["consentements"] = _compter_supprimer(
        db, db.query(Consent).filter(Consent.patient_id == pid))
    compteurs["certificats"] = _compter_supprimer(
        db, db.query(Certificate).filter(Certificate.patient_id == pid))
    compteurs["analyses"] = _compter_supprimer(
        db, db.query(LabRequest).filter(LabRequest.patient_id == pid))
    compteurs["soins"] = _compter_supprimer(
        db, db.query(NursingCare).filter(NursingCare.patient_id == pid))
    compteurs["hospitalisations"] = _compter_supprimer(
        db, db.query(Admission).filter(Admission.patient_id == pid))
    factures = db.query(Invoice).filter(Invoice.patient_id == pid).all()
    paiements = 0
    lignes_facture = 0
    for facture in factures:
        sous = _supprimer_facture_cascade(db, facture.id)
        paiements += sous.get("paiements", 0)
        lignes_facture += sous.get("lignes_facture", 0)
    compteurs["paiements"] = paiements
    compteurs["lignes_facture"] = lignes_facture
    compteurs["factures"] = len(factures)
    compteurs["consultations"] = _compter_supprimer(
        db, db.query(Consultation).filter(Consultation.patient_id == pid))
    compteurs["rendez_vous"] = _compter_supprimer(
        db, db.query(Appointment).filter(Appointment.patient_id == pid))
    compteurs["recurrents"] = _compter_supprimer(
        db, db.query(RecurringAppointment).filter(
            RecurringAppointment.patient_id == pid))
    compteurs["liste_attente"] = _compter_supprimer(
        db, db.query(WaitingListEntry).filter(
            WaitingListEntry.patient_id == pid))
    compteurs["abonnements"] = _compter_supprimer(
        db, db.query(Subscription).filter(Subscription.patient_id == pid))
    titre = f"{patient.first_name} {patient.last_name} ({patient.code})"
    db.delete(patient)
    details = {"patient": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "patient.supprimer", "patient", pid, details)
    db.commit()
    return details


# ------------------------------------------------------------------ Consultations
def _apercu_consultation(db: Session, consultation: Consultation) -> Apercu:
    apercu: Apercu = [(
        "Consultation", 1,
        f"{consultation.motif} — {consultation.patient.first_name} "
        f"{consultation.patient.last_name} "
        f"({consultation.created_at.strftime('%d/%m/%Y %H:%M')})")]
    groupes = [
        ("Ordonnances", db.query(Prescription).filter(
            Prescription.consultation_id == consultation.id).count()),
        ("Factures", db.query(Invoice).filter(
            Invoice.consultation_id == consultation.id).count()),
        ("Certificats", db.query(Certificate).filter(
            Certificate.consultation_id == consultation.id).count()),
        ("Consentements", db.query(Consent).filter(
            Consent.consultation_id == consultation.id).count()),
        ("Analyses", db.query(LabRequest).filter(
            LabRequest.consultation_id == consultation.id).count()),
    ]
    singuliers = {"Ordonnances": "ordonnance", "Factures": "facture",
                  "Certificats": "certificat", "Consentements": "consentement",
                  "Analyses": "analyse"}
    for label, nombre in groupes:
        if nombre:
            apercu.append((label, nombre, _n(nombre, singuliers[label])))
    return apercu


def _supprimer_consultation(db: Session, consultation: Consultation,
                            user: User) -> dict:
    cid = consultation.id
    titre = (f"{consultation.motif} — {consultation.patient.first_name} "
             f"{consultation.patient.last_name} ({consultation.patient.code})")
    compteurs = _supprimer_consultation_cascade(db, cid)
    details = {"consultation": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "consultation.supprimer", "consultation", cid,
               details)
    db.commit()
    return details


# ------------------------------------------------------------------ Ordonnances
def _apercu_ordonnance(db: Session, ordonnance: Prescription) -> Apercu:
    lignes = db.query(PrescriptionLine).filter(
        PrescriptionLine.prescription_id == ordonnance.id).count()
    apercu: Apercu = [(
        "Ordonnance", 1,
        f"{ordonnance.number or 'sans numéro'} — "
        f"{ordonnance.patient.first_name} {ordonnance.patient.last_name}")]
    if lignes:
        apercu.append(("Lignes d'ordonnance", lignes,
                       _n(lignes, "ligne de médicament")))
    return apercu


def _supprimer_ordonnance(db: Session, ordonnance: Prescription,
                          user: User) -> dict:
    oid = ordonnance.id
    titre = (f"{ordonnance.number or 'sans numéro'} — "
             f"{ordonnance.patient.first_name} "
             f"{ordonnance.patient.last_name} ({ordonnance.patient.code})")
    compteurs = _supprimer_ordonnance_cascade(db, oid)
    details = {"ordonnance": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "prescription.supprimer", "prescription", oid,
               details)
    db.commit()
    return details


# ------------------------------------------------------------------ Rendez-vous
def _apercu_rendez_vous(db: Session, rdv: Appointment) -> Apercu:
    consultations = db.query(Consultation).filter(
        Consultation.appointment_id == rdv.id).count()
    apercu: Apercu = [(
        "Rendez-vous", 1,
        f"{rdv.patient.first_name} {rdv.patient.last_name} — "
        f"{rdv.start_at.strftime('%d/%m/%Y %H:%M')} "
        f"({rdv.practitioner_display})")]
    if consultations:
        fait = "faite" if consultations == 1 else "faites"
        apercu.append(("Consultations", consultations,
                       f"{_n(consultations, 'consultation')} {fait} depuis "
                       "ce rendez-vous (avec leurs ordonnances et "
                       "factures)"))
    return apercu


def _supprimer_rendez_vous(db: Session, rdv: Appointment, user: User) -> dict:
    rid = rdv.id
    titre = (f"{rdv.patient.first_name} {rdv.patient.last_name} — "
             f"{rdv.start_at.strftime('%d/%m/%Y %H:%M')}")
    compteurs: dict[str, int] = {}
    consultations = db.query(Consultation).filter(
        Consultation.appointment_id == rid).all()
    for consultation in consultations:
        _fusionner(compteurs, _supprimer_consultation_cascade(
            db, consultation.id))
    compteurs["consultations"] = len(consultations)
    db.delete(rdv)
    details = {"rendez_vous": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "appointment.supprimer", "appointment", rid,
               details)
    db.commit()
    return details


# ------------------------------------------------------------------ Factures
def _apercu_facture(db: Session, facture: Invoice) -> Apercu:
    paiements = db.query(Payment).filter(
        Payment.invoice_id == facture.id).all()
    lignes = db.query(InvoiceLine).filter(
        InvoiceLine.invoice_id == facture.id).count()
    avoirs = db.query(Invoice).filter(
        Invoice.credit_note_of_id == facture.id).count()
    total_paye = sum(p.amount for p in paiements)
    apercu: Apercu = [(
        "Facture", 1,
        f"{facture.number} — {facture.patient.first_name} "
        f"{facture.patient.last_name} — {facture.total} FCFA "
        f"({facture.status}, payé {total_paye} FCFA)")]
    if lignes:
        apercu.append(("Lignes de facture", lignes, _n(lignes, "ligne")))
    if paiements:
        apercu.append(("Paiements", len(paiements),
                       f"{_n(len(paiements), 'paiement')} — "
                       f"{total_paye} FCFA"))
    if avoirs:
        cree = "créé" if avoirs == 1 else "créés"
        apercu.append(("Avoirs liés", avoirs,
                       f"{_n(avoirs, 'avoir')} {cree} sur cette facture"))
    return apercu


def _supprimer_facture(db: Session, facture: Invoice, user: User) -> dict:
    fid = facture.id
    titre = (f"{facture.number} — {facture.patient.first_name} "
             f"{facture.patient.last_name} — {facture.total} FCFA "
             f"({facture.status})")
    compteurs = _supprimer_facture_cascade(db, fid)
    details = {"facture": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "invoice.supprimer", "invoice", fid, details)
    db.commit()
    return details


# ------------------------------------------------------------------ Médicaments
def _apercu_medicament(db: Session, medicament: Medication) -> Apercu:
    lots = db.query(MedicationLot).filter(
        MedicationLot.medication_id == medicament.id).count()
    mouvements = db.query(StockMovement).filter(
        StockMovement.medication_id == medicament.id).count()
    lignes_ord = db.query(PrescriptionLine).filter(
        PrescriptionLine.medication_id == medicament.id).count()
    lignes_cmd = db.query(SupplierOrderLine).filter(
        SupplierOrderLine.medication_id == medicament.id).count()
    apercu: Apercu = [(
        "Médicament", 1,
        f"{medicament.name} — stock {medicament.quantity}, "
        f"{medicament.price} FCFA")]
    if lots:
        apercu.append(("Lots", lots, _n(lots, "lot")))
    if mouvements:
        apercu.append(("Mouvements de stock", mouvements,
                       f"{_n(mouvements, 'mouvement')} "
                       "(entrées / sorties)"))
    if lignes_ord:
        apercu.append(("Lignes d'ordonnance", lignes_ord,
                       "lien retiré (le nom du médicament reste écrit "
                       "sur l'ordonnance)"))
    if lignes_cmd:
        apercu.append(("Lignes de commande", lignes_cmd,
                       "lien retiré (la désignation reste écrite sur la "
                       "commande)"))
    return apercu


def _supprimer_medicament(db: Session, medicament: Medication,
                          user: User) -> dict:
    mid = medicament.id
    titre = f"{medicament.name} — stock {medicament.quantity}"
    compteurs: dict[str, int] = {}
    compteurs["lots"] = _compter_supprimer(
        db, db.query(MedicationLot).filter(
            MedicationLot.medication_id == mid))
    compteurs["mouvements"] = _compter_supprimer(
        db, db.query(StockMovement).filter(
            StockMovement.medication_id == mid))
    lignes_ord = db.query(PrescriptionLine).filter(
        PrescriptionLine.medication_id == mid).update(
            {"medication_id": None}, synchronize_session=False)
    lignes_cmd = db.query(SupplierOrderLine).filter(
        SupplierOrderLine.medication_id == mid).update(
            {"medication_id": None}, synchronize_session=False)
    compteurs["liens_ordonnance_retires"] = lignes_ord
    compteurs["liens_commande_retires"] = lignes_cmd
    db.delete(medicament)
    details = {"medicament": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "medication.supprimer", "medication", mid, details)
    db.commit()
    return details


def _apercu_lot(db: Session, lot: MedicationLot) -> Apercu:
    return [("Lot", 1,
             f"{lot.medication.name} — lot {lot.batch or 'sans numéro'} — "
             f"quantité {lot.quantity}"
             + (f" — périme le {lot.expiry_date.strftime('%d/%m/%Y')}"
                if lot.expiry_date else ""))]


def _supprimer_lot(db: Session, lot: MedicationLot, user: User) -> dict:
    lid = lot.id
    titre = (f"{lot.medication.name} — lot {lot.batch or 'sans numéro'} — "
             f"quantité {lot.quantity}")
    db.delete(lot)
    details = {"lot": titre}
    log_action(db, user, "medication_lot.supprimer", "medication_lot", lid,
               details)
    db.commit()
    return details


def _supprimer_donnees_compte(db: Session, uid: int) -> dict:
    """Supprime les données liées à un compte utilisateur (horaires,
    tâches, congés, recherches) et détache ses lignes de journal et
    ses « créé par » (affichés « — »). Renvoie les compteurs.

    Utilisé quand on supprime vraiment un médecin ou un infirmier :
    le journal n'est jamais effacé, ses lignes perdent juste leur
    auteur — comme pour le vidage des données de démo.
    """
    compteurs: dict[str, int] = {}
    compteurs["horaires"] = _compter_supprimer(
        db, db.query(WorkSchedule).filter(WorkSchedule.user_id == uid))
    compteurs["taches"] = _compter_supprimer(
        db, db.query(StaffTask).filter(StaffTask.assigned_to_id == uid))
    compteurs["conges_employe"] = _compter_supprimer(
        db, db.query(StaffLeave).filter(StaffLeave.user_id == uid))
    compteurs["recherches"] = _compter_supprimer(
        db, db.query(RecentSearch).filter(RecentSearch.user_id == uid))
    db.query(AuditLog).filter(AuditLog.user_id == uid).update(
        {"user_id": None}, synchronize_session=False)
    for table in Base.metadata.tables.values():
        if "created_by" in table.c:
            db.execute(table.update().where(
                table.c.created_by == uid).values(created_by=None))
    return compteurs


# ------------------------------------------------------------------ Médecins
# Statuts d'un rendez-vous encore à venir (à annuler si le médecin part).
_RDV_A_VENIR = ("planifie", "confirme", "en_cours")


def _rdv_a_venir(db: Session, praticien_id: int):
    """Rendez-vous à venir du médecin (à annuler s'il part)."""
    return db.query(Appointment).filter(
        Appointment.practitioner_id == praticien_id,
        Appointment.start_at >= datetime.now(),
        Appointment.status.in_(_RDV_A_VENIR),
    )


def _apercu_medecin(db: Session, praticien: Practitioner) -> Apercu:
    """Ce qui sera supprimé avec le médecin — et ce qui RESTE.

    Le médecin et son compte sont supprimés vraiment. Ses
    consultations, ordonnances, avis et rendez-vous passés restent
    dans les dossiers des patients (son nom est gardé en texte) ;
    ses rendez-vous à venir sont annulés.
    """
    pid = praticien.id
    nom = praticien.user.full_name
    rdv_total = db.query(Appointment).filter(
        Appointment.practitioner_id == pid).count()
    rdv_venir = _rdv_a_venir(db, pid).count()
    apercu: Apercu = [(
        "Médecin", 1, f"{nom} ({praticien.speciality})"),
        ("Compte utilisateur", 1,
         f"{praticien.user.username} — le compte est supprimé avec "
         "le médecin"),
    ]
    groupes = [
        ("Consultations", "consultation", db.query(Consultation).filter(
            Consultation.practitioner_id == pid).count(),
         "elles restent dans le dossier des patients (nom du médecin "
         "gardé)"),
        ("Ordonnances", "ordonnance", db.query(Prescription).filter(
            Prescription.practitioner_id == pid).count(),
         "elles restent dans le dossier des patients (nom du médecin "
         "gardé)"),
        ("Avis de satisfaction", "avis", db.query(SatisfactionSurvey).filter(
            SatisfactionSurvey.practitioner_id == pid).count(),
         "ils restent dans le tableau qualité (nom du médecin gardé)"),
        ("Rendez-vous à venir", "rendez-vous", rdv_venir,
         "annulés — le patient devra être reprogrammé chez un autre "
         "médecin"),
        ("Rendez-vous passés", "rendez-vous", rdv_total - rdv_venir,
         "ils restent dans l'agenda (nom du médecin gardé)"),
        ("Modèles d'ordonnance", "modèle", db.query(
            PrescriptionTemplate).filter(
                PrescriptionTemplate.practitioner_id == pid).count(),
         "supprimés avec le médecin"),
        ("Congés", "congé", db.query(PractitionerLeave).filter(
            PractitionerLeave.practitioner_id == pid).count(),
         "supprimés avec le médecin"),
        ("Suivis récurrents", "suivi récurrent", db.query(
            RecurringAppointment).filter(
                RecurringAppointment.practitioner_id == pid).count(),
         "supprimés avec le médecin"),
        ("Liste d'attente", "inscription", db.query(WaitingListEntry).filter(
            WaitingListEntry.practitioner_id == pid).count(),
         "supprimée avec le médecin"),
    ]
    for label, singulier, nombre, suite in groupes:
        if nombre:
            apercu.append((label, nombre, f"{_n(nombre, singulier)} — {suite}"))
    uid = praticien.user_id
    horaires = db.query(WorkSchedule).filter(
        WorkSchedule.user_id == uid).count()
    taches = db.query(StaffTask).filter(
        StaffTask.assigned_to_id == uid).count()
    conges = db.query(StaffLeave).filter(
        StaffLeave.user_id == uid).count()
    if horaires or taches or conges:
        details = []
        if horaires:
            details.append(_n(horaires, "horaire"))
        if taches:
            details.append(_n(taches, "tâche"))
        if conges:
            details.append(_n(conges, "congé"))
        apercu.append(("Données du compte", horaires + taches + conges,
                       ", ".join(details) + " — supprimés avec le compte"))
    return apercu


def _detacher_medecin(db: Session, table, praticien_id: int,
                      nom: str) -> int:
    """Détache les lignes d'une table du médecin : practitioner_id à
    NULL, nom du médecin gardé en texte. Renvoie le nombre de lignes."""
    lignes = db.query(table).filter(
        table.practitioner_id == praticien_id).update(
            {"practitioner_id": None, "practitioner_name": nom},
            synchronize_session=False)
    return lignes


def _supprimer_medecin(db: Session, praticien: Practitioner,
                       user: User) -> dict:
    """Supprime VRAIMENT le médecin : praticien + compte.

    L'historique médical reste : consultations, ordonnances, avis et
    rendez-vous passés gardent le nom du médecin en texte ; les
    rendez-vous à venir sont annulés (supprimés). Les lignes de
    journal écrites par le médecin perdent leur auteur (affiché « — »)
    au lieu de bloquer la suppression — comme pour le vidage des
    données de démo.
    """
    pid = praticien.id
    uid = praticien.user_id
    nom = praticien.user.full_name
    titre = f"{nom} ({praticien.speciality})"
    compteurs: dict[str, int] = {}

    # 1. Historique gardé, détaché du praticien (nom gardé en texte).
    compteurs["consultations_gardees"] = _detacher_medecin(
        db, Consultation, pid, nom)
    compteurs["ordonnances_gardees"] = _detacher_medecin(
        db, Prescription, pid, nom)
    compteurs["avis_gardes"] = _detacher_medecin(
        db, SatisfactionSurvey, pid, nom)
    compteurs["consentements_gardes"] = _detacher_medecin(
        db, Consent, pid, nom)
    compteurs["rendez_vous_passes_gardes"] = db.query(Appointment).filter(
        Appointment.practitioner_id == pid,
        ~Appointment.id.in_(
            db.query(Appointment.id).filter(
                Appointment.practitioner_id == pid,
                Appointment.start_at >= datetime.now(),
                Appointment.status.in_(_RDV_A_VENIR))),
    ).update({"practitioner_id": None, "practitioner_name": nom},
             synchronize_session=False)

    # 2. Rendez-vous à venir : annulés (supprimés). Les consultations
    # déjà faites depuis l'un d'eux gardent leur consultation mais
    # perdent le lien vers le rendez-vous annulé.
    rdv_venir = _rdv_a_venir(db, pid).all()
    for rdv in rdv_venir:
        db.query(Consultation).filter(
            Consultation.appointment_id == rdv.id).update(
                {"appointment_id": None}, synchronize_session=False)
        db.delete(rdv)
    compteurs["rendez_vous_annules"] = len(rdv_venir)

    # 3. Ce qui part avec le médecin.
    compteurs["modeles"] = _compter_supprimer(
        db, db.query(PrescriptionTemplate).filter(
            PrescriptionTemplate.practitioner_id == pid))
    compteurs["conges_praticien"] = _compter_supprimer(
        db, db.query(PractitionerLeave).filter(
            PractitionerLeave.practitioner_id == pid))
    compteurs["recurrents"] = _compter_supprimer(
        db, db.query(RecurringAppointment).filter(
            RecurringAppointment.practitioner_id == pid))
    compteurs["liste_attente"] = _compter_supprimer(
        db, db.query(WaitingListEntry).filter(
            WaitingListEntry.practitioner_id == pid))
    _fusionner(compteurs, _supprimer_donnees_compte(db, uid))

    # 4. Praticien puis compte.
    db.delete(praticien)
    compte = db.get(User, uid)
    if compte is not None:
        db.delete(compte)
    details = {"medecin": titre, "compte": praticien.user.username}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "medecin.supprimer", "practitioner", pid, details)
    db.commit()
    return details


# ------------------------------------------------------------------ Infirmiers
def _apercu_infirmier(db: Session, infirmier: User) -> Apercu:
    """Ce qui sera supprimé avec l'infirmier — et ce qui RESTE.

    L'infirmier et son compte sont supprimés vraiment. Ses soins
    déjà faits restent dans les dossiers des patients (son nom est
    gardé en texte sur chaque soin).
    """
    if infirmier.role != "infirmier":
        raise ValueError("Seul un infirmier peut être supprimé ici.")
    uid = infirmier.id
    soins = db.query(NursingCare).filter(
        or_(NursingCare.nurse == infirmier.full_name,
            NursingCare.created_by == uid)).count()
    apercu: Apercu = [(
        "Infirmier", 1,
        f"{infirmier.full_name} ({infirmier.username})"),
    ]
    if soins:
        apercu.append(("Soins infirmiers", soins,
                       f"{_n(soins, 'soin')} — ils restent dans le "
                       "dossier des patients (nom de l'infirmier gardé "
                       "en texte)"))
    horaires = db.query(WorkSchedule).filter(
        WorkSchedule.user_id == uid).count()
    taches = db.query(StaffTask).filter(
        StaffTask.assigned_to_id == uid).count()
    conges = db.query(StaffLeave).filter(
        StaffLeave.user_id == uid).count()
    if horaires or taches or conges:
        details = []
        if horaires:
            details.append(_n(horaires, "horaire"))
        if taches:
            details.append(_n(taches, "tâche"))
        if conges:
            details.append(_n(conges, "congé"))
        apercu.append(("Données du compte", horaires + taches + conges,
                       ", ".join(details) + " — supprimés avec le compte"))
    return apercu


def _supprimer_infirmier(db: Session, infirmier: User, user: User) -> dict:
    """Supprime VRAIMENT l'infirmier : compte supprimé.

    Ses soins déjà faits restent dans les dossiers des patients (le
    nom de l'infirmier est gardé en texte sur chaque soin). On ne
    peut pas supprimer son propre compte ni un compte d'un autre
    rôle par cette route.
    """
    if infirmier.role != "infirmier":
        raise ValueError("Seul un infirmier peut être supprimé ici.")
    if infirmier.id == user.id:
        raise ValueError("Vous ne pouvez pas supprimer votre propre compte.")
    uid = infirmier.id
    titre = f"{infirmier.full_name} ({infirmier.username})"
    compteurs: dict[str, int] = {}
    compteurs["soins_gardes"] = db.query(NursingCare).filter(
        or_(NursingCare.nurse == infirmier.full_name,
            NursingCare.created_by == uid)).count()
    _fusionner(compteurs, _supprimer_donnees_compte(db, uid))
    db.delete(infirmier)
    details = {"infirmier": titre}
    details.update({k: v for k, v in compteurs.items() if v})
    log_action(db, user, "infirmier.supprimer", "user", uid, details)
    db.commit()
    return details


# ------------------------------------------------------------------ Actes et assurances
def _apercu_acte(db: Session, acte) -> Apercu:
    tarifs = db.query(InsuranceRate).filter(
        InsuranceRate.acte_id == acte.id).count()
    apercu: Apercu = [("Acte", 1, f"{acte.label} — {acte.price} FCFA")]
    if tarifs:
        apercu.append(("Tarifs conventionnés", tarifs,
                       f"{_n(tarifs, 'tarif')} d'assurance "
                       f"{'supprimé' if tarifs == 1 else 'supprimés'} "
                       "avec l'acte"))
    apercu.append(("Suppression définitive", 1,
                   "l'acte sera effacé de la base, avec ses tarifs — "
                   "il ne restera nulle part"))
    return apercu


def _supprimer_acte(db: Session, acte, user: User) -> dict:
    """Supprime DÉFINITIVEMENT un acte (ligne effacée) avec ses tarifs
    conventionnés (v1.0.6, règle finale : « Supprimer » ne désactive
    jamais). Pour garder un acte sans le supprimer, on l'ARCHIVE
    (bouton « Archiver », il va dans les Archives, restaurable)."""
    aid = acte.id
    titre = f"{acte.label} — {acte.price} FCFA"
    tarifs = _compter_supprimer(
        db, db.query(InsuranceRate).filter(InsuranceRate.acte_id == aid))
    db.delete(acte)
    details = {"acte": titre, "tarifs_conventionnes": tarifs}
    log_action(db, user, "acte.supprimer", "acte", aid, details)
    db.commit()
    return details


def vider_archives(db: Session, user: User) -> dict:
    """Vide TOUTES les archives d'un coup (réinitialisation des archives).

    Patients archivés : suppression en cascade, comme une suppression
    individuelle (chaque patient est journalisé « patient.supprimer »).
    Actes archivés : suppression définitive (chaque acte est journalisé
    « acte.supprimer »). Une ligne de synthèse « archives.vider »
    trace l'opération dans le journal.
    """
    patients = (db.query(Patient).filter(Patient.archived.is_(True))
                .order_by(Patient.id).all())
    actes = (db.query(Acte).filter(Acte.archived.is_(True))
             .order_by(Acte.id).all())
    for patient in patients:
        _supprimer_patient(db, patient, user)
    for acte in actes:
        _supprimer_acte(db, acte, user)
    details = {"patients": len(patients), "actes": len(actes)}
    log_action(db, user, "archives.vider", "archive", None, details)
    db.commit()
    return details


def _apercu_assurance(db: Session, assurance: Insurance) -> Apercu:
    tarifs = db.query(InsuranceRate).filter(
        InsuranceRate.insurance_id == assurance.id).count()
    apercu: Apercu = [("Assurance", 1, assurance.name)]
    if tarifs:
        apercu.append(("Tarifs conventionnés", tarifs,
                       f"{_n(tarifs, 'tarif')} d'acte "
                       f"{'supprimé' if tarifs == 1 else 'supprimés'} avec "
                       "l'assurance"))
    return apercu


def _supprimer_assurance(db: Session, assurance: Insurance,
                         user: User) -> dict:
    aid = assurance.id
    tarifs = _compter_supprimer(
        db, db.query(InsuranceRate).filter(
            InsuranceRate.insurance_id == aid))
    titre = assurance.name
    db.delete(assurance)
    details = {"assurance": titre, "tarifs_conventionnes": tarifs}
    log_action(db, user, "insurance.supprimer", "insurance", aid, details)
    db.commit()
    return details


# ------------------------------------------------------------------ Forfaits et abonnements
def _apercu_forfait(db: Session, forfait: Package) -> Apercu:
    abonnements = db.query(Subscription).filter(
        Subscription.package_id == forfait.id).count()
    apercu: Apercu = [(
        "Forfait", 1,
        f"{forfait.name} — {forfait.price} FCFA, "
        f"{_n(forfait.consultations_included, 'consultation')}")]
    if abonnements:
        apercu.append(("Abonnements", abonnements,
                       f"{_n(abonnements, 'abonnement')} à ce forfait"))
    return apercu


def _supprimer_forfait(db: Session, forfait: Package, user: User) -> dict:
    fid = forfait.id
    titre = f"{forfait.name} — {forfait.price} FCFA"
    abonnements = db.query(Subscription).filter(
        Subscription.package_id == fid).all()
    for abonnement in abonnements:
        db.query(Consultation).filter(
            Consultation.subscription_id == abonnement.id).update(
                {"subscription_id": None, "covered_by_package": False},
                synchronize_session=False)
        db.delete(abonnement)
    db.delete(forfait)
    details = {"forfait": titre, "abonnements": len(abonnements)}
    log_action(db, user, "package.supprimer", "package", fid, details)
    db.commit()
    return details


def _apercu_abonnement(db: Session, abonnement: Subscription) -> Apercu:
    consultations = db.query(Consultation).filter(
        Consultation.subscription_id == abonnement.id).count()
    apercu: Apercu = [(
        "Abonnement", 1,
        f"{abonnement.patient.first_name} {abonnement.patient.last_name} — "
        f"{abonnement.package.name} — {abonnement.consultations_used} / "
        f"{abonnement.package.consultations_included} consultations")]
    if consultations:
        apercu.append(("Consultations couvertes", consultations,
                       "elles restent, mais ne sont plus prises en charge "
                       "par le forfait"))
    return apercu


def _supprimer_abonnement(db: Session, abonnement: Subscription,
                          user: User) -> dict:
    sid = abonnement.id
    titre = (f"{abonnement.patient.first_name} "
             f"{abonnement.patient.last_name} — {abonnement.package.name}")
    consultations = db.query(Consultation).filter(
        Consultation.subscription_id == sid).update(
            {"subscription_id": None, "covered_by_package": False},
            synchronize_session=False)
    db.delete(abonnement)
    details = {"abonnement": titre,
               "consultations_devenues_payantes": consultations}
    log_action(db, user, "subscription.supprimer", "subscription", sid,
               details)
    db.commit()
    return details


# ------------------------------------------------------------------ Fournisseurs et commandes
def _apercu_fournisseur(db: Session, fournisseur: Supplier) -> Apercu:
    commandes = db.query(SupplierOrder).filter(
        SupplierOrder.supplier_id == fournisseur.id).all()
    livrees = sum(1 for c in commandes if c.status == "livree")
    apercu: Apercu = [("Fournisseur", 1, fournisseur.name)]
    if commandes:
        detail = _n(len(commandes), "commande")
        if livrees:
            livree = "livrée" if livrees == 1 else "livrées"
            detail += (f" dont {_n(livrees, 'commande')} déjà {livree} — "
                       "le stock reçu reste, seule la trace de la "
                       "commande est supprimée")
        apercu.append(("Commandes", len(commandes), detail))
    return apercu


def _supprimer_fournisseur(db: Session, fournisseur: Supplier,
                           user: User) -> dict:
    sid = fournisseur.id
    titre = fournisseur.name
    commandes = db.query(SupplierOrder).filter(
        SupplierOrder.supplier_id == sid).all()
    lignes = 0
    for commande in commandes:
        lignes += _compter_supprimer(
            db, db.query(SupplierOrderLine).filter(
                SupplierOrderLine.order_id == commande.id))
        db.delete(commande)
    db.delete(fournisseur)
    details = {"fournisseur": titre, "commandes": len(commandes),
               "lignes_commande": lignes}
    log_action(db, user, "supplier.supprimer", "supplier", sid, details)
    db.commit()
    return details


def _apercu_commande(db: Session, commande: SupplierOrder) -> Apercu:
    lignes = db.query(SupplierOrderLine).filter(
        SupplierOrderLine.order_id == commande.id).count()
    apercu: Apercu = [(
        "Commande", 1,
        f"{commande.supplier.name} — {commande.total} FCFA "
        f"({commande.status})"
        + (" — commande déjà livrée : le stock reçu reste, seule la "
           "trace de la commande est supprimée"
           if commande.status == "livree" else ""))]
    if lignes:
        apercu.append(("Lignes de commande", lignes, _n(lignes, "ligne")))
    return apercu


def _supprimer_commande(db: Session, commande: SupplierOrder,
                        user: User) -> dict:
    cid = commande.id
    titre = (f"{commande.supplier.name} — {commande.total} FCFA "
             f"({commande.status})")
    lignes = _compter_supprimer(
        db, db.query(SupplierOrderLine).filter(
            SupplierOrderLine.order_id == cid))
    db.delete(commande)
    details = {"commande": titre, "lignes_commande": lignes}
    log_action(db, user, "supplier_order.supprimer", "supplier_order", cid,
               details)
    db.commit()
    return details


# ------------------------------------------------------------------ Éléments simples (une seule ligne)
def _simple_apercu(label: str):
    """Fabrique un aperçu « une seule ligne » pour les éléments simples."""
    def _fn(db: Session, obj) -> Apercu:
        return [(label, 1, _titre_simple(obj))]
    return _fn


def _titre_simple(obj) -> str:
    """Libellé court d'un élément simple (défaut : son id)."""
    if isinstance(obj, Certificate):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.cert_type} ({obj.created_at.strftime('%d/%m/%Y')})")
    if isinstance(obj, Consent):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.act_type} ({obj.signed_at.strftime('%d/%m/%Y')})")
    if isinstance(obj, Admission):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"chambre {obj.room}, lit {obj.bed} ({obj.status})")
    if isinstance(obj, NursingCare):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.care_type} du "
                f"{obj.scheduled_date.strftime('%d/%m/%Y')}")
    if isinstance(obj, LabRequest):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.test_name} ({obj.status})")
    if isinstance(obj, WaitingListEntry):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"chez {obj.practitioner.user.full_name}")
    if isinstance(obj, Vaccination):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.vaccine}")
    if isinstance(obj, StaffTask):
        return f"{obj.title} — {obj.assigned_to.full_name}"
    if isinstance(obj, StaffLeave):
        return (f"{obj.user.full_name} — du "
                f"{obj.start_date.strftime('%d/%m/%Y')} au "
                f"{obj.end_date.strftime('%d/%m/%Y')}")
    if isinstance(obj, PractitionerLeave):
        return (f"{obj.practitioner.user.full_name} — du "
                f"{obj.start_date.strftime('%d/%m/%Y')} au "
                f"{obj.end_date.strftime('%d/%m/%Y')}")
    if isinstance(obj, Expense):
        return (f"{obj.label} — {obj.amount} FCFA "
                f"({obj.date.strftime('%d/%m/%Y')})")
    if isinstance(obj, SatisfactionSurvey):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.rating} / 5")
    if isinstance(obj, RecurringAppointment):
        return (f"{obj.patient.first_name} {obj.patient.last_name} — "
                f"{obj.reason or 'suivi'} tous les {obj.frequency_days} jours")
    if isinstance(obj, CashClosing):
        return (f"Clôture du {obj.closing_date.strftime('%d/%m/%Y')} — "
                f"{obj.total} FCFA ({obj.payments_count} paiements)")
    if isinstance(obj, PrescriptionTemplate):
        return (f"Modèle « {obj.name} » — "
                f"{obj.practitioner.user.full_name}")
    if isinstance(obj, DrugInteraction):
        return f"{obj.medication_a} + {obj.medication_b}"
    if isinstance(obj, WorkSchedule):
        from app.models import WEEKDAY_NAMES
        jour = WEEKDAY_NAMES.get(obj.weekday, f"jour {obj.weekday}")
        if obj.is_off:
            return f"{jour} — repos ({obj.user.full_name})"
        return (f"{jour} {obj.start_time or ''}–{obj.end_time or ''} "
                f"({obj.user.full_name})")
    return f"#{obj.id}"


def _supprimer_simple(action: str, entity_type: str, cle_titre: str):
    """Fabrique une suppression simple (une ligne, journalisée)."""
    def _fn(db: Session, obj, user: User) -> dict:
        oid = obj.id
        titre = _titre_simple(obj)
        db.delete(obj)
        details = {cle_titre: titre}
        log_action(db, user, action, entity_type, oid, details)
        db.commit()
        return details
    return _fn


# ------------------------------------------------------------------ Registre
@dataclass
class Kind:
    """Un type d'élément supprimable : comment l'afficher et le supprimer."""

    key: str
    label: str
    model: type
    action: str
    entity_type: str
    redirect: str
    titre: Callable[[object], str] = lambda obj: _titre_simple(obj)
    apercu: Callable[[Session, object], Apercu] = lambda db, obj: []
    supprimer: Callable[[Session, object, User], dict] = (
        lambda db, obj, user: {})
    note: str | None = None


def _titre_patient(patient: Patient) -> str:
    return f"{patient.first_name} {patient.last_name} ({patient.code})"


def _titre_consultation(consultation: Consultation) -> str:
    return (f"{consultation.motif} — {consultation.patient.first_name} "
            f"{consultation.patient.last_name}")


def _titre_ordonnance(ordonnance: Prescription) -> str:
    return (f"{ordonnance.number or 'sans numéro'} — "
            f"{ordonnance.patient.first_name} "
            f"{ordonnance.patient.last_name}")


def _titre_rendez_vous(rdv: Appointment) -> str:
    return (f"{rdv.patient.first_name} {rdv.patient.last_name} — "
            f"{rdv.start_at.strftime('%d/%m/%Y %H:%M')}")


def _titre_facture(facture: Invoice) -> str:
    return (f"{facture.number} — {facture.patient.first_name} "
            f"{facture.patient.last_name} — {facture.total} FCFA")


def _titre_medicament(medicament: Medication) -> str:
    return f"{medicament.name} — stock {medicament.quantity}"


def _titre_medecin(praticien: Practitioner) -> str:
    return f"{praticien.user.full_name} ({praticien.speciality})"


REGISTRY: dict[str, Kind] = {
    "patient": Kind(
        key="patient", label="Patient", model=Patient,
        action="patient.supprimer", entity_type="patient",
        redirect="/patients", titre=_titre_patient,
        apercu=_apercu_patient, supprimer=_supprimer_patient),
    "consultation": Kind(
        key="consultation", label="Consultation", model=Consultation,
        action="consultation.supprimer", entity_type="consultation",
        redirect="/consultations", titre=_titre_consultation,
        apercu=_apercu_consultation, supprimer=_supprimer_consultation),
    "ordonnance": Kind(
        key="ordonnance", label="Ordonnance", model=Prescription,
        action="prescription.supprimer", entity_type="prescription",
        redirect="/ordonnances", titre=_titre_ordonnance,
        apercu=_apercu_ordonnance, supprimer=_supprimer_ordonnance),
    "rendez-vous": Kind(
        key="rendez-vous", label="Rendez-vous", model=Appointment,
        action="appointment.supprimer", entity_type="appointment",
        redirect="/agenda", titre=_titre_rendez_vous,
        apercu=_apercu_rendez_vous, supprimer=_supprimer_rendez_vous),
    "facture": Kind(
        key="facture", label="Facture", model=Invoice,
        action="invoice.supprimer", entity_type="invoice",
        redirect="/facturation", titre=_titre_facture,
        apercu=_apercu_facture, supprimer=_supprimer_facture),
    "medicament": Kind(
        key="medicament", label="Médicament", model=Medication,
        action="medication.supprimer", entity_type="medication",
        redirect="/pharmacie", titre=_titre_medicament,
        apercu=_apercu_medicament, supprimer=_supprimer_medicament),
    "lot": Kind(
        key="lot", label="Lot de médicament", model=MedicationLot,
        action="medication_lot.supprimer", entity_type="medication_lot",
        redirect="/pharmacie", apercu=_apercu_lot,
        supprimer=_supprimer_lot),
    "medecin": Kind(
        key="medecin", label="Médecin", model=Practitioner,
        action="medecin.supprimer", entity_type="practitioner",
        redirect="/medecins", titre=_titre_medecin,
        apercu=_apercu_medecin, supprimer=_supprimer_medecin,
        note="Le médecin et son compte sont SUPPRIMÉS vraiment : il "
             "disparaît des listes. Ses consultations, ordonnances, "
             "avis et rendez-vous passés restent dans les dossiers des "
             "patients (son nom est gardé en texte) ; ses rendez-vous "
             "à venir sont annulés — le patient devra être reprogrammé "
             "chez un autre médecin."),
    "infirmier": Kind(
        key="infirmier", label="Infirmier", model=User,
        action="infirmier.supprimer", entity_type="user",
        redirect="/admin", titre=lambda o: f"{o.full_name} ({o.username})",
        apercu=_apercu_infirmier, supprimer=_supprimer_infirmier,
        note="L'infirmier et son compte sont SUPPRIMÉS vraiment : il "
             "disparaît des listes. Ses soins déjà faits restent dans "
             "les dossiers des patients (son nom est gardé en texte "
             "sur chaque soin) ; ses horaires, tâches et congés sont "
             "supprimés avec le compte. On ne peut pas supprimer son "
             "propre compte."),
    "acte": Kind(
        key="acte", label="Acte", model=Acte,
        action="acte.supprimer", entity_type="acte",
        redirect="/actes", apercu=_apercu_acte, supprimer=_supprimer_acte,
        note="L'acte est SUPPRIMÉ définitivement (ligne effacée), avec "
             "ses tarifs conventionnés d'assurance. Pour le garder sans "
             "le supprimer, utilisez le bouton « Archiver » : il va dans "
             "les Archives, d'où on peut le restaurer."),
    "assurance": Kind(
        key="assurance", label="Assurance", model=Insurance,
        action="insurance.supprimer", entity_type="insurance",
        redirect="/actes", apercu=_apercu_assurance,
        supprimer=_supprimer_assurance),
    "forfait": Kind(
        key="forfait", label="Forfait", model=Package,
        action="package.supprimer", entity_type="package",
        redirect="/forfaits", apercu=_apercu_forfait,
        supprimer=_supprimer_forfait),
    "abonnement": Kind(
        key="abonnement", label="Abonnement", model=Subscription,
        action="subscription.supprimer", entity_type="subscription",
        redirect="/forfaits", apercu=_apercu_abonnement,
        supprimer=_supprimer_abonnement),
    "fournisseur": Kind(
        key="fournisseur", label="Fournisseur", model=Supplier,
        action="supplier.supprimer", entity_type="supplier",
        redirect="/fournisseurs", apercu=_apercu_fournisseur,
        supprimer=_supprimer_fournisseur),
    "commande": Kind(
        key="commande", label="Commande fournisseur", model=SupplierOrder,
        action="supplier_order.supprimer", entity_type="supplier_order",
        redirect="/fournisseurs", apercu=_apercu_commande,
        supprimer=_supprimer_commande),
    "certificat": Kind(
        key="certificat", label="Certificat", model=Certificate,
        action="certificate.supprimer", entity_type="certificate",
        redirect="/certificats",
        supprimer=_supprimer_simple("certificate.supprimer", "certificate",
                                    "certificat")),
    "consentement": Kind(
        key="consentement", label="Consentement", model=Consent,
        action="consent.supprimer", entity_type="consent",
        redirect="/consentements",
        supprimer=_supprimer_simple("consent.supprimer", "consent",
                                    "consentement")),
    "hospitalisation": Kind(
        key="hospitalisation", label="Hospitalisation", model=Admission,
        action="admission.supprimer", entity_type="admission",
        redirect="/hospitalisation",
        supprimer=_supprimer_simple("admission.supprimer", "admission",
                                    "hospitalisation")),
    "soin": Kind(
        key="soin", label="Soin infirmier", model=NursingCare,
        action="nursing_care.supprimer", entity_type="nursing_care",
        redirect="/soins",
        supprimer=_supprimer_simple("nursing_care.supprimer", "nursing_care",
                                    "soin")),
    "analyse": Kind(
        key="analyse", label="Analyse", model=LabRequest,
        action="lab.supprimer", entity_type="lab_request",
        redirect="/laboratoire",
        supprimer=_supprimer_simple("lab.supprimer", "lab_request",
                                    "analyse")),
    "attente": Kind(
        key="attente", label="Inscription en liste d'attente",
        model=WaitingListEntry,
        action="waiting.supprimer", entity_type="waiting_list",
        redirect="/liste-attente",
        supprimer=_supprimer_simple("waiting.supprimer", "waiting_list",
                                    "liste_attente")),
    "vaccin": Kind(
        key="vaccin", label="Vaccin", model=Vaccination,
        action="vaccination.supprimer", entity_type="vaccination",
        redirect="/patients",
        supprimer=_supprimer_simple("vaccination.supprimer", "vaccination",
                                    "vaccin")),
    "tache": Kind(
        key="tache", label="Tâche", model=StaffTask,
        action="planning.tache_supprimee", entity_type="staff_task",
        redirect="/planning/taches",
        supprimer=_supprimer_simple("planning.tache_supprimee", "staff_task",
                                    "tache")),
    "conge-praticien": Kind(
        key="conge-praticien", label="Congé de praticien",
        model=PractitionerLeave,
        action="planning.conge_praticien_supprime",
        entity_type="practitioner_leave",
        redirect="/medecins",
        supprimer=_supprimer_simple(
            "planning.conge_praticien_supprime", "practitioner_leave",
            "conge")),
    "charge": Kind(
        key="charge", label="Charge", model=Expense,
        action="expense.supprimer", entity_type="expense",
        redirect="/gerant",
        supprimer=_supprimer_simple("expense.supprimer", "expense",
                                    "charge")),
    "satisfaction": Kind(
        key="satisfaction", label="Avis de satisfaction",
        model=SatisfactionSurvey,
        action="satisfaction.supprimer", entity_type="satisfaction_survey",
        redirect="/qualite",
        supprimer=_supprimer_simple("satisfaction.supprimer",
                                    "satisfaction_survey", "avis")),
    "recurrent": Kind(
        key="recurrent", label="Suivi récurrent",
        model=RecurringAppointment,
        action="recurring.supprimer", entity_type="recurring_appointment",
        redirect="/rendez-vous/recurrents",
        supprimer=_supprimer_simple("recurring.supprimer",
                                    "recurring_appointment", "suivi")),
    "cloture": Kind(
        key="cloture", label="Clôture de caisse", model=CashClosing,
        action="cloture.supprimer", entity_type="cash_closing",
        redirect="/cloture",
        supprimer=_supprimer_simple("cloture.supprimer", "cash_closing",
                                    "cloture")),
    "horaire": Kind(
        key="horaire", label="Horaire", model=WorkSchedule,
        action="planning.horaire_supprime", entity_type="work_schedule",
        redirect="/planning/horaires",
        supprimer=_supprimer_simple("planning.horaire_supprime",
                                    "work_schedule", "horaire")),
    "conge": Kind(
        key="conge", label="Congé / absence", model=StaffLeave,
        action="planning.conge_supprime", entity_type="staff_leave",
        redirect="/planning/conges",
        supprimer=_supprimer_simple("planning.conge_supprime",
                                    "staff_leave", "conge")),
    "modele": Kind(
        key="modele", label="Modèle d'ordonnance",
        model=PrescriptionTemplate,
        action="template.supprimer", entity_type="prescription_template",
        redirect="/ordonnances/modeles",
        supprimer=_supprimer_simple("template.supprimer",
                                    "prescription_template", "modele")),
    "interaction": Kind(
        key="interaction", label="Interaction médicamenteuse",
        model=DrugInteraction,
        action="interaction.delete", entity_type="drug_interaction",
        redirect="/interactions",
        supprimer=_supprimer_simple("interaction.delete",
                                    "drug_interaction", "interaction")),
}

# Les éléments simples utilisent l'aperçu générique (une seule ligne).
_SIMPLE_KEYS = (
    "certificat", "consentement", "hospitalisation", "soin", "analyse",
    "attente", "vaccin", "tache", "conge-praticien", "charge",
    "satisfaction", "recurrent", "cloture", "horaire", "conge",
    "modele", "interaction",
)
for _key in _SIMPLE_KEYS:
    _k = REGISTRY[_key]
    _k.apercu = _simple_apercu(_k.label)


def get_kind(key: str) -> Kind | None:
    """Le type supprimable demandé, ou None si inconnu."""
    return REGISTRY.get(key)


def load_object(db: Session, kind: Kind, obj_id: int):
    """Charge l'élément à supprimer (None s'il n'existe pas)."""
    return db.get(kind.model, obj_id)


# ------------------------------------------------------------------ Vider une partie
@dataclass
class PartieAVider:
    """Une partie qui peut se vider entièrement (« Supprimer tout »).

    kinds : clés du registre, dans l'ordre de suppression (enfants
    d'abord quand un type en supprime un autre en cascade).
    """

    key: str
    label: str
    kinds: list[str]
    redirect: str


PARTIES = {
    "patients": PartieAVider(
        "patients", "Patients", ["patient"], "/patients"),
    "rendez-vous": PartieAVider(
        "rendez-vous", "Rendez-vous", ["rendez-vous"], "/agenda"),
    "salle-attente": PartieAVider(
        "salle-attente", "Salle d'attente", ["attente"], "/salle-attente"),
    "consultations": PartieAVider(
        "consultations", "Consultations", ["consultation"],
        "/consultations"),
    "ordonnances": PartieAVider(
        "ordonnances", "Ordonnances", ["ordonnance"], "/ordonnances"),
    "medecins": PartieAVider(
        "medecins", "Médecins", ["medecin"], "/medecins"),
    "planning": PartieAVider(
        "planning", "Planning",
        ["horaire", "conge", "conge-praticien", "tache"], "/planning"),
    "laboratoire": PartieAVider(
        "laboratoire", "Analyses", ["analyse"], "/laboratoire"),
    "hospitalisation": PartieAVider(
        "hospitalisation", "Hospitalisations", ["hospitalisation"],
        "/hospitalisation"),
    "factures": PartieAVider(
        "factures", "Factures", ["facture"], "/facturation"),
    "caisse": PartieAVider(
        "caisse", "Clôtures de caisse", ["cloture"], "/cloture"),
    "stock": PartieAVider(
        "stock", "Médicaments", ["medicament"], "/pharmacie"),
    "fournisseurs": PartieAVider(
        "fournisseurs", "Fournisseurs", ["fournisseur"], "/fournisseurs"),
    "soins": PartieAVider(
        "soins", "Soins infirmiers", ["soin"], "/soins"),
    "forfaits": PartieAVider(
        "forfaits", "Forfaits", ["forfait"], "/forfaits"),
}


def get_partie(key: str) -> PartieAVider | None:
    """La partie à vider demandée, ou None si inconnue."""
    return PARTIES.get(key)


def apercu_vider_partie(db: Session, partie: PartieAVider) -> Apercu:
    """Ce qui sera supprimé si on vide la partie (par type, avec nombres)."""
    apercu: Apercu = []
    for key in partie.kinds:
        kind = REGISTRY[key]
        nombre = db.query(kind.model).count()
        if nombre:
            apercu.append((kind.label, nombre,
                           f"{_n(nombre, kind.label.lower())} — "
                           "supprimés avec tout ce qui est lié"))
    return apercu


def vider_partie(db: Session, user: User, partie: PartieAVider) -> dict:
    """Vide entièrement une partie (chaque élément est supprimé avec sa
    cascade et sa ligne de journal, comme une suppression individuelle ;
    une ligne de synthèse « partie.vider » trace l'opération)."""
    compteurs: dict[str, int] = {}
    for key in partie.kinds:
        kind = REGISTRY[key]
        objets = db.query(kind.model).order_by(kind.model.id).all()
        for obj in objets:
            kind.supprimer(db, obj, user)
        if objets:
            compteurs[key] = len(objets)
    log_action(db, user, "partie.vider", "partie", None,
               {"partie": partie.label, "supprime": compteurs})
    db.commit()
    return compteurs
