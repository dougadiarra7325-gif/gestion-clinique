"""Aide intégrée en français : mode d'emploi de l'application, page par
page, en langage simple pour la secrétaire et toute l'équipe."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect
from app.models import User
from app.ui import render

router = APIRouter()


@router.get("/aide")
def aide_page(request: Request, db: Session = Depends(get_db),
             user: User = Depends(login_required_redirect)):
    """Page d'aide : comment faire chaque tâche courante, étape par étape."""
    return render(request, db, "aide.html", {"user": user})
