"""Routes Interactions médicamenteuses : table locale, modifiable par l'admin."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import DrugInteraction, User
from app.schemas import DrugInteractionCreate
from app.services import interactions as interactions_service
from app.ui import render

router = APIRouter()


@router.get("/interactions")
def interactions_page(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin"))):
    """Table locale des interactions médicamenteuses (paires + message)."""
    interactions = interactions_service.list_interactions(db)
    return render(request, db, "interactions.html",
                  {"user": user, "interactions": interactions})


@router.post("/interactions")
async def interaction_create(request: Request, db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin")),
                             _: None = Depends(verify_csrf_token)):
    """Ajoute une interaction à la table locale."""
    form_data = await request.form()
    try:
        data = DrugInteractionCreate(
            medication_a=str(form_data.get("medication_a", "")).strip(),
            medication_b=str(form_data.get("medication_b", "")).strip(),
            message=str(form_data.get("message", "")).strip(),
        )
        interactions_service.create_interaction(db, data, user)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url="/interactions", status_code=303)


@router.post("/interactions/{interaction_id}/supprimer")
def interaction_delete(request: Request, interaction_id: int,
                       db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin")),
                       _: None = Depends(verify_csrf_token)):
    """Supprime DÉFINITIVEMENT une interaction (v1.0.6, règle finale).

    La ligne est effacée de la base (elle n'alerte donc plus dans les
    ordonnances). L'admin passe de préférence par la confirmation en
    deux étapes /supprimer/interaction/{id}.
    """
    interaction = db.get(DrugInteraction, interaction_id)
    if interaction and not interaction.archived:
        interactions_service.delete_interaction(db, interaction, user)
    return RedirectResponse(url="/interactions", status_code=303)
