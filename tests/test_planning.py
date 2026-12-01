"""Tests Planning du personnel : horaires médecins, tableau hebdomadaire,
tâches du jour, congés / absences, et disponibilité des rendez-vous.

Règle de compatibilité : un médecin SANS aucun horaire défini reste
disponible à toute heure (ancien comportement) ; dès que l'admin définit
ses horaires, les rendez-vous hors horaires ou les jours de repos sont
refusés.
"""
from datetime import date, datetime, timedelta

from conftest import csrf_token

from app.models import (
    Practitioner, StaffLeave, StaffTask, User, WorkSchedule,
)
from app.security import hash_password
from app.services import planning as planning_service


def _user(db, username, full_name, role, password="Test1234!"):
    """Crée un utilisateur (sans changement de mot de passe forcé)."""
    user = User(username=username, full_name=full_name,
                hashed_password=hash_password(password), role=role)
    db.add(user)
    db.flush()
    return user


def _practitioner(db, user, speciality="Médecine générale"):
    pr = Practitioner(user_id=user.id, speciality=speciality, created_by=1)
    db.add(pr)
    db.flush()
    return pr


def _login(client, username, password="Test1234!"):
    response = client.post(
        "/login", data={"username": username, "password": password})
    assert response.status_code == 200
    return client


def _next(weekday):
    """Prochaine date avec ce jour de semaine (0=lundi … 6=dimanche)."""
    today = date.today()
    delta = (weekday - today.weekday()) % 7 or 7
    return today + timedelta(days=delta)


def _set_hours(client, user_id, start="08:00", end="17:00", off_days=(5, 6),
               sat=None):
    """Définit les horaires d'une personne via le formulaire (admin)."""
    data = {"csrf_token": csrf_token(client)}
    for weekday in range(7):
        if weekday == 5 and sat:
            data[f"start_{weekday}"] = sat[0]
            data[f"end_{weekday}"] = sat[1]
        elif weekday in off_days:
            data[f"off_{weekday}"] = "on"
        else:
            data[f"start_{weekday}"] = start
            data[f"end_{weekday}"] = end
    response = client.post(f"/planning/horaires/{user_id}", data=data)
    assert response.status_code == 200
    return response


def _rdv_payload(client, practitioner_id, day, hour=10, minutes=30):
    """Charge utile de RDV un jour donné à une heure donnée."""
    start = datetime.combine(day, datetime.min.time()).replace(hour=hour)
    return {
        "csrf_token": csrf_token(client),
        "patient_id": 1,
        "practitioner_id": practitioner_id,
        "start_at": start.isoformat(timespec="minutes"),
        "end_at": (start + timedelta(minutes=minutes)).isoformat(timespec="minutes"),
        "reason": "Consultation",
    }


def _doctor_user(db_session):
    """L'utilisateur médecin du jeu de test (dr.test, praticien id 1)."""
    return db_session.query(User).filter(User.username == "dr.test").first()


# ------------------------------------------------------------------ horaires

def test_horaires_form_admin(auth_client, db_session):
    """L'admin voit le formulaire des horaires (7 jours)."""
    doctor = _doctor_user(db_session)
    response = auth_client.get(f"/planning/horaires/{doctor.id}")
    assert response.status_code == 200
    assert "Horaires de Dr Test" in response.text
    for label in ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi",
                  "Samedi", "Dimanche"):
        assert label in response.text


def test_horaires_save_and_summary(auth_client, db_session):
    """Enregistrement des horaires : lignes en base + résumé groupé."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id, sat=("08:00", "12:00"))
    rows = db_session.query(WorkSchedule).filter(
        WorkSchedule.user_id == doctor.id).all()
    assert len(rows) == 7
    lundi = [r for r in rows if r.weekday == 0][0]
    assert lundi.start_time == "08:00" and lundi.end_time == "17:00"
    assert not lundi.is_off
    samedi = [r for r in rows if r.weekday == 5][0]
    assert samedi.start_time == "08:00" and samedi.end_time == "12:00"
    dimanche = [r for r in rows if r.weekday == 6][0]
    assert dimanche.is_off
    assert planning_service.hours_summary(db_session, doctor.id) == (
        "Lun–Ven 08:00–17:00, Sam 08:00–12:00")


def test_horaires_invalid_hours_refused(auth_client, db_session):
    """Départ avant arrivée : refusé, rien n'est enregistré."""
    doctor = _doctor_user(db_session)
    data = {"csrf_token": csrf_token(auth_client)}
    for weekday in range(7):
        data[f"start_{weekday}"] = "17:00"
        data[f"end_{weekday}"] = "08:00"
    response = auth_client.post(f"/planning/horaires/{doctor.id}", data=data)
    assert response.status_code == 200
    assert "après" in response.text
    assert db_session.query(WorkSchedule).filter(
        WorkSchedule.user_id == doctor.id).count() == 0


