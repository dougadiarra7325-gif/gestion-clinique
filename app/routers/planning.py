"""Routes Planning : tableau hebdomadaire, horaires, tâches du jour, congés.

- Le tableau hebdomadaire montre tout le personnel à l'admin / gérant ;
  un employé ne voit que sa propre ligne.
- Les horaires sont modifiables par l'admin seulement.
- Les tâches sont créées par l'admin pour n'importe qui, ou par un
  employé pour lui-même ; cochées par la personne concernée ou l'admin.
- Les congés / absences sont enregistrés par l'admin pour n'importe qui,
  ou par un employé pour lui-même ; supprimés par l'admin seulement.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import StaffLeave, StaffTask, User, WEEKDAY_LABELS
from app.schemas import StaffLeaveCreate, StaffTaskCreate
from app.services import planning as planning_service
from app.ui import render

router = APIRouter()


def _monday(day: date) -> date:
    """Lundi de la semaine du jour donné."""
    return day - timedelta(days=day.weekday())


def _is_admin(user: User) -> bool:
    return user.role == "admin"


@router.get("/planning")
def planning_board(request: Request, semaine: str | None = None,
                   db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Tableau hebdomadaire (lundi–dimanche) : qui est présent et quand."""
    try:
        day = date.fromisoformat(semaine) if semaine else date.today()
    except ValueError:
        day = date.today()
    monday = _monday(day)
    if _is_admin(user):
        board = planning_service.week_board(db, monday)
    else:
        board = planning_service.week_board(db, monday, user_ids=[user.id])
    return render(request, db, "planning.html", {
        "user": user, "board": board, "monday": monday,
        "prev_week": monday - timedelta(days=7),
        "next_week": monday + timedelta(days=7),
        "days": [(monday + timedelta(days=i)) for i in range(7)],
        "is_admin": _is_admin(user),
    })


