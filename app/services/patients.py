"""Service Patients : création, recherche, dossier, archivage (soft delete)."""
from datetime import datetime, timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Appointment, Consultation, Patient, User
from app.schemas import PatientCreate


def generate_patient_code(db: Session) -> str:
    """Génère le prochain code patient : PAT-000001, PAT-000002…"""
    last = (
        db.query(Patient)
        .order_by(Patient.id.desc())
        .first()
    )
    number = 1
    if last and last.code.startswith("PAT-"):
        try:
            number = int(last.code[4:]) + 1
        except ValueError:
            number = db.query(Patient).count() + 1
    return f"PAT-{number:06d}"


def create_patient(db: Session, data: PatientCreate, user: User) -> Patient:
    """Crée un patient dans une transaction et journalise l'action."""
    patient = Patient(code=generate_patient_code(db), created_by=user.id, **data.model_dump())
    db.add(patient)
    db.flush()
    log_action(db, user, "patient.create", "patient", patient.id, {"code": patient.code})
    db.commit()
    db.refresh(patient)
    return patient


def update_patient(db: Session, patient: Patient, data: PatientCreate,
                   user: User) -> Patient:
    """Modifie un patient (tous les champs du formulaire) et journalise l'action."""
    for field, value in data.model_dump().items():
        setattr(patient, field, value)
    db.flush()
    log_action(db, user, "patient.update", "patient", patient.id,
               {"code": patient.code})
    db.commit()
    db.refresh(patient)
    return patient


def search_patients(db: Session, query: str = "", limit: int = 50) -> list[Patient]:
    """Recherche par nom, code ou téléphone (patients non archivés)."""
    q = db.query(Patient).filter(Patient.archived.is_(False))
    if query:
        like = f"%{query}%"
        q = q.filter(
            or_(
                Patient.last_name.ilike(like),
                Patient.first_name.ilike(like),
                Patient.code.ilike(like),
                Patient.phone.ilike(like),
            )
        )
    return q.order_by(Patient.last_name, Patient.first_name).limit(limit).all()


def get_patient(db: Session, patient_id: int) -> Patient | None:
    """Récupère un patient non archivé par son id."""
    return (
        db.query(Patient)
        .filter(Patient.id == patient_id, Patient.archived.is_(False))
        .first()
    )


def archive_patient(db: Session, patient: Patient, user: User) -> None:
    """Archive un patient (soft delete) — jamais de suppression physique."""
    patient.archived = True
    log_action(db, user, "patient.archive", "patient", patient.id, {"code": patient.code})
    db.commit()


def log_patient_read(db: Session, patient: Patient, user: User) -> None:
    """Journalise la lecture d'un dossier patient (obligatoire)."""
    log_action(db, user, "patient.read", "patient", patient.id, {"code": patient.code})
    db.commit()


def last_visit(db: Session, patient: Patient):
    """Date de la dernière visite (consultation ou rendez-vous), ou None.

    L'inscription ne compte pas comme une visite : un patient inscrit
    mais jamais vu est « perdu de vue », comme dans la démo (le patient
    de la démo sans consultation ni rendez-vous a une dernière visite
    vide et apparaît dans la liste des perdus de vue).
    """
    last = None
    last_consult = (
        db.query(Consultation)
        .filter(Consultation.patient_id == patient.id,
                Consultation.archived.is_(False))
        .order_by(Consultation.created_at.desc())
        .first()
    )
    if last_consult:
        last = last_consult.created_at
    last_appt = (
        db.query(Appointment)
        .filter(Appointment.patient_id == patient.id,
                Appointment.archived.is_(False))
        .order_by(Appointment.start_at.desc())
        .first()
    )
    if last_appt and (last is None or last_appt.start_at > last):
        last = last_appt.start_at
    return last


def lost_patients(db: Session, months: int = 3) -> list[dict]:
    """Patients perdus de vue : aucune visite depuis `months` mois.

    La dernière visite est la plus récente entre consultation et RDV
    (l'inscription ne compte pas). Un patient jamais vu (dernière visite
    vide) est perdu de vue. Triés par ancienneté (les plus éloignés
    d'abord, les jamais vus en tête).
    """
    threshold = datetime_now_minus_months(months)
    result = []
    for patient in db.query(Patient).filter(Patient.archived.is_(False)).all():
        last = last_visit(db, patient)
        if last is None or last < threshold:
            result.append({"patient": patient, "last_visit": last})
    result.sort(key=lambda item: item["last_visit"] or datetime.min)
    return result


def datetime_now_minus_months(months: int) -> datetime:
    """Date du jour moins `months` mois (calendrier approximatif : 30 jours/mois)."""
    return datetime.now() - timedelta(days=30 * months)


def evolution_series(patient: Patient) -> dict:
    """Courbes d'évolution des constantes du patient (par consultation).

    Retourne, pour chaque métrique, la liste des (date, valeur) triées
    par date croissante. Seules les consultations avec la constante
    renseignée apparaissent.
    """
    consultations = sorted(
        (c for c in patient.consultations if not c.archived),
        key=lambda c: c.created_at,
    )
    series = {"weight": [], "temperature": [], "bp_systolic": [], "bp_diastolic": []}
    for consult in consultations:
        label = consult.created_at.strftime("%d/%m")
        if consult.weight is not None:
            series["weight"].append((label, consult.weight))
        if consult.temperature is not None:
            series["temperature"].append((label, consult.temperature))
        if consult.bp_systolic is not None:
            series["bp_systolic"].append((label, consult.bp_systolic))
        if consult.bp_diastolic is not None:
            series["bp_diastolic"].append((label, consult.bp_diastolic))
    return series
