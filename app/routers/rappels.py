"""Routes Rappels WhatsApp : rendez-vous de demain + liens wa.me pré-remplis."""
from sqlalchemy.orm import Session

from fastapi import APIRouter, Depends, Request

from app.database import get_db
from app.deps import login_required_redirect
from app.models import User
from app.pdf import _clinic_info
from app.services import rappels as rappels_service
from app.ui import render

router = APIRouter()


@router.get("/rappels")
def reminders_list(request: Request, db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Rappels WhatsApp pour les rendez-vous de demain.

    Aucun envoi depuis le serveur : l'utilisateur clique sur le lien
    et envoie le message depuis son propre téléphone.
    """
    clinic = _clinic_info(db)
    reminders = rappels_service.tomorrow_reminders(db, clinic["name"])
    return render(request, db, "rappels.html",
                  {"user": user, "reminders": reminders})
