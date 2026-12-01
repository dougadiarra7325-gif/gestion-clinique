"""Routes Rendez-vous : agenda jour/semaine/mois, création, statuts."""
import calendar
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Appointment, Patient, Practitioner, User
from app.schemas import AppointmentCreate
from app.services import appointments as appt_service
from app.ui import render

router = APIRouter()


def _horaires_praticiens(db: Session, practitioners: list[Practitioner]) -> dict:
    """Résumé des horaires et congés en cours, par praticien.

    Affiché dans le formulaire de rendez-vous pour aider la réception à
    choisir un créneau : « Lun–Ven 08:00–17:00 » ou « En congé du … au … ».
    """
    from app.services import planning as planning_service

    out = {}
    today = date.today()
    for pr in practitioners:
        resume = planning_service.hours_summary(db, pr.user_id)
        leave = planning_service.user_on_leave(db, pr.user_id, today)
        if leave:
            out[pr.id] = (f"En congé du {leave.start_date.strftime('%d/%m/%Y')} "
                          f"au {leave.end_date.strftime('%d/%m/%Y')}")
        elif resume:
            out[pr.id] = resume
        else:
            out[pr.id] = "Aucun horaire défini"
    return out


@router.get("/agenda")
def agenda(request: Request, jour: str | None = None,
           praticien: int | None = None, vue: str = "jour",
           db: Session = Depends(get_db),
           user: User = Depends(login_required_redirect)):
    """Agenda du jour ou de la semaine, par praticien."""
    try:
        day = date.fromisoformat(jour) if jour else date.today()
    except ValueError:
        day = date.today()
    if vue == "semaine":
        from datetime import timedelta
        monday = day - timedelta(days=day.weekday())
        items = appt_service.week_agenda(db, monday, praticien)
    else:
        items = appt_service.day_agenda(db, day, praticien)
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "appointments.html", {
        "user": user, "items": items, "day": day, "vue": vue,
        "practitioners": practitioners, "praticien": praticien,
    })


@router.get("/agenda/mois")
def agenda_month(request: Request, annee: int | None = None,
                 mois: int | None = None, db: Session = Depends(get_db),
                 user: User = Depends(login_required_redirect)):
    """Calendrier mensuel : tous les RDV du mois, colorés par praticien."""
    today = date.today()
    year = annee or today.year
    month = mois or today.month
    if month < 1 or month > 12:
        month = today.month
    month_start = datetime(year, month, 1)
    month_end = month_start + timedelta(days=32)
    items = db.query(Appointment).filter(
        Appointment.archived.is_(False),
        Appointment.start_at >= month_start,
        Appointment.start_at < month_end,
    ).order_by(Appointment.start_at).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    cal = calendar.Calendar(firstweekday=0)
    weeks = cal.monthdayscalendar(year, month)
    by_day: dict[int, list] = {}
    for appt in items:
        by_day.setdefault(appt.start_at.day, []).append(appt)
    prev_month = (month_start - timedelta(days=1))
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    return render(request, db, "calendrier.html", {
        "user": user, "year": year, "month": month, "weeks": weeks,
        "by_day": by_day, "practitioners": practitioners,
        "prev_year": prev_month.year, "prev_month": prev_month.month,
        "next_year": next_month.year, "next_month": next_month.month,
    })


@router.get("/rendez-vous/nouveau")
def appointment_new(request: Request, patient_id: int | None = None,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin", "reception", "infirmier"))):
    """Formulaire de création d'un rendez-vous."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    return render(request, db, "appointment_form.html", {
        "user": user, "patients": patients, "practitioners": practitioners,
        "patient_id": patient_id, "error": None,
        "horaires": _horaires_praticiens(db, practitioners),
    })


@router.post("/rendez-vous")
async def appointment_create(request: Request, db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin", "reception", "infirmier")),
                             _: None = Depends(verify_csrf_token)):
    """Crée un RDV ; le chevauchement pour le même praticien est refusé."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    practitioners = db.query(Practitioner).filter(
        Practitioner.is_active.is_(True)).all()
    try:
        start = datetime.fromisoformat(str(form_data.get("start_at", "")))
        end = datetime.fromisoformat(str(form_data.get("end_at", "")))
        is_home = str(form_data.get("is_home_visit", "")) == "on"
        data = AppointmentCreate(
            patient_id=int(form_data.get("patient_id")),
            practitioner_id=int(form_data.get("practitioner_id")),
            start_at=start, end_at=end,
            reason=str(form_data.get("reason", "")).strip() or None,
            notes=str(form_data.get("notes", "")).strip() or None,
            is_home_visit=is_home,
            home_address=str(form_data.get("home_address", "")).strip() or None,
            travel_fee=int(form_data.get("travel_fee", 0) or 0) if is_home else 0,
        )
        appt_service.create_appointment(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "appointment_form.html", {
            "user": user, "patients": patients, "practitioners": practitioners,
            "patient_id": None, "error": msg,
            "horaires": _horaires_praticiens(db, practitioners),
        })
    return RedirectResponse(url="/agenda", status_code=303)


@router.post("/rendez-vous/{appt_id}/statut")
async def appointment_status(request: Request, appt_id: int,
                             db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin", "reception", "infirmier")),
                             _: None = Depends(verify_csrf_token)):
    """Change le statut d'un rendez-vous.

    Réservé aux rôles qui gèrent l'agenda (admin, réception, infirmier) :
    avant ce correctif, n'importe quel compte connecté (caissier, médecin)
    pouvait annuler ou terminer n'importe quel rendez-vous.
    """
    form_data = await request.form()
    new_status = str(form_data.get("status", ""))
    appt = db.query(Appointment).filter(Appointment.id == appt_id).first()
    if appt and new_status in ("planifie", "confirme", "en_cours", "termine", "annule", "absent"):
        was_active = appt.status in ("planifie", "confirme")
        appt_service.change_status(db, appt, new_status, user)
        if new_status == "annule" and was_active:
            # Un créneau vient de se libérer : proposer le premier de la
            # liste d'attente pour ce praticien.
            from urllib.parse import urlencode

            from app.services import liste_attente as liste_attente_service

            if liste_attente_service.first_for_practitioner(db, appt.practitioner_id):
                query = urlencode({
                    "praticien": appt.practitioner_id,
                    "creneau_debut": appt.start_at.isoformat(),
                    "creneau_fin": appt.end_at.isoformat(),
                })
                return RedirectResponse(url=f"/liste-attente?{query}", status_code=303)
    return RedirectResponse(url="/agenda", status_code=303)
