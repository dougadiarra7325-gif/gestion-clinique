"""Routes Certificats médicaux : liste, création, export PDF."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Certificate, Consultation, Patient, Practitioner, User
from app.pdf import _clinic_info, certificate_pdf
from app.schemas import CertificateCreate
from app.services import certificats as certificats_service
from app.ui import render

router = APIRouter()


@router.get("/certificats")
def certificates_list(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(login_required_redirect)):
    """Liste des certificats délivrés (plus récents d'abord)."""
    certificates = certificats_service.list_certificates(db)
    return render(request, db, "certificats.html",
                  {"user": user, "certificates": certificates})


@router.get("/certificats/nouveau")
def certificate_new(request: Request, patient_id: int | None = None,
                    consultation_id: int | None = None,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "medecin"))):
    """Formulaire de création d'un certificat."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    return render(request, db, "certificat_form.html", {
        "user": user, "patients": patients, "patient_id": patient_id,
        "consultation_id": consultation_id, "error": None,
    })


@router.post("/certificats")
async def certificate_create(request: Request, db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin", "medecin")),
                             _: None = Depends(verify_csrf_token)):
    """Crée un certificat médical."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    try:
        data = CertificateCreate(
            patient_id=int(form_data.get("patient_id")),
            consultation_id=int(form_data.get("consultation_id"))
            if str(form_data.get("consultation_id", "")).strip() else None,
            cert_type=str(form_data.get("cert_type", "medical")),
            days=int(form_data.get("days")) if str(form_data.get("days", "")).strip() else None,
            content=str(form_data.get("content", "")).strip() or None,
        )
        cert = certificats_service.create_certificate(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "certificat_form.html", {
            "user": user, "patients": patients, "patient_id": None,
            "consultation_id": None, "error": msg,
        })
    return RedirectResponse(url=f"/certificats/{cert.id}/pdf", status_code=303)


@router.get("/certificats/{cert_id}/pdf")
def certificate_pdf_export(request: Request, cert_id: int,
                           db: Session = Depends(get_db),
                           user: User = Depends(login_required_redirect)):
    """Export PDF du certificat."""
    cert = db.get(Certificate, cert_id)
    if not cert or cert.archived:
        return RedirectResponse(url="/certificats", status_code=303)
    clinic = _clinic_info(db)
    practitioner = None
    consultation = None
    if cert.consultation_id:
        consultation = db.get(Consultation, cert.consultation_id)
        if consultation:
            practitioner = db.get(Practitioner, consultation.practitioner_id)
    practitioner_name = (
        practitioner.user.full_name if practitioner
        else (consultation.practitioner_name if consultation else None))
    order_number = practitioner.order_number if practitioner else None
    pdf = certificate_pdf(cert, clinic["name"], clinic["phone"],
                          clinic["address"], practitioner_name, order_number,
                          logo_path=clinic["logo_path"])
    log_action(db, user, "certificate.pdf", "certificate", cert.id, {})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=certificat-{cert.id}.pdf"},
    )
