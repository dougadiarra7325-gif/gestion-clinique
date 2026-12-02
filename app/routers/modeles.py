"""Routes Modèles d'ordonnances : ordonnances favorites du médecin."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import Practitioner, PrescriptionTemplate, User
from app.schemas import TemplateCreate
from app.services import modeles as modeles_service
from app.ui import render

router = APIRouter()


def _own_practitioner(db: Session, user: User) -> Practitioner | None:
    """Praticien lié au compte médecin connecté (None pour l'admin)."""
    if user.role != "medecin":
        return None
    return db.query(Practitioner).filter(Practitioner.user_id == user.id).first()


@router.get("/ordonnances/modeles")
def modeles_list(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin", "medecin"))):
    """Liste des modèles d'ordonnances (ceux du médecin, ou tous pour l'admin)."""
    own = _own_practitioner(db, user)
    templates = modeles_service.list_templates(
        db, own.id if own else None)
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "modeles.html", {
        "user": user, "templates": templates, "practitioners": practitioners,
        "own_id": own.id if own else None, "error": None,
    })


@router.post("/ordonnances/modeles")
async def modele_create(request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin", "medecin")),
                        _: None = Depends(verify_csrf_token)):
    """Enregistre un modèle d'ordonnance."""
    form_data = await request.form()
    own = _own_practitioner(db, user)
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    try:
        practitioner_id = own.id if own else int(form_data.get("practitioner_id"))
        labels = form_data.getlist("label")
        med_ids = form_data.getlist("medication_id")
        posologies = form_data.getlist("posology")
        durations = form_data.getlist("duration")
        instructions = form_data.getlist("instructions")
        lines = []
        for i, label in enumerate(labels):
            if not str(label).strip():
                continue
            lines.append({
                "label": str(label).strip(),
                "medication_id": str(med_ids[i]).strip() if i < len(med_ids) else None,
                "posology": str(posologies[i]).strip() if i < len(posologies) else None,
                "duration": str(durations[i]).strip() if i < len(durations) else None,
                "instructions": str(instructions[i]).strip() if i < len(instructions) else None,
            })
        data = TemplateCreate(
            name=str(form_data.get("name", "")).strip(), lines=lines)
        modeles_service.create_template(db, practitioner_id, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        templates = modeles_service.list_templates(db, own.id if own else None)
        return render(request, db, "modeles.html", {
            "user": user, "templates": templates, "practitioners": practitioners,
            "own_id": own.id if own else None, "error": msg,
        })
    return RedirectResponse(url="/ordonnances/modeles", status_code=303)


@router.post("/ordonnances/modeles/{template_id}/supprimer")
def modele_delete(request: Request, template_id: int,
                  db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin", "medecin")),
                  _: None = Depends(verify_csrf_token)):
    """Supprime DÉFINITIVEMENT un modèle d'ordonnance (v1.0.6).

    Admin, ou médecin pour ses propres modèles. La suppression est
    définitive (pas d'archivage) ; l'admin passe de préférence par la
    confirmation en deux étapes /supprimer/modele/{id}.
    """
    template = db.get(PrescriptionTemplate, template_id)
    if template:
        own = _own_practitioner(db, user)
        if user.role == "admin" or (own and template.practitioner_id == own.id):
            modeles_service.delete_template(db, template, user)
    return RedirectResponse(url="/ordonnances/modeles", status_code=303)
