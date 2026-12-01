"""Service Planning : horaires de travail, tâches du jour, congés du personnel.

- Horaires : une ligne par (utilisateur, jour de semaine). Pour un médecin,
  les rendez-vous ne peuvent être pris que dans ces heures — mais seulement
  quand au moins une ligne existe pour lui : sans aucun horaire défini,
  l'ancien comportement est gardé (disponible à toute heure, sauf congé).
- Tâches : attribuées à une personne pour un jour précis, cochées quand
  c'est fait.
- Congés / absences : pour tout employé ; un médecin en congé n'apparaît
  plus comme disponible pour les rendez-vous (vérifié avec les congés
  praticiens existants) et apparaît « en congé » sur le tableau.
"""
import re
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import (
    Practitioner, StaffLeave, StaffTask, User, WEEKDAY_LABELS, WorkSchedule,
)
from app.schemas import StaffLeaveCreate, StaffTaskCreate

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

ROLE_LABELS = {
    "admin": "Administrateur",
    "medecin": "Médecin",
    "infirmier": "Infirmier",
    "reception": "Réception / Secrétaire",
    "caissier": "Caissier",
}


def role_label(role: str) -> str:
    """Libellé français d'un rôle."""
    return ROLE_LABELS.get(role, role)


# ---------------------------------------------------------------- horaires

def get_schedules(db: Session, user_id: int) -> dict[int, WorkSchedule | None]:
    """Horaires d'un utilisateur, par jour de semaine (0=lundi … 6=dimanche)."""
    rows = db.query(WorkSchedule).filter(
        WorkSchedule.user_id == user_id).all()
    out: dict[int, WorkSchedule | None] = {w: None for w, _ in WEEKDAY_LABELS}
    for row in rows:
        out[row.weekday] = row
    return out


def _parse_time(value: str | None) -> time | None:
    """« 08:00 » -> time(8, 0) ; None / invalide -> None."""
    if not value or not TIME_RE.match(value.strip()):
        return None
    hour, minute = value.strip().split(":")
    return time(int(hour), int(minute))


def save_schedules(db: Session, user: User, target_user_id: int,
                   days: list[dict]) -> None:
    """Remplace les horaires d'un utilisateur (7 lignes, une par jour).

    days : liste de dicts {weekday, is_off, start_time, end_time}.
    Un jour de repos n'a pas d'heures ; sinon début < fin est exigé.
    """
    target = db.get(User, target_user_id)
    if not target:
        raise ValueError("Utilisateur introuvable.")
    for day in days:
        weekday = int(day["weekday"])
        if weekday < 0 or weekday > 6:
            raise ValueError("Jour de semaine invalide.")
        if day.get("is_off"):
            continue
        start = _parse_time(day.get("start_time"))
        end = _parse_time(day.get("end_time"))
        if not start or not end:
            raise ValueError(
                "Heures invalides : utilisez le format HH:MM (ex : 08:00).")
        if start >= end:
            raise ValueError(
                "L'heure de départ doit être après l'heure d'arrivée.")
    db.query(WorkSchedule).filter(
        WorkSchedule.user_id == target_user_id).delete()
    for day in days:
        if day.get("is_off"):
            row = WorkSchedule(user_id=target_user_id, weekday=int(day["weekday"]),
                               start_time=None, end_time=None, is_off=True,
                               created_by=user.id)
        else:
            row = WorkSchedule(user_id=target_user_id, weekday=int(day["weekday"]),
                               start_time=day["start_time"].strip(),
                               end_time=day["end_time"].strip(), is_off=False,
                               created_by=user.id)
        db.add(row)
    log_action(db, user, "planning.horaires", "user", target_user_id,
               {"nom": target.full_name})
    db.commit()


def _group_hours(rows: dict[int, WorkSchedule | None]) -> list[tuple[list[int], str]]:
    """Regroupe les jours consécutifs avec les mêmes heures.

    Retourne [(jours, « 08:00–17:00 »), …] — les jours de repos et les jours
    sans horaire sont exclus.
    """
    groups: list[tuple[list[int], str]] = []
    for weekday, _ in WEEKDAY_LABELS:
        row = rows.get(weekday)
        if not row or row.is_off or not row.start_time or not row.end_time:
            continue
        label = f"{row.start_time}–{row.end_time}"
        if groups and groups[-1][1] == label and groups[-1][0][-1] == weekday - 1:
            groups[-1][0].append(weekday)
        else:
            groups.append(([weekday], label))
    return groups


