"""Routes Consentements éclairés : liste, création, export PDF."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Consent, Patient, Practitioner, User
from app.pdf import _clinic_info, consent_pdf
from app.schemas import ConsentCreate
from app.services import consentements as consentements_service
from app.ui import render

router = APIRouter()


@router.get("/consentements")
def consents_list(request: Request, db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Liste des consentements éclairés signés."""
    consents = consentements_service.list_consents(db)
    return render(request, db, "consentements.html",
                  {"user": user, "consents": consents})


@router.get("/consentements/nouveau")
def consent_new(request: Request, patient_id: int | None = None,
                consultation_id: int | None = None,
                db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "medecin"))):
    """Formulaire de consentement éclairé (à signer par le patient)."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "consentement_form.html", {
        "user": user, "patients": patients, "practitioners": practitioners,
        "patient_id": patient_id, "consultation_id": consultation_id,
        "today": date.today(), "error": None,
    })


@router.post("/consentements")
async def consent_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin", "medecin")),
                         _: None = Depends(verify_csrf_token)):
    """Crée un consentement éclairé signé."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    try:
        data = ConsentCreate(
            patient_id=int(form_data.get("patient_id")),
            practitioner_id=int(form_data.get("practitioner_id"))
            if str(form_data.get("practitioner_id", "")).strip() else None,
            consultation_id=int(form_data.get("consultation_id"))
            if str(form_data.get("consultation_id", "")).strip() else None,
            act_type=str(form_data.get("act_type", "")).strip(),
            consent_text=str(form_data.get("consent_text", "")).strip(),
            signer_name=str(form_data.get("signer_name", "")).strip(),
            signed_at=date.fromisoformat(str(form_data.get("signed_at"))),
        )
        consent = consentements_service.create_consent(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "consentement_form.html", {
            "user": user, "patients": patients, "practitioners": practitioners,
            "patient_id": None, "consultation_id": None,
            "today": date.today(), "error": msg,
        })
    return RedirectResponse(url=f"/consentements/{consent.id}/pdf", status_code=303)


@router.get("/consentements/{consent_id}/pdf")
def consent_pdf_export(request: Request, consent_id: int,
                       db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Export PDF du consentement signé."""
    consent = db.get(Consent, consent_id)
    if not consent or consent.archived:
        return RedirectResponse(url="/consentements", status_code=303)
    clinic = _clinic_info(db)
    practitioner = db.get(Practitioner, consent.practitioner_id) if consent.practitioner_id else None
    pdf = consent_pdf(
        consent, clinic["name"], clinic["phone"], clinic["address"],
        practitioner.user.full_name if practitioner
        else consent.practitioner_name,
        logo_path=clinic["logo_path"],
    )
    log_action(db, user, "consent.pdf", "consent", consent.id, {})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=consentement-{consent.id}.pdf"},
    )
