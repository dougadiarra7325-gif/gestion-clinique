"""Routes Salle d'attente : ordre de passage, appel du patient suivant."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Appointment, User
from app.services import appointments as appt_service
from app.ui import render

router = APIRouter()


@router.get("/salle-attente")
def waiting_room(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(login_required_redirect)):
    """Salle d'attente du jour : ordre de passage (actualisée toutes les 30 s).

    Les urgents passent en tête de file, puis l'ordre d'arrivée.
    Les visites à domicile ne sont pas en salle d'attente.
    """
    agenda = appt_service.day_agenda(db, date.today())
    waiting = [a for a in agenda
               if a.status in ("planifie", "confirme", "en_cours")
               and not a.is_home_visit]
    waiting = appt_service.waiting_order(waiting)
    current = next((a for a in waiting if a.status == "en_cours"), None)
    if request.headers.get("HX-Request"):
        return render(request, db, "partials/waiting_list.html", {
            "user": user, "waiting": waiting, "current": current,
        })
    return render(request, db, "salle_attente.html", {
        "user": user, "waiting": waiting, "current": current,
    })


@router.get("/salle-attente/ecran")
def waiting_screen(request: Request, db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Écran d'affichage de la salle d'attente (plein écran, actualisé toutes les 30 s).

    Derrière la connexion comme le reste de l'application.
    """
    agenda = appt_service.day_agenda(db, date.today())
    waiting = [a for a in agenda
               if a.status in ("planifie", "confirme", "en_cours")
               and not a.is_home_visit]
    waiting = appt_service.waiting_order(waiting)
    current = next((a for a in waiting if a.status == "en_cours"), None)
    return render(request, db, "ecran_salle_attente.html", {
        "user": user, "waiting": waiting, "current": current,
    })


@router.post("/salle-attente/{appt_id}/urgent")
def toggle_urgent(request: Request, appt_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin", "reception", "infirmier")),
                  _: None = Depends(verify_csrf_token)):
    """Marque ou démarque un patient comme urgent (tête de file)."""
    appt = db.query(Appointment).filter(Appointment.id == appt_id).first()
    if appt and appt.status in ("planifie", "confirme", "en_cours"):
        appt.is_urgent = not appt.is_urgent
        from app.audit import log_action

        log_action(db, user, "appointment.urgent", "appointment", appt.id,
                   {"urgent": appt.is_urgent})
        db.commit()
    return RedirectResponse(url="/salle-attente", status_code=303)


@router.post("/salle-attente/{appt_id}/appeler")
def call_next(request: Request, appt_id: int, db: Session = Depends(get_db),
              user: User = Depends(require_roles("admin", "reception", "infirmier")),
              _: None = Depends(verify_csrf_token)):
    """Appelle le patient suivant : le RDV passe en cours."""
    appt = db.query(Appointment).filter(Appointment.id == appt_id).first()
    if appt and appt.status in ("planifie", "confirme"):
        appt_service.change_status(db, appt, "en_cours", user)
    return RedirectResponse(url="/salle-attente", status_code=303)


@router.post("/salle-attente/{appt_id}/terminer")
def finish_current(request: Request, appt_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "reception", "infirmier")),
                   _: None = Depends(verify_csrf_token)):
    """Termine le passage du patient en cours."""
    appt = db.query(Appointment).filter(Appointment.id == appt_id).first()
    if appt and appt.status == "en_cours":
        appt_service.change_status(db, appt, "termine", user)
    return RedirectResponse(url="/salle-attente", status_code=303)