def _days_label(days: list[int]) -> str:
    """[0, 1, 2] -> « Lun–Mer » ; [5] -> « Sam » ; [0..4] -> « Lun–Ven »."""
    short = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
    if len(days) == 1:
        return short[days[0]]
    if len(days) == 7:
        return "Tous les jours"
    return f"{short[days[0]]}–{short[days[-1]]}"


def hours_summary(db: Session, user_id: int) -> str:
    """Résumé des horaires : « Lun–Ven 08:00–17:00, Sam 08:00–12:00 ».

    Chaîne vide quand aucun horaire n'est défini.
    """
    rows = get_schedules(db, user_id)
    parts = [f"{_days_label(days)} {label}"
             for days, label in _group_hours(rows)]
    return ", ".join(parts)


# ---------------------------------------------------------------- congés

def user_on_leave(db: Session, user_id: int, day: date) -> StaffLeave | None:
    """Congé / absence d'un employé ce jour-là (congés personnel ou praticien).

    Vérifie les deux tables : les congés du module Planning (staff_leaves)
    et les congés praticiens existants (practitioner_leaves), pour que les
    deux chemins bloquent les rendez-vous et s'affichent sur le tableau.
    """
    leave = db.query(StaffLeave).filter(
        StaffLeave.user_id == user_id,
        StaffLeave.start_date <= day,
        StaffLeave.end_date >= day,
    ).first()
    if leave:
        return leave
    practitioner = db.query(Practitioner).filter(
        Practitioner.user_id == user_id).first()
    if practitioner:
        from app.services.medecins import is_on_leave

        if is_on_leave(db, practitioner.id, day):
            # Renvoie un objet compatible (même champs utilisés par l'affichage).
            return StaffLeave(user_id=user_id, start_date=day, end_date=day,
                              kind="conge", reason="Congé")
    return None


def list_leaves(db: Session, user_id: int | None = None) -> list[StaffLeave]:
    """Congés / absences (d'un employé si précisé), les plus récents d'abord."""
    q = db.query(StaffLeave).order_by(StaffLeave.start_date.desc())
    if user_id:
        q = q.filter(StaffLeave.user_id == user_id)
    return q.all()


def create_leave(db: Session, data: StaffLeaveCreate, user: User) -> StaffLeave:
    """Enregistre un congé ou une absence pour un employé."""
    target = db.get(User, data.user_id)
    if not target:
        raise ValueError("Utilisateur introuvable.")
    leave = StaffLeave(user_id=data.user_id, start_date=data.start_date,
                       end_date=data.end_date, kind=data.kind,
                       reason=data.reason, created_by=user.id)
    db.add(leave)
    db.flush()
    log_action(db, user, "planning.conge", "staff_leave", leave.id,
               {"nom": target.full_name, "type": data.kind,
                "du": str(data.start_date), "au": str(data.end_date)})
    db.commit()
    db.refresh(leave)
    return leave


def delete_leave(db: Session, leave: StaffLeave, user: User) -> None:
    """Supprime un congé / une absence (admin seulement, contrôlé par la route)."""
    target = db.get(User, leave.user_id)
    db.delete(leave)
    log_action(db, user, "planning.conge_supprime", "staff_leave", leave.id,
               {"nom": target.full_name if target else "",
                "du": str(leave.start_date), "au": str(leave.end_date)})
    db.commit()


# ---------------------------------------------------------------- tâches

def list_tasks(db: Session, day: date, user_id: int | None = None) -> list[StaffTask]:
    """Tâches d'un jour (d'une personne si précisée), par personne puis titre."""
    q = db.query(StaffTask).filter(StaffTask.due_date == day)
    if user_id:
        q = q.filter(StaffTask.assigned_to_id == user_id)
    return q.order_by(StaffTask.assigned_to_id, StaffTask.title).all()