def test_horaires_refuse_autre_medecin(client, db_session):
    """Un médecin ne modifie pas les horaires d'un autre (ni de l'admin)."""
    _login(client, "dr.test", "Medecin123!")
    admin = db_session.query(User).filter(User.username == "admin").first()
    response = client.post(
        f"/planning/horaires/{admin.id}",
        data={"csrf_token": csrf_token(client), "start_0": "08:00",
              "end_0": "17:00"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert db_session.query(WorkSchedule).filter(
        WorkSchedule.user_id == admin.id).count() == 0


def test_horaires_lecture_seule_pour_soi(client, db_session):
    """Un médecin voit ses propres horaires, sans bouton d'enregistrement."""
    _login(client, "dr.test", "Medecin123!")
    doctor = _doctor_user(db_session)
    response = client.get(f"/planning/horaires/{doctor.id}")
    assert response.status_code == 200
    assert "Horaires de Dr Test" in response.text
    assert "Enregistrer les horaires" not in response.text


def test_horaires_sans_csrf_refuse(auth_client, db_session):
    """POST des horaires sans jeton CSRF : refusé, rien enregistré."""
    doctor = _doctor_user(db_session)
    response = auth_client.post(
        f"/planning/horaires/{doctor.id}",
        data={"start_0": "08:00", "end_0": "17:00"},
        follow_redirects=False)
    assert response.status_code == 303
    assert db_session.query(WorkSchedule).filter(
        WorkSchedule.user_id == doctor.id).count() == 0


# ------------------------------------------------------------- rendez-vous

def test_rdv_dans_horaires_accepte(auth_client, db_session):
    """RDV dans les heures du médecin : accepté."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id)
    monday = _next(0)
    response = auth_client.post(
        "/rendez-vous", data=_rdv_payload(auth_client, 1, monday, hour=10))
    assert response.status_code == 200
    assert "hors des heures" not in response.text


def test_rdv_hors_horaires_refuse(auth_client, db_session):
    """RDV à 19:00 alors que le médecin finit à 17:00 : refusé, message clair."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id)
    monday = _next(0)
    response = auth_client.post(
        "/rendez-vous", data=_rdv_payload(auth_client, 1, monday, hour=19))
    assert response.status_code == 200
    assert "hors des heures de consultation" in response.text
    assert "08:00–17:00" in response.text


def test_rdv_jour_repos_refuse(auth_client, db_session):
    """RDV un samedi, jour de repos du médecin : refusé."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id)
    saturday = _next(5)
    response = auth_client.post(
        "/rendez-vous", data=_rdv_payload(auth_client, 1, saturday, hour=10))
    assert "ne consulte pas le samedi" in response.text


def test_rdv_sans_horaires_definis_accepte(auth_client, db_session):
    """Médecin sans aucun horaire défini : ancien comportement, RDV à 21:00
    accepté (les horaires ne s'appliquent qu'une fois définis)."""
    user2 = _user(db_session, "dr.deux", "Dr Deux", "medecin")
    _practitioner(db_session, user2)
    db_session.commit()
    tomorrow = date.today() + timedelta(days=1)
    response = auth_client.post(
        "/rendez-vous",
        data=_rdv_payload(auth_client, 2, tomorrow, hour=21))
    assert response.status_code == 200
    assert "hors des heures" not in response.text


def test_rdv_formulaire_affiche_horaires(auth_client, db_session):
    """Le formulaire de RDV affiche les heures du médecin."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id)
    response = auth_client.get("/rendez-vous/nouveau")
    assert response.status_code == 200
    assert "08:00–17:00" in response.text


# --------------------------------------------------------- tableau hebdo

def test_tableau_admin_voit_tout(auth_client, db_session):
    """L'admin voit tout le personnel et les heures sur le tableau."""
    doctor = _doctor_user(db_session)
    _set_hours(auth_client, doctor.id)
    response = auth_client.get("/planning")
    assert response.status_code == 200
    assert "Planning du personnel" in response.text
    assert "Dr Test" in response.text
    assert "Administrateur" in response.text
    assert "08:00–17:00" in response.text
    assert "Repos" in response.text


def test_tableau_employe_voit_que_soi(client, db_session):
    """La secrétaire ne voit que sa propre ligne sur le tableau."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    _login(client, "reception")
    response = client.get("/planning")
    assert response.status_code == 200
    assert "Awa Traoré" in response.text
    assert "Dr Test" not in response.text
    assert "Administrateur" not in response.text


def test_menu_planning_present(auth_client):
    """Le menu contient le lien « Planning »."""
    response = auth_client.get("/")
    assert response.status_code == 200
    assert 'href="/planning"' in response.text


# ------------------------------------------------------------------ tâches

def test_tache_creer_et_cocher(auth_client, db_session, client):
    """L'admin crée une tâche pour la secrétaire ; elle la coche comme faite."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    today = date.today()
    response = auth_client.post("/planning/taches", data={
        "csrf_token": csrf_token(auth_client),
        "title": "Appeler les patients en attente",
        "description": "Rappeler la liste d'attente",
        "assigned_to_id": reception.id,
        "due_date": today.isoformat(),
    })
    assert response.status_code == 200
    task = db_session.query(StaffTask).first()
    assert task is not None
    assert task.status == "a_faire"
    assert task.assigned_to_id == reception.id
    # Vue gérant : 0/1 faite.
    response = auth_client.get("/planning/taches")
    assert "0/1" in response.text
    assert "Appeler les patients en attente" in response.text
    # La secrétaire coche sa tâche.
    _login(client, "reception")
    response = client.post(f"/planning/taches/{task.id}/faite", data={
        "csrf_token": csrf_token(client)})
    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.get(StaffTask, task.id).status == "faite"
    # Vue gérant (de nouveau en admin) : 1/1 faite.
    _login(client, "admin", "Admin1234!")
    response = auth_client.get("/planning/taches")
    assert "1/1" in response.text


def test_tache_refusee_pour_un_autre(client, db_session):
    """Un médecin ne peut pas cocher la tâche de quelqu'un d'autre."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    task = StaffTask(title="Accueil", assigned_to_id=reception.id,
                     due_date=date.today(), status="a_faire", created_by=1)
    db_session.add(task)
    db_session.commit()
    _login(client, "dr.test", "Medecin123!")
    response = client.post(f"/planning/taches/{task.id}/faite", data={
        "csrf_token": csrf_token(client)}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.get(StaffTask, task.id).status == "a_faire"


def test_tache_employe_que_pour_soi(client, db_session):
    """Un employé qui crée une tâche pour un autre : elle lui est attribuée
    à lui-même (le destinataire est forcé)."""
    admin = db_session.query(User).filter(User.username == "admin").first()
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    _login(client, "reception")
    client.post("/planning/taches", data={
        "csrf_token": csrf_token(client),
        "title": "Tâche détournée",
        "assigned_to_id": admin.id,
        "due_date": date.today().isoformat(),
    })
    task = db_session.query(StaffTask).first()
    assert task is not None
    assert task.assigned_to_id == reception.id


def test_tache_pour_un_jour_precis(auth_client, db_session):
    """Une tâche peut être créée pour un jour précis (pas seulement
    aujourd'hui)."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    friday = _next(4)
    auth_client.post("/planning/taches", data={
        "csrf_token": csrf_token(auth_client),
        "title": "Inventaire pharmacie",
        "assigned_to_id": reception.id,
        "due_date": friday.isoformat(),
    })
    task = db_session.query(StaffTask).first()
    assert task is not None
    assert task.due_date == friday
    response = auth_client.get(f"/planning/taches?jour={friday.isoformat()}")
    assert "Inventaire pharmacie" in response.text


# ------------------------------------------------------------------ congés

def test_conge_medecin_bloque_rdv_et_tableau(auth_client, db_session):
    """Un médecin en congé (module Planning) : RDV refusé, « Congé » sur le
    tableau hebdomadaire."""
    doctor = _doctor_user(db_session)
    monday = _next(0)
    # Congé à partir d'aujourd'hui (pour que le formulaire de RDV l'affiche)
    # et couvrant le lundi suivant (pour le refus de RDV et le tableau).
    response = auth_client.post("/planning/conges", data={
        "csrf_token": csrf_token(auth_client),
        "user_id": doctor.id,
        "start_date": date.today().isoformat(),
        "end_date": (monday + timedelta(days=2)).isoformat(),
        "kind": "conge",
        "reason": "Congés",
    })
    assert response.status_code == 200
    leave = db_session.query(StaffLeave).first()
    assert leave is not None
    assert leave.kind == "conge"
    # RDV pendant le congé : refusé.
    response = auth_client.post(
        "/rendez-vous", data=_rdv_payload(auth_client, 1, monday, hour=10))
    assert "en congé ce jour-là" in response.text
    # Tableau : « Congé » pour le médecin cette semaine-là.
    response = auth_client.get(f"/planning?semaine={monday.isoformat()}")
    assert "Congé" in response.text
    # Le formulaire de RDV affiche le congé.
    response = auth_client.get("/rendez-vous/nouveau")
    assert "En congé du" in response.text


def test_conge_praticien_existant_bloque_toujours(auth_client, db_session):
    """Un congé créé par l'ancien chemin (/medecins/conges) bloque toujours
    les rendez-vous."""
    from app.services import medecins as medecins_service
    from app.schemas import LeaveCreate

    monday = _next(0)
    medecins_service.add_leave(
        db_session,
        LeaveCreate(practitioner_id=1, start_date=monday,
                    end_date=monday, reason="Formation"),
        db_session.query(User).filter(User.username == "admin").first())
    response = auth_client.post(
        "/rendez-vous", data=_rdv_payload(auth_client, 1, monday, hour=10))
    assert "en congé ce jour-là" in response.text


def test_conge_employe_non_medecin(auth_client, db_session):
    """Un congé pour la secrétaire : enregistré, visible sur le tableau."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    monday = _next(0)
    auth_client.post("/planning/conges", data={
        "csrf_token": csrf_token(auth_client),
        "user_id": reception.id,
        "start_date": monday.isoformat(),
        "end_date": monday.isoformat(),
        "kind": "absence",
        "reason": "Maladie",
    })
    leave = db_session.query(StaffLeave).first()
    assert leave is not None and leave.kind == "absence"
    response = auth_client.get(f"/planning?semaine={monday.isoformat()}")
    assert "Congé" in response.text
    response = auth_client.get("/planning/conges")
    assert "Awa Traoré" in response.text
    assert "Absence" in response.text


def test_conge_dates_invalides_refuse(auth_client, db_session):
    """Fin avant début : refusé, aucun congé enregistré."""
    doctor = _doctor_user(db_session)
    monday = _next(0)
    response = auth_client.post("/planning/conges", data={
        "csrf_token": csrf_token(auth_client),
        "user_id": doctor.id,
        "start_date": monday.isoformat(),
        "end_date": (monday - timedelta(days=1)).isoformat(),
        "kind": "conge",
    })
    assert response.status_code == 200
    assert db_session.query(StaffLeave).count() == 0


def test_conge_suppression_admin_seulement(client, db_session, auth_client):
    """Suppression d'un congé : admin oui, employé non."""
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    leave = StaffLeave(user_id=reception.id, start_date=date.today(),
                       end_date=date.today(), kind="conge", created_by=1)
    db_session.add(leave)
    db_session.commit()
    _login(client, "reception")
    response = client.post(f"/planning/conges/{leave.id}/supprimer", data={
        "csrf_token": csrf_token(client)}, follow_redirects=False)
    assert response.status_code == 303
    assert db_session.query(StaffLeave).count() == 1
    _login(client, "admin", "Admin1234!")
    response = auth_client.post(f"/planning/conges/{leave.id}/supprimer",
                                data={"csrf_token": csrf_token(auth_client)})
    assert response.status_code == 200
    assert db_session.query(StaffLeave).count() == 0


def test_conge_employe_que_pour_soi(client, db_session):
    """Un employé qui déclare un congé pour un autre : il est enregistré
    pour lui-même."""
    admin = db_session.query(User).filter(User.username == "admin").first()
    reception = _user(db_session, "reception", "Awa Traoré", "reception")
    db_session.commit()
    _login(client, "reception")
    monday = _next(0)
    client.post("/planning/conges", data={
        "csrf_token": csrf_token(client),
        "user_id": admin.id,
        "start_date": monday.isoformat(),
        "end_date": monday.isoformat(),
        "kind": "conge",
    })
    leave = db_session.query(StaffLeave).first()
    assert leave is not None
    assert leave.user_id == reception.id
