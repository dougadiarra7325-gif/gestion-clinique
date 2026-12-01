"""Routes Consultations : liste, création (depuis un RDV ou directement), détail."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Appointment, Consultation, Patient, Practitioner, User
from app.schemas import ConsultationCreate
from app.services import consultations as consult_service
from app.ui import render

router = APIRouter()


@router.get("/consultations")
def consultations_list(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Liste des consultations (plus récentes d'abord)."""
    items = (
        db.query(Consultation)
        .filter(Consultation.archived.is_(False))
        .order_by(Consultation.created_at.desc())
        .limit(100)
        .all()
    )
    return render(request, db, "consultations.html", {"user": user, "items": items})


@router.get("/consultations/nouveau")
def consultation_new(request: Request, patient_id: int | None = None,
                     appointment_id: int | None = None,
                     db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin", "medecin", "infirmier"))):
    """Formulaire de création d'une consultation."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "consultation_form.html", {
        "user": user, "patients": patients, "practitioners": practitioners,
        "patient_id": patient_id, "appointment_id": appointment_id, "error": None,
    })


@router.post("/consultations")
async def consultation_create(request: Request, db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin", "medecin", "infirmier")),
                              _: None = Depends(verify_csrf_token)):
    """Crée une consultation avec ses constantes.

    Un médecin ne peut consulter qu'en son propre nom : si son compte est
    lié à un praticien, le praticien du formulaire est ignoré et remplacé
    par le sien (avant ce correctif, un médecin pouvait signer une
    consultation au nom d'un autre praticien). Un rendez-vous lié doit
    appartenir au même patient et au même praticien.
    """
    form_data = await request.form()

    def _int(name):
        value = str(form_data.get(name, "")).strip()
        return int(value) if value else None

    def _float(name):
        value = str(form_data.get(name, "")).strip()
        return float(value) if value else None

    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    try:
        practitioner_id = int(form_data.get("practitioner_id"))
        if user.role == "medecin":
            own = db.query(Practitioner).filter(
                Practitioner.user_id == user.id).first()
            if not own:
                raise ValueError(
                    "Votre compte médecin n'est lié à aucun praticien.")
            practitioner_id = own.id
        appointment_id = (
            int(form_data.get("appointment_id"))
            if str(form_data.get("appointment_id", "")).strip() else None
        )
        if appointment_id is not None:
            appt = db.get(Appointment, appointment_id)
            if not appt:
                raise ValueError("Rendez-vous introuvable.")
            if (appt.patient_id != int(form_data.get("patient_id"))
                    or appt.practitioner_id != practitioner_id):
                raise ValueError(
                    "Ce rendez-vous ne correspond pas à ce patient "
                    "ou à ce praticien.")
        data = ConsultationCreate(
            patient_id=int(form_data.get("patient_id")),
            practitioner_id=practitioner_id,
            appointment_id=appointment_id,
            motif=str(form_data.get("motif", "")).strip(),
            observations=str(form_data.get("observations", "")).strip() or None,
            diagnosis=str(form_data.get("diagnosis", "")).strip() or None,
            bp_systolic=_int("bp_systolic"), bp_diastolic=_int("bp_diastolic"),
            temperature=_float("temperature"), pulse=_int("pulse"),
            spo2=_int("spo2"), weight=_float("weight"), height=_float("height"),
        )
        consultation = consult_service.create_consultation(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "consultation_form.html", {
            "user": user, "patients": patients, "practitioners": practitioners,
            "patient_id": None, "appointment_id": None, "error": msg,
        })
    if data.appointment_id:
        appt = db.get(Appointment, data.appointment_id)
        if appt and appt.status in ("planifie", "confirme", "en_cours"):
            appt.status = "termine"
            db.commit()
    return RedirectResponse(url=f"/consultations/{consultation.id}", status_code=303)


@router.get("/consultations/{consult_id}")
def consultation_detail(request: Request, consult_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(login_required_redirect)):
    """Détail d'une consultation : constantes, diagnostic, ordonnance liée."""
    consultation = db.query(Consultation).filter(
        Consultation.id == consult_id, Consultation.archived.is_(False)).first()
    if not consultation:
        return RedirectResponse(url="/consultations", status_code=303)
    allergy_warnings = []
    interaction_warnings = []
    if consultation.prescription:
        from app.services import allergies as allergies_service
        from app.services import interactions as interactions_service

        names = [line.label for line in consultation.prescription.lines]
        allergy_warnings = allergies_service.prescription_allergy_warnings(
            consultation.patient, names)
        interaction_warnings = interactions_service.check_interactions(db, names)
    return render(request, db, "consultation_detail.html",
                  {"user": user, "consultation": consultation,
                   "allergy_warnings": allergy_warnings,
                   "interaction_warnings": interaction_warnings})
