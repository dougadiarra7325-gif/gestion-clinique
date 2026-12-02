"""Routes Médecins : praticiens, spécialités, congés, activité (admin)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import Practitioner, User
from app.schemas import LeaveCreate
from app.services import medecins as medecins_service
from app.ui import render

router = APIRouter()


@router.get("/medecins")
def medecins_list(request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin"))):
    """Liste des praticiens : spécialité, numéro d'ordre, congés, activité."""
    practitioners = db.query(Practitioner).all()
    counts = {pr.id: medecins_service.consultations_count(db, pr.id)
              for pr in practitioners}
    leaves = medecins_service.list_leaves(db)
    return render(request, db, "medecins.html", {
        "user": user, "practitioners": practitioners, "counts": counts,
        "leaves": leaves,
    })


@router.get("/medecins/nouveau")
def medecin_nouveau_form(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin"))):
    """Formulaire d'inscription d'un médecin."""
    return render(request, db, "medecin_nouveau.html", {
        "user": user, "error": None, "values": {},
    })


@router.post("/medecins/nouveau")
async def medecin_nouveau_creer(request: Request,
                                db: Session = Depends(get_db),
                                user: User = Depends(require_roles("admin")),
                                _: None = Depends(verify_csrf_token)):
    """Inscrit le médecin (compte + fiche praticien) et affiche le mot
    de passe temporaire en grand, pour le donner en main propre."""
    form_data = await request.form()
    values = {
        "full_name": str(form_data.get("full_name", "")).strip(),
        "username": str(form_data.get("username", "")).strip(),
        "email": str(form_data.get("email", "")).strip(),
        "phone": str(form_data.get("phone", "")).strip(),
        "speciality": str(form_data.get("speciality", "")).strip(),
        "order_number": str(form_data.get("order_number", "")).strip(),
    }
    temp_password = str(form_data.get("temp_password", ""))
    try:
        practitioner = medecins_service.create_medecin(
            db, user, values["full_name"], values["username"],
            values["email"], values["phone"], values["speciality"],
            values["order_number"], temp_password)
    except ValueError as exc:
        return render(request, db, "medecin_nouveau.html", {
            "user": user, "error": str(exc), "values": values,
        })
    return render(request, db, "medecin_cree.html", {
        "user": user, "practitioner": practitioner,
        "temp_password": temp_password,
    })


@router.post("/medecins/{practitioner_id}/actif")
def practitioner_toggle(request: Request, practitioner_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin")),
                        _: None = Depends(verify_csrf_token)):
    """Active ou désactive un praticien."""
    practitioner = db.get(Practitioner, practitioner_id)
    if practitioner:
        medecins_service.toggle_active(db, practitioner, user)
    return RedirectResponse(url="/medecins", status_code=303)


@router.post("/medecins/conges")
async def leave_create(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin")),
                       _: None = Depends(verify_csrf_token)):
    """Enregistre un congé pour un praticien."""
    form_data = await request.form()
    try:
        from datetime import date

        data = LeaveCreate(
            practitioner_id=int(form_data.get("practitioner_id")),
            start_date=date.fromisoformat(str(form_data.get("start_date", ""))),
            end_date=date.fromisoformat(str(form_data.get("end_date", ""))),
            reason=str(form_data.get("reason", "")).strip() or None,
        )
        medecins_service.add_leave(db, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url="/medecins", status_code=303)
