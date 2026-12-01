"""Service Consultations et Ordonnances."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Consultation, Prescription, PrescriptionLine, User
from app.schemas import ConsultationCreate


def create_consultation(db: Session, data: ConsultationCreate, user: User) -> Consultation:
    """Crée une consultation (depuis un RDV ou directement).

    Si le patient a un abonnement forfait actif avec des consultations
    restantes, la consultation est couverte par le forfait (une
    consultation du forfait est consommée).
    """
    from app.services import forfaits as forfaits_service

    consultation = Consultation(created_by=user.id, **data.model_dump())
    subscription = forfaits_service.active_subscription(db, data.patient_id)
    if subscription:
        consultation.covered_by_package = True
        consultation.subscription_id = subscription.id
        forfaits_service.use_consultation(db, subscription)
    db.add(consultation)
    db.flush()
    log_action(db, user, "consultation.create", "consultation", consultation.id,
               {"couverte_forfait": bool(subscription)})
    db.commit()
    db.refresh(consultation)
    return consultation


def archive_consultation(db: Session, consultation: Consultation, user: User) -> None:
    """Archive une consultation (soft delete)."""
    consultation.archived = True
    log_action(db, user, "consultation.archive", "consultation", consultation.id, {})
    db.commit()


def next_prescription_number(db: Session) -> str:
    """Prochain numéro d'ordonnance séquentiel (ORD-000001, ORD-000002…)."""
    numbers = [
        row[0] for row in db.query(Prescription.number).filter(
            Prescription.number.is_not(None)).all()
    ]
    used = set()
    for number in numbers:
        try:
            used.add(int(str(number).split("-")[1]))
        except (IndexError, ValueError):
            continue
    return f"ORD-{max(used, default=0) + 1:06d}"


def create_prescription(
    db: Session,
    consultation: Consultation | None,
    user: User,
    lines: list[dict],
    notes: str | None = None,
    advice: str | None = None,
    renewal: str | None = None,
    next_appointment_date=None,
    practitioner_id: int | None = None,
    patient_id: int | None = None,
    clinic_name: str | None = None,
) -> Prescription:
    """Crée une ordonnance (liée à une consultation ou à part) avec ses lignes.

    Sans consultation (création à part depuis la partie « Ordonnance »),
    le patient et le praticien doivent être fournis explicitement.
    Les lignes acceptent les champs détaillés modèle Mali : dosage, forme,
    quantité en boîtes, horaire, avant/après repas. Une ordonnance sans
    ligne (nouveau modèle : le docteur écrit à la main sur des lignes
    vides) se crée avec une liste vide. « clinic_name » est le nom de la
    clinique au moment de la génération (modifiable sur place).
    """
    if consultation is not None:
        patient_id = consultation.patient_id
        practitioner_id = consultation.practitioner_id
    if patient_id is None or practitioner_id is None:
        raise ValueError("Patient et praticien obligatoires pour l'ordonnance.")
    prescription = Prescription(
        consultation_id=consultation.id if consultation is not None else None,
        patient_id=patient_id,
        practitioner_id=practitioner_id,
        number=next_prescription_number(db),
        clinic_name=clinic_name,
        status="brouillon",
        notes=notes,
        advice=advice,
        renewal=renewal,
        next_appointment_date=next_appointment_date,
        created_by=user.id,
    )
    db.add(prescription)
    db.flush()
    for line in lines:
        quantity_boxes = line.get("quantity_boxes")
        try:
            quantity_boxes = int(quantity_boxes) if quantity_boxes not in (None, "") else None
        except (ValueError, TypeError):
            quantity_boxes = None
        db.add(PrescriptionLine(
            prescription_id=prescription.id,
            medication_id=line.get("medication_id"),
            label=line["label"],
            dosage=line.get("dosage"),
            form=line.get("form"),
            quantity_boxes=quantity_boxes,
            posology=line.get("posology"),
            schedule=line.get("schedule"),
            duration=line.get("duration"),
            meal_timing=line.get("meal_timing"),
            instructions=line.get("instructions"),
            created_by=user.id,
        ))
    log_action(db, user, "prescription.create", "prescription", prescription.id, {})
    db.commit()
    db.refresh(prescription)
    return prescription