def create_task(db: Session, data: StaffTaskCreate, user: User) -> StaffTask:
    """Crée une tâche pour un employé, pour aujourd'hui ou un jour précis."""
    target = db.get(User, data.assigned_to_id)
    if not target:
        raise ValueError("Utilisateur introuvable.")
    task = StaffTask(title=data.title.strip(), description=data.description,
                     assigned_to_id=data.assigned_to_id, due_date=data.due_date,
                     status="a_faire", created_by=user.id)
    db.add(task)
    db.flush()
    log_action(db, user, "planning.tache", "staff_task", task.id,
               {"nom": target.full_name, "titre": task.title,
                "pour": str(data.due_date)})
    db.commit()
    db.refresh(task)
    return task


def toggle_task_done(db: Session, task: StaffTask, user: User) -> None:
    """Marque une tâche faite (ou la remet à faire).

    Réservé à la personne concernée ou à l'admin — contrôlé par la route.
    """
    if task.status == "faite":
        task.status = "a_faire"
        task.done_at = None
        log_action(db, user, "planning.tache_reouverte", "staff_task", task.id,
                   {"titre": task.title})
    else:
        task.status = "faite"
        task.done_at = datetime.now()
        log_action(db, user, "planning.tache_faite", "staff_task", task.id,
                   {"titre": task.title})
    db.commit()


# ------------------------------------------------------- disponibilité RDV

def doctor_availability(db: Session, practitioner_id: int,
                         start_at: datetime, end_at: datetime) -> str | None:
    """Vérifie qu'un rendez-vous est possible pour un praticien.

    Retourne None si c'est possible, sinon le message clair du refus :
    praticien inactif, en congé, jour de repos, ou hors de ses heures.
    Sans aucun horaire défini pour le médecin, les heures ne sont pas
    vérifiées (ancien comportement gardé).
    """
    practitioner = db.get(Practitioner, practitioner_id)
    if not practitioner:
        return "Praticien introuvable."
    if not practitioner.is_active:
        return "Ce praticien n'est plus actif."
    day = start_at.date()
    if user_on_leave(db, practitioner.user_id, day):
        return "Ce praticien est en congé ce jour-là."
    rows = get_schedules(db, practitioner.user_id)
    if not any(rows.values()):
        return None  # Aucun horaire défini : disponible à toute heure.
    row = rows.get(day.weekday())
    if not row or row.is_off or not row.start_time or not row.end_time:
        from app.models import WEEKDAY_NAMES

        return (f"Ce praticien ne consulte pas le "
                f"{WEEKDAY_NAMES[day.weekday()].lower()} (jour de repos).")
    start = _parse_time(row.start_time)
    end = _parse_time(row.end_time)
    if not start or not end:
        return None
    if start_at.time() < start or end_at.time() > end:
        return (f"Ce rendez-vous est hors des heures de consultation du "
                f"praticien ({row.start_time}–{row.end_time}).")
    return None


# ---------------------------------------------------------- tableau hebdo

def week_board(db: Session, monday: date,
               user_ids: list[int] | None = None) -> list[dict]:
    """Tableau hebdomadaire : une ligne par personne, une colonne par jour.

    Chaque case vaut « 08:00–17:00 » (heures), « Repos », « Congé » ou « — »
    (aucun horaire défini). Les congés priment sur les heures.
    """
    q = db.query(User).filter(User.is_active.is_(True)).order_by(User.full_name)
    if user_ids is not None:
        q = q.filter(User.id.in_(user_ids))
    board = []
    for person in q.all():
        schedules = get_schedules(db, person.id)
        cells = []
        for offset in range(7):
            day = monday + timedelta(days=offset)
            if user_on_leave(db, person.id, day):
                cells.append({"date": day, "texte": "Congé", "classe": "conge"})
                continue
            row = schedules.get(day.weekday())
            if not row:
                cells.append({"date": day, "texte": "—", "classe": "vide"})
            elif row.is_off or not row.start_time or not row.end_time:
                cells.append({"date": day, "texte": "Repos", "classe": "repos"})
            else:
                cells.append({"date": day,
                              "texte": f"{row.start_time}–{row.end_time}",
                              "classe": "heures"})
        board.append({"personne": person, "cellules": cells})
    return board
