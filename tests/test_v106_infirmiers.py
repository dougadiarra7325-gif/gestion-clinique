"""Tests v1.0.6 — infirmiers + nom de l'admin modifiable + Supprimer
dans les Archives.

Règles d'Ibrahim (2026-12-02 06:55) :
- l'infirmier n'est pas forcément « Douga » (nom de démo modifiable) ;
- bouton « Nouvel infirmier » dans Réglages (Personnel) ;
- modifier le nom d'un infirmier (les soins gardent l'ancien nom) ;
- supprimer un infirmier (admin, confirmation, soins gardés avec le
  nom en texte, journalisé) ;
- l'admin change son propre nom (Mon compte) et celui des autres
  comptes (Comptes) ; le changement de mot de passe marche toujours ;
- Supprimer aussi dans la partie Archives (patients archivés).
"""
import json
from datetime import date

from conftest import csrf_token

from app.models import AuditLog, NursingCare, Patient, User
from app.security import hash_password


def _journal(db_session, action):
    db_session.expire_all()
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == action).order_by(AuditLog.id.desc()).first()
    assert entree is not None, f"aucune ligne de journal {action}"
    return entree


def _medecin_client(client):
    response = client.post("/login", data={
        "username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    return client


def _infirmier(db_session, username="douga", nom="Douga Diarra"):
    user = User(username=username, full_name=nom, role="infirmier",
                hashed_password=hash_password("Infirmier123!"))
    db_session.add(user)
    db_session.commit()
    return user


def _soin(db_session, infirmier, nom_infirmier="Douga Diarra"):
    soin = NursingCare(
        patient_id=1, care_type="pansement",
        scheduled_date=date(2026, 12, 2), status="fait",
        nurse=nom_infirmier, created_by=infirmier.id)
    db_session.add(soin)
    db_session.commit()
    return soin


# ------------------------------------------------------------------ Nouvel infirmier
def test_nouvel_infirmier_bout_en_bout(db_session, auth_client):
    """Inscription d'un infirmier : compte rôle infirmier, mot de passe
    temporaire affiché en grand, changement forcé à la 1re connexion."""
    response = auth_client.get("/admin/infirmiers/nouveau")
    assert response.status_code == 200
    assert "Nouvel infirmier" in response.text
    response = auth_client.post(
        "/admin/infirmiers/nouveau",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Aïcha Diarra", "username": "aicha",
              "email": "aicha@clinique.ml", "phone": "+223 70 00 00 02",
              "temp_password": "Temporaire1!"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "Temporaire1!" in response.text
    assert "main propre" in response.text
    db_session.expire_all()
    compte = db_session.query(User).filter(
        User.username == "aicha").first()
    assert compte is not None
    assert compte.role == "infirmier"
    assert compte.must_change_password is True
    assert compte.phone == "+223 70 00 00 02"
    _journal(db_session, "user.create")
    response = auth_client.post("/login", data={
        "username": "aicha", "password": "Temporaire1!"})
    assert response.status_code == 200
    assert "mot de passe" in response.text.lower()


def test_nouvel_infirmier_non_admin_refuse(client):
    """Un médecin ne peut pas inscrire un infirmier : redirigé."""
    medecin = _medecin_client(client)
    response = medecin.get("/admin/infirmiers/nouveau",
                           follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


# ------------------------------------------------------------------ Modifier le nom
def test_modifier_nom_infirmier_garde_soins(db_session, auth_client):
    """Renommer un infirmier : le nom change, ses soins gardent l'ancien
    nom en texte, journal écrit."""
    infirmier = _infirmier(db_session)
    soin = _soin(db_session, infirmier)
    response = auth_client.post(
        f"/admin/comptes/{infirmier.id}/modifier",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Aïcha Diarra",
              "email": "", "phone": "+223 70 00 00 02"},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(User, infirmier.id).full_name == "Aïcha Diarra"
    garde = db_session.get(NursingCare, soin.id)
    assert garde is not None
    assert garde.nurse == "Douga Diarra"
    _journal(db_session, "user.name_change")


def test_mon_compte_changer_nom_et_mot_de_passe(db_session, auth_client):
    """L'admin change son propre nom sur « Mon compte » ; le changement
    de mot de passe marche toujours ensuite."""
    response = auth_client.get("/mon-compte")
    assert response.status_code == 200
    assert "Changer mon nom" in response.text
    response = auth_client.post(
        "/mon-compte/nom",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Douga dit Ibrahim Diarra",
              "phone": "+223 73 25 58 73"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "Nom modifié" in response.text
    db_session.expire_all()
    assert db_session.get(User, 1).full_name == "Douga dit Ibrahim Diarra"
    assert db_session.get(User, 1).phone == "+223 73 25 58 73"
    _journal(db_session, "user.name_change")
    response = auth_client.post(
        "/mon-compte/mot-de-passe",
        data={"csrf_token": csrf_token(auth_client),
              "current_password": "Admin1234!",
              "new_password": "Nouveau1234!",
              "confirm_password": "Nouveau1234!"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "Mot de passe modifié" in response.text
    response = auth_client.post("/login", data={
        "username": "admin", "password": "Nouveau1234!"})
    assert response.status_code == 200


def test_admin_modifie_nom_autre_compte(db_session, auth_client):
    """L'admin modifie le nom d'un autre compte (Comptes)."""
    response = auth_client.get("/admin/comptes")
    assert f"/admin/comptes/2/modifier" in response.text
    response = auth_client.post(
        "/admin/comptes/2/modifier",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Dr Aminata Diallo",
              "email": "", "phone": ""},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(User, 2).full_name == "Dr Aminata Diallo"


# ------------------------------------------------------------------ Supprimer un infirmier
def test_supprimer_infirmier_garde_soins(db_session, auth_client):
    """Suppression d'un infirmier : compte supprimé, soins gardés avec
    le nom en texte, journal écrit."""
    infirmier = _infirmier(db_session)
    soin = _soin(db_session, infirmier)
    response = auth_client.get(f"/supprimer/infirmier/{infirmier.id}")
    assert response.status_code == 200
    assert "SUPPRIMÉS" in response.text
    assert "1 soin" in response.text
    response = auth_client.post(
        f"/supprimer/infirmier/{infirmier.id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    db_session.expire_all()
    assert db_session.get(User, infirmier.id) is None
    garde = db_session.get(NursingCare, soin.id)
    assert garde is not None
    assert garde.nurse == "Douga Diarra"
    entree = _journal(db_session, "infirmier.supprimer")
    assert "Douga Diarra" in json.loads(entree.details)["infirmier"]


def test_supprimer_infirmier_non_admin_refuse(db_session, client):
    """Un médecin ne peut pas supprimer un infirmier : redirigé."""
    infirmier = _infirmier(db_session)
    medecin = _medecin_client(client)
    response = medecin.get(f"/supprimer/infirmier/{infirmier.id}",
                           follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.get(User, infirmier.id) is not None


def test_supprimer_infirmier_mauvais_role_404(db_session, auth_client):
    """Supprimer un non-infirmier (ou son propre compte) par cette route :
    404, rien n'est effacé."""
    response = auth_client.get("/supprimer/infirmier/1",
                               follow_redirects=False)
    assert response.status_code == 404
    response = auth_client.post(
        "/supprimer/infirmier/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 404
    db_session.expire_all()
    assert db_session.get(User, 1) is not None


def test_personnel_infirmiers_visible_admin(db_session, auth_client):
    """La carte « Personnel — infirmiers » liste les infirmiers avec
    Modifier / Supprimer, et le bouton « Nouvel infirmier »."""
    _infirmier(db_session)
    response = auth_client.get("/admin")
    assert response.status_code == 200
    assert "Personnel — infirmiers" in response.text
    assert "Douga Diarra" in response.text
    assert "/admin/infirmiers/nouveau" in response.text


# ------------------------------------------------------------------ Supprimer dans les Archives
def test_supprimer_patient_archive(db_session, auth_client):
    """Un patient archivé se supprime depuis les Archives (cascade,
    journal) ; la confirmation ne propose pas de l'archiver à la place."""
    patient = db_session.get(Patient, 1)
    patient.archived = True
    db_session.commit()
    response = auth_client.get("/archives")
    assert response.status_code == 200
    assert "/supprimer/patient/1" in response.text
    response = auth_client.get("/supprimer/patient/1")
    assert response.status_code == 200
    assert "Archiver ce patient" not in response.text
    response = auth_client.post(
        "/supprimer/patient/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(Patient, 1) is None
    _journal(db_session, "patient.supprimer")