@router.get("/planning/horaires/{user_id}")
def horaires_form(request: Request, user_id: int,
                  db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Formulaire des horaires d'une personne (7 jours).

    L'admin modifie n'importe qui ; un employé ne voit que les siens,
    en lecture seule.
    """
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if not _is_admin(user) and user.id != user_id:
        raise HTTPException(status_code=403, detail="Accès refusé")
    schedules = planning_service.get_schedules(db, user_id)
    return render(request, db, "planning_horaires.html", {
        "user": user, "target": target, "schedules": schedules,
        "weekdays": WEEKDAY_LABELS, "is_admin": _is_admin(user),
        "error": None,
    })


@router.post("/planning/horaires/{user_id}")
async def horaires_save(request: Request, user_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin")),
                        _: None = Depends(verify_csrf_token)):
    """Enregistre les horaires d'une personne (admin seulement)."""
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    form_data = await request.form()
    days = []
    for weekday, _label in WEEKDAY_LABELS:
        days.append({
            "weekday": weekday,
            "is_off": str(form_data.get(f"off_{weekday}", "")) == "on",
            "start_time": str(form_data.get(f"start_{weekday}", "")).strip() or None,
            "end_time": str(form_data.get(f"end_{weekday}", "")).strip() or None,
        })
    try:
        planning_service.save_schedules(db, user, user_id, days)
    except ValueError as exc:
        schedules = planning_service.get_schedules(db, user_id)
        return render(request, db, "planning_horaires.html", {
            "user": user, "target": target, "schedules": schedules,
            "weekdays": WEEKDAY_LABELS, "is_admin": True, "error": str(exc),
        })
    return RedirectResponse(url="/planning", status_code=303)


@router.get("/planning/taches")
def taches_page(request: Request, jour: str | None = None,
                db: Session = Depends(get_db),
                user: User = Depends(login_required_redirect)):
    """Tâches du jour : les miennes, ou toutes pour l'admin (vue gérant)."""
    try:
        day = date.fromisoformat(jour) if jour else date.today()
    except ValueError:
        day = date.today()
    if _is_admin(user):
        tasks = planning_service.list_tasks(db, day)
        people = db.query(User).filter(User.is_active.is_(True)).order_by(
            User.full_name).all()
    else:
        tasks = planning_service.list_tasks(db, day, user_id=user.id)
        people = [user]
    done = sum(1 for t in tasks if t.status == "faite")
    return render(request, db, "planning_taches.html", {
        "user": user, "tasks": tasks, "day": day, "people": people,
        "is_admin": _is_admin(user), "done": done, "total": len(tasks),
        "error": None, "prev_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1),
    })


@router.post("/planning/taches")
async def tache_create(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect),
                       _: None = Depends(verify_csrf_token)):
    """Crée une tâche pour aujourd'hui ou un jour précis.

    L'admin attribue à n'importe qui ; un employé ne crée que pour
    lui-même (le destinataire est forcé à son propre compte).
    """
    form_data = await request.form()
    assigned_to = int(form_data.get("assigned_to_id") or user.id)
    if not _is_admin(user):
        assigned_to = user.id
    try:
        due = date.fromisoformat(str(form_data.get("due_date", "")))
        data = StaffTaskCreate(
            title=str(form_data.get("title", "")).strip(),
            description=str(form_data.get("description", "")).strip() or None,
            assigned_to_id=assigned_to, due_date=due,
        )
        planning_service.create_task(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        day = date.today()
        tasks = planning_service.list_tasks(
            db, day, user_id=None if _is_admin(user) else user.id)
        people = db.query(User).filter(User.is_active.is_(True)).order_by(
            User.full_name).all() if _is_admin(user) else [user]
        done = sum(1 for t in tasks if t.status == "faite")
        return render(request, db, "planning_taches.html", {
            "user": user, "tasks": tasks, "day": day, "people": people,
            "is_admin": _is_admin(user), "done": done, "total": len(tasks),
            "error": msg, "prev_day": day - timedelta(days=1),
            "next_day": day + timedelta(days=1),
        })
    return RedirectResponse(url=f"/planning/taches?jour={due.isoformat()}",
                            status_code=303)


@router.post("/planning/taches/{task_id}/faite")
def tache_toggle(request: Request, task_id: int,
                 db: Session = Depends(get_db),
                 user: User = Depends(login_required_redirect),
                 _: None = Depends(verify_csrf_token)):
    """Coche (ou décoche) une tâche comme faite.

    Réservé à la personne concernée ou à l'admin.
    """
    task = db.get(StaffTask, task_id)
    if task:
        if not _is_admin(user) and task.assigned_to_id != user.id:
            raise HTTPException(status_code=403, detail="Accès refusé")
        planning_service.toggle_task_done(db, task, user)
    return RedirectResponse(
        url=f"/planning/taches?jour={task.due_date.isoformat() if task else date.today().isoformat()}",
        status_code=303)


@router.get("/planning/conges")
def conges_page(request: Request, db: Session = Depends(get_db),
                user: User = Depends(login_required_redirect)):
    """Congés et absences : les miens, ou tous pour l'admin."""
    if _is_admin(user):
        leaves = planning_service.list_leaves(db)
        people = db.query(User).filter(User.is_active.is_(True)).order_by(
            User.full_name).all()
    else:
        leaves = planning_service.list_leaves(db, user_id=user.id)
        people = [user]
    return render(request, db, "planning_conges.html", {
        "user": user, "leaves": leaves, "people": people,
        "is_admin": _is_admin(user), "error": None,
    })


@router.post("/planning/conges")
async def conge_create(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect),
                       _: None = Depends(verify_csrf_token)):
    """Enregistre un congé ou une absence.

    L'admin l'enregistre pour n'importe qui ; un employé seulement
    pour lui-même.
    """
    form_data = await request.form()
    target_id = int(form_data.get("user_id") or user.id)
    if not _is_admin(user):
        target_id = user.id
    try:
        data = StaffLeaveCreate(
            user_id=target_id,
            start_date=date.fromisoformat(str(form_data.get("start_date", ""))),
            end_date=date.fromisoformat(str(form_data.get("end_date", ""))),
            kind=str(form_data.get("kind", "conge")),
            reason=str(form_data.get("reason", "")).strip() or None,
        )
        planning_service.create_leave(db, data, user)
    except (ValidationError, ValueError, TypeError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        leaves = planning_service.list_leaves(
            db, user_id=None if _is_admin(user) else user.id)
        people = db.query(User).filter(User.is_active.is_(True)).order_by(
            User.full_name).all() if _is_admin(user) else [user]
        return render(request, db, "planning_conges.html", {
            "user": user, "leaves": leaves, "people": people,
            "is_admin": _is_admin(user), "error": msg,
        })
    return RedirectResponse(url="/planning/conges", status_code=303)


@router.post("/planning/conges/{leave_id}/supprimer")
def conge_delete(request: Request, leave_id: int,
                 db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin")),
                 _: None = Depends(verify_csrf_token)):
    """Supprime un congé / une absence (admin seulement)."""
    leave = db.get(StaffLeave, leave_id)
    if leave:
        planning_service.delete_leave(db, leave, user)
    return RedirectResponse(url="/planning/conges", status_code=303)
