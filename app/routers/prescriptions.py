"""Routes Ordonnances : partie « Ordonnance », détail, export PDF.

L'ordonnance se crée UNIQUEMENT dans sa propre partie « Ordonnance »
(menu, comme « Consultations ») : choisir le patient, vérifier le nom
de la clinique (pré-rempli avec celui de Réglages, modifiable sur place
— le nom seulement), générer la feuille et imprimer directement.
Le docteur écrit les médicaments À LA MAIN sur des lignes vides : plus
de saisie de médicaments, plus de dispensation depuis l'ordonnance, plus
de conseils / renouvellement / prochain rendez-vous sur la feuille.
Le QR de vérification est supprimé ; le numéro ORD-… est gardé.
Les anciennes ordonnances qui ont des lignes saisies continuent de
s'afficher avec leurs lignes ; les nouvelles n'en ont pas.
"""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Patient, Practitioner, Prescription, User
from app.pdf import (_age_years, _clinic_info, _last_known_weight,
                     doctor_display_name, format_date_fr_long,
                     prescription_pdf)
from app.services import consultations as consult_service
from app.ui import render

router = APIRouter()

NB_LIGNES_VIDES = 8  # lignes réglées de la feuille, à écrire à la main


def _own_practitioner(db: Session, user: User):
    """Praticien lié au compte médecin connecté (None pour un admin)."""
    if user.role != "medecin":
        return None
    return db.query(Practitioner).filter(Practitioner.user_id == user.id).first()


def _resolve_practitioner(db: Session, user: User, form_data):
    """Praticien de l'ordonnance : le médecin connecté, ou le choix de l'admin.

    Un médecin ne peut prescrire qu'en son propre nom : si son compte est
    lié à un praticien, c'est celui-ci qui est utilisé.
    """
    own = _own_practitioner(db, user)
    if user.role == "medecin":
        if not own:
            raise ValueError("Votre compte médecin n'est lié à aucun praticien.")
        return own
    practitioner_id = str(form_data.get("practitioner_id", "")).strip()
    if not practitioner_id:
        raise ValueError("Choisissez le praticien prescripteur.")
    practitioner = db.get(Practitioner, int(practitioner_id))
    if not practitioner or not practitioner.is_active:
        raise ValueError("Praticien introuvable.")
    return practitioner


def _form_context(db: Session, user: User, error: str | None = None,
                  patient_id: int | None = None, clinic_name: str = ""):
    """Contexte de l'écran de génération (patients, praticiens, nom clinique)."""
    patients = db.query(Patient).filter(
        Patient.archived.is_(False)).order_by(
        Patient.last_name, Patient.first_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return {
        "user": user, "patients": patients, "practitioners": practitioners,
        "error": error, "patient_id": patient_id,
        "clinic_name": clinic_name, "action_url": "/ordonnances/nouvelle",
    }


@router.get("/ordonnances")
def prescriptions_list(request: Request,
                       db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Liste des ordonnances : numéro, patient, date, docteur."""
    prescriptions = (db.query(Prescription)
                     .filter(Prescription.archived.is_(False))
                     .order_by(Prescription.created_at.desc()).all())
    doctors = {pr.id: pr.user.full_name
               for pr in db.query(Practitioner).all()}
    return render(request, db, "prescriptions_list.html", {
        "user": user, "prescriptions": prescriptions, "doctors": doctors,
    })


@router.get("/ordonnances/nouvelle")
def prescription_new(request: Request,
                     db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin", "medecin"))):
    """Écran de génération : choisir le patient, nom de la clinique pré-rempli."""
    clinic = _clinic_info(db)
    ctx = _form_context(db, user, clinic_name=clinic["name"])
    return render(request, db, "prescription_form.html", ctx)


@router.post("/ordonnances/nouvelle")
async def prescription_create(request: Request,
                              db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin", "medecin")),
                              _: None = Depends(verify_csrf_token)):
    """Génère la feuille : une ordonnance minimale, sans ligne saisie.

    Le nom de la clinique vient du champ (pré-rempli avec Réglages,
    modifiable sur place) ; il est enregistré sur l'ordonnance et utilisé
    dans la vue et le PDF (et les réimpressions). Les autres coordonnées
    (adresse, téléphone, ville) viennent de Réglages.
    """
    form_data = await request.form()
    clinic = _clinic_info(db)
    clinic_name = str(form_data.get("clinic_name", "")).strip() or clinic["name"]
    try:
        patient_id = int(str(form_data.get("patient_id", "")).strip())
    except (ValueError, TypeError):
        patient_id = None
    patient = db.get(Patient, patient_id) if patient_id else None
    if not patient or patient.archived:
        ctx = _form_context(db, user, error="Choisissez un patient.",
                            clinic_name=clinic_name)
        return render(request, db, "prescription_form.html", ctx)
    try:
        practitioner = _resolve_practitioner(db, user, form_data)
    except ValueError as exc:
        ctx = _form_context(db, user, error=str(exc), patient_id=patient.id,
                            clinic_name=clinic_name)
        return render(request, db, "prescription_form.html", ctx)
    prescription = consult_service.create_prescription(
        db, None, user, [],
        clinic_name=clinic_name,
        practitioner_id=practitioner.id,
        patient_id=patient.id,
    )
    return RedirectResponse(url=f"/ordonnances/{prescription.id}", status_code=303)


@router.get("/ordonnances/{presc_id:int}")
def prescription_detail(request: Request, presc_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(login_required_redirect)):
    """Détail d'une ordonnance : feuille modèle Mali A5, lignes vides à la main."""
    prescription = db.get(Prescription, presc_id)
    if not prescription or prescription.archived:
        return RedirectResponse(url="/ordonnances", status_code=303)
    clinic = _clinic_info(db)
    practitioner = db.get(Practitioner, prescription.practitioner_id)
    return render(request, db, "prescription_detail.html", {
        "user": user, "prescription": prescription, "clinic": clinic,
        "clinic_name": prescription.clinic_name or clinic["name"],
        "practitioner": practitioner,
        "practitioner_name": doctor_display_name(
            practitioner.user.full_name if practitioner
            else prescription.practitioner_name),
        "order_number": practitioner.order_number if practitioner else None,
        "speciality": practitioner.speciality if practitioner else None,
        "date_long": format_date_fr_long(prescription.created_at.date()),
        "age": _age_years(prescription.patient),
        "weight": _last_known_weight(db, prescription.patient),
        "nb_lignes_vides": NB_LIGNES_VIDES,
    })


@router.get("/ordonnances/{presc_id:int}/pdf")
def prescription_pdf_export(request: Request, presc_id: int,
                            db: Session = Depends(get_db),
                            user: User = Depends(login_required_redirect)):
    """Export PDF de l'ordonnance (format A5, modèle Mali, lignes vides)."""
    prescription = db.get(Prescription, presc_id)
    if not prescription:
        return RedirectResponse(url="/ordonnances", status_code=303)
    clinic = _clinic_info(db)
    practitioner = db.get(Practitioner, prescription.practitioner_id)
    pdf = prescription_pdf(
        prescription, prescription.clinic_name or clinic["name"],
        clinic["phone"], clinic["address"],
        practitioner.user.full_name if practitioner
        else prescription.practitioner_name,
        practitioner.order_number if practitioner else None,
        speciality=practitioner.speciality if practitioner else None,
        clinic_city=clinic["city"], db_session=db,
    )
    log_action(db, user, "prescription.pdf", "prescription", prescription.id, {})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition":
                 f"inline; filename=ordonnance-{prescription.number or presc_id}.pdf"},
    )
