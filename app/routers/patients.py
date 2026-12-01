"""Routes Patients : liste + recherche HTMX, création, dossier, archivage, vaccins."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import SEX_CHOICES, User, Vaccination
from app.pdf import _clinic_info, patient_dossier_pdf
from app.schemas import PatientCreate, VaccinationCreate
from app.services import patients as patients_service
from app.services import vaccination as vaccination_service
from app.ui import render

router = APIRouter()


@router.get("/patients")
def patients_list(request: Request, q: str = "", db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Liste des patients avec recherche (nom, code, téléphone)."""
    patients = patients_service.search_patients(db, q)
    if request.headers.get("HX-Request"):
        return render(request, db, "partials/patient_rows.html",
                      {"user": user, "patients": patients})
    return render(request, db, "patients_list.html",
                  {"user": user, "patients": patients, "q": q})


@router.get("/patients/perdus-de-vue")
def lost_patients_list(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Patients perdus de vue : aucune visite depuis 3 mois."""
    lost = patients_service.lost_patients(db, months=3)
    return render(request, db, "lost_patients.html",
                  {"user": user, "lost": lost})


@router.get("/patients/nouveau")
def patient_new(request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "reception", "infirmier"))):
    """Formulaire de création d'un patient."""
    return render(request, db, "patient_form.html",
                  {"user": user, "error": None, "values": {},
                   "sex_choices": SEX_CHOICES, "action": "/patients",
                   "edit": False})


def _parse_patient_form(form_data) -> PatientCreate:
    """Valide les champs du formulaire patient (création ou modification)."""
    return PatientCreate(
        first_name=str(form_data.get("first_name", "")).strip(),
        last_name=str(form_data.get("last_name", "")).strip(),
        sex=str(form_data.get("sex", "M")),
        birth_date=str(form_data.get("birth_date") or "") or None,
        phone=str(form_data.get("phone", "")).strip() or None,
        email=str(form_data.get("email", "")).strip() or None,
        address=str(form_data.get("address", "")).strip() or None,
        blood_group=str(form_data.get("blood_group", "")).strip() or None,
        allergies=str(form_data.get("allergies", "")).strip() or None,
        medical_history=str(form_data.get("medical_history", "")).strip() or None,
    )


def _patient_values(patient) -> dict:
    """Valeurs du formulaire pré-remplies depuis le patient (modification)."""
    return {
        "first_name": patient.first_name,
        "last_name": patient.last_name,
        "sex": patient.sex,
        "birth_date": patient.birth_date.isoformat() if patient.birth_date else "",
        "phone": patient.phone or "",
        "email": patient.email or "",
        "address": patient.address or "",
        "blood_group": patient.blood_group or "",
        "allergies": patient.allergies or "",
        "medical_history": patient.medical_history or "",
    }


@router.post("/patients")
async def patient_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin", "reception", "infirmier")),
                         _: None = Depends(verify_csrf_token)):
    """Crée un patient (validation stricte via Pydantic)."""
    form_data = await request.form()
    values = dict(form_data)
    try:
        data = _parse_patient_form(form_data)
    except ValidationError as exc:
        return render(request, db, "patient_form.html", {
            "user": user, "error": str(exc.errors()[0]["msg"]), "values": values,
            "sex_choices": SEX_CHOICES, "action": "/patients", "edit": False,
        })
    patient = patients_service.create_patient(db, data, user)
    return RedirectResponse(url=f"/patients/{patient.id}", status_code=303)


@router.get("/patients/{patient_id}/modifier")
def patient_edit(request: Request, patient_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "reception", "infirmier"))):
    """Formulaire de modification d'un patient (pré-rempli)."""
    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    return render(request, db, "patient_form.html", {
        "user": user, "error": None, "values": _patient_values(patient),
        "sex_choices": SEX_CHOICES,
        "action": f"/patients/{patient.id}/modifier", "edit": True,
    })


@router.post("/patients/{patient_id}/modifier")
async def patient_update(request: Request, patient_id: int,
                         db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin", "reception", "infirmier")),
                         _: None = Depends(verify_csrf_token)):
    """Modifie un patient (validation stricte via Pydantic)."""
    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    form_data = await request.form()
    values = dict(form_data)
    try:
        data = _parse_patient_form(form_data)
    except ValidationError as exc:
        return render(request, db, "patient_form.html", {
            "user": user, "error": str(exc.errors()[0]["msg"]), "values": values,
            "sex_choices": SEX_CHOICES,
            "action": f"/patients/{patient.id}/modifier", "edit": True,
        })
    patients_service.update_patient(db, patient, data, user)
    return RedirectResponse(url=f"/patients/{patient.id}", status_code=303)


@router.get("/patients/{patient_id}")
def patient_detail(request: Request, patient_id: int, db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Dossier patient : historique RDV + consultations + factures + ordonnances.

    La lecture du dossier est journalisée dans audit_log.
    """
    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    patients_service.log_patient_read(db, patient, user)
    evolution = patients_service.evolution_series(patient)
    from app.services import forfaits as forfaits_service

    subscriptions = forfaits_service.list_subscriptions(db, patient_id=patient.id)
    packages = forfaits_service.list_packages(db)
    return render(request, db, "patient_detail.html", {
        "user": user, "patient": patient, "evolution": evolution,
        "subscriptions": subscriptions, "packages": packages,
    })


@router.get("/patients/{patient_id}/dossier.pdf")
def patient_dossier(request: Request, patient_id: int,
                    db: Session = Depends(get_db),
                    user: User = Depends(login_required_redirect)):
    """Export PDF du dossier complet du patient (tout l'historique)."""
    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    clinic = _clinic_info(db)
    pdf = patient_dossier_pdf(patient, clinic["name"], clinic["phone"],
                              clinic["address"], logo_path=clinic["logo_path"])
    log_action(db, user, "patient.dossier_pdf", "patient", patient.id, {})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition":
                 f"inline; filename=dossier-{patient.code}.pdf"},
    )


@router.get("/patients/{patient_id}/carte")
def patient_card(request: Request, patient_id: int,
                 db: Session = Depends(get_db),
                 user: User = Depends(login_required_redirect)):
    """Carte de patient imprimable avec code QR (code du dossier).

    Le QR encode le code PAT-000001 : en le scannant, on retrouve le
    dossier en cherchant ce code dans Patients.
    """
    from app.services import carte as carte_service

    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    qr = carte_service.qr_png_base64(patient)
    return render(request, db, "carte_patient.html",
                  {"user": user, "patient": patient, "qr": qr})


@router.post("/patients/{patient_id}/vaccinations")
async def vaccination_create(request: Request, patient_id: int,
                             db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin", "medecin", "infirmier")),
                             _: None = Depends(verify_csrf_token)):
    """Ajoute un vaccin au carnet de vaccination du patient."""
    patient = patients_service.get_patient(db, patient_id)
    if not patient:
        return RedirectResponse(url="/patients", status_code=303)
    form_data = await request.form()
    try:
        data = VaccinationCreate(
            vaccine=str(form_data.get("vaccine", "")).strip(),
            dose=str(form_data.get("dose", "")).strip() or None,
            date_given=date.fromisoformat(str(form_data.get("date_given", "") or "")),
            next_due=date.fromisoformat(str(form_data.get("next_due", "") or "")),
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        vaccination_service.add_vaccination(db, patient, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url=f"/patients/{patient_id}", status_code=303)


@router.post("/patients/{patient_id}/vaccinations/{vacc_id}/fait")
def vaccination_done(request: Request, patient_id: int, vacc_id: int,
                     db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin", "medecin", "infirmier")),
                     _: None = Depends(verify_csrf_token)):
    """Marque un rappel de vaccin comme fait (date du jour)."""
    vacc = db.get(Vaccination, vacc_id)
    if vacc and vacc.patient_id == patient_id:
        vaccination_service.mark_done(db, vacc, user)
    return RedirectResponse(url=f"/patients/{patient_id}", status_code=303)


@router.post("/patients/{patient_id}/archiver")
def patient_archive(request: Request, patient_id: int, db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin")),
                    _: None = Depends(verify_csrf_token)):
    """Archive un patient (soft delete, jamais de suppression physique)."""
    patient = patients_service.get_patient(db, patient_id)
    if patient:
        patients_service.archive_patient(db, patient, user)
    return RedirectResponse(url="/patients", status_code=303)
