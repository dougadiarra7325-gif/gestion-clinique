"""Tests v1.0.6 — « Supprimer tout » par partie + clôtures de caisse +
« Réinitialiser tout ».

Règles d'Ibrahim (2026-12-02 07:00) :
- chaque partie peut se vider entièrement (« Supprimer tout », admin,
  confirmation avec les nombres, cascade, journalisé) ;
- Caisse : l'historique des clôtures se supprime (par clôture + tout
  l'historique) ;
- Réglages : « Réinitialiser tout » — sauvegarde auto avant, toutes
  les données + réglages par défaut, compte admin gardé, une seule
  ligne de journal gardée.
"""
import json
from datetime import date
from pathlib import Path

import pytest

from conftest import csrf_token

from app.models import (
    Acte, AuditLog, CashClosing, Consultation, Patient, Practitioner,
    Setting, StaffLeave, StaffTask, User, WorkSchedule,
)
from app.services.demo_data import DEMO_AUTO_KEY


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


# ------------------------------------------------------------------ Supprimer tout par partie
def test_vider_partie_patients(db_session, auth_client):
    """« Supprimer tout » sur Patients : tous les patients partent
    (cascade), chacun journalisé + ligne de synthèse."""
    response = auth_client.get("/vider/patients")
    assert response.status_code == 200
    assert "Patients" in response.text
    response = auth_client.post(
        "/vider/patients",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/patients"
    db_session.expire_all()
    assert db_session.query(Patient).count() == 0
    _journal(db_session, "patient.supprimer")
    entree = _journal(db_session, "partie.vider")
    assert json.loads(entree.details)["partie"] == "Patients"


def test_vider_partie_inconnue_404(db_session, auth_client):
    """Partie inconnue : 404."""
    response = auth_client.get("/vider/inconnue", follow_redirects=False)
    assert response.status_code == 404
    response = auth_client.post(
        "/vider/inconnue",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 404


def test_vider_partie_vide_redirige(db_session, auth_client):
    """Partie déjà vide : la confirmation redirige vers la partie."""
    response = auth_client.get("/vider/consultations",
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/consultations"


def test_vider_partie_non_admin_refuse(db_session, client):
    """Un médecin ne peut pas vider une partie : redirigé, rien ne change."""
    medecin = _medecin_client(client)
    response = medecin.post(
        "/vider/patients",
        data={"csrf_token": csrf_token(medecin)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.query(Patient).count() == 1


def test_vider_partie_planning(db_session, auth_client):
    """« Supprimer tout » sur Planning : horaires + congés + tâches."""
    db_session.add(WorkSchedule(
        user_id=1, weekday=0, start_time="08:00", end_time="17:00"))
    db_session.add(StaffTask(
        title="Commander du stock", assigned_to_id=1,
        due_date=date(2026, 12, 3)))
    db_session.add(StaffLeave(
        user_id=1, start_date=date(2026, 12, 10),
        end_date=date(2026, 12, 12), kind="conge"))
    db_session.commit()
    response = auth_client.post(
        "/vider/planning",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(WorkSchedule).count() == 0
    assert db_session.query(StaffTask).count() == 0
    assert db_session.query(StaffLeave).count() == 0
    _journal(db_session, "partie.vider")


def test_vider_partie_medecins_garde_consultations(db_session, auth_client):
    """« Supprimer tout » sur Médecins : médecins supprimés vraiment,
    consultations gardées avec le nom en texte."""
    db_session.add(Consultation(
        patient_id=1, practitioner_id=1,
        motif="Fièvre", diagnosis="Paludisme simple"))
    db_session.commit()
    response = auth_client.post(
        "/vider/medecins",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Practitioner).count() == 0
    assert db_session.query(User).filter(
        User.username == "dr.test").first() is None
    gardee = db_session.query(Consultation).first()
    assert gardee is not None
    assert gardee.practitioner_name == "Dr Test"
    _journal(db_session, "medecin.supprimer")


def test_boutons_supprimer_tout_visibles_admin_seulement(
        db_session, auth_client):
    """Les boutons « Supprimer tout » n'apparaissent que pour l'admin."""
    _cloture(db_session, date(2026, 12, 1), 50000)
    for url in ("/patients", "/agenda", "/consultations",
                "/ordonnances", "/medecins", "/laboratoire",
                "/hospitalisation", "/facturation", "/pharmacie",
                "/fournisseurs", "/soins", "/forfaits", "/cloture"):
        response = auth_client.get(url)
        assert response.status_code == 200
        assert "/vider/" in response.text, url
    _medecin_client(auth_client)
    for url in ("/patients", "/consultations", "/medecins"):
        response = auth_client.get(url)
        assert "/vider/" not in response.text, url


# ------------------------------------------------------------------ Clôtures de caisse
def _cloture(db_session, jour, total):
    cloture = CashClosing(
        closing_date=jour, total=total, payments_count=2,
        by_method='{"especes": %d}' % total)
    db_session.add(cloture)
    db_session.commit()
    return cloture


def test_supprimer_cloture_individuelle(db_session, auth_client):
    """Supprimer une clôture : la ligne part, les autres restent, journal."""
    _cloture(db_session, date(2026, 12, 1), 50000)
    deuxieme = _cloture(db_session, date(2026, 11, 30), 30000)
    response = auth_client.get(f"/supprimer/cloture/{deuxieme.id}")
    assert response.status_code == 200
    assert "Clôture" in response.text
    response = auth_client.post(
        f"/supprimer/cloture/{deuxieme.id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/cloture"
    db_session.expire_all()
    assert db_session.get(CashClosing, deuxieme.id) is None
    assert db_session.query(CashClosing).count() == 1
    _journal(db_session, "cloture.supprimer")


def test_vider_caisse_historique(db_session, auth_client):
    """« Supprimer tout l'historique » : toutes les clôtures partent."""
    _cloture(db_session, date(2026, 12, 1), 50000)
    _cloture(db_session, date(2026, 11, 30), 30000)
    response = auth_client.get("/cloture")
    assert "/supprimer/cloture/" in response.text
    assert "/vider/caisse" in response.text
    response = auth_client.post(
        "/vider/caisse",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(CashClosing).count() == 0
    _journal(db_session, "cloture.supprimer")
    _journal(db_session, "partie.vider")


# ------------------------------------------------------------------ Réinitialiser tout
def test_reinitialiser_tout(db_session, auth_client, monkeypatch):
    """Réinitialisation complète : sauvegarde d'abord, puis tout est
    effacé (données, comptes non-admin, réglages), admin gardé, une
    seule ligne de journal gardée."""
    from app.services import reinitialisation as service

    faux_dossier = Path("/tmp/faux-sauvegarde-reinitialiser")
    monkeypatch.setattr(
        service.backup_service, "do_auto_backup",
        lambda: faux_dossier)
    monkeypatch.setattr(
        service.backup_service, "copy_backup_to_usb",
        lambda folder, usb_dir=None: None)
    db_session.add(Acte(label="Consultation", price=5000, active=True))
    db_session.add(Setting(key="clinic_name", value="Ma Clinique",
                           created_by=1))
    db_session.add(Setting(key=DEMO_AUTO_KEY, value="1", created_by=1))
    db_session.commit()
    response = auth_client.get("/admin/reinitialiser")
    assert response.status_code == 200
    assert "Réinitialiser tout" in response.text
    assert "patients" in response.text
    response = auth_client.post(
        "/admin/reinitialiser",
        data={"csrf_token": csrf_token(auth_client), "confirmer": "oui"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    db_session.expire_all()
    assert db_session.query(Patient).count() == 0
    assert db_session.query(Acte).count() == 0
    assert db_session.query(Consultation).count() == 0
    assert db_session.query(Practitioner).count() == 0
    assert db_session.query(User).filter(
        User.role != "admin").count() == 0
    admin = db_session.query(User).filter(
        User.username == "admin").first()
    assert admin is not None
    assert admin.is_active is True
    assert db_session.query(Setting).filter(
        Setting.key == "clinic_name").first() is None
    assert db_session.query(Setting).filter(
        Setting.key == DEMO_AUTO_KEY).first() is not None
    lignes = db_session.query(AuditLog).all()
    assert len(lignes) == 1
    assert lignes[0].action == "app.reinitialiser"
    assert "Application réinitialisée par" in lignes[0].details


def test_reinitialiser_sans_confirmation_ne_fait_rien(
        db_session, auth_client, monkeypatch):
    """Sans le champ de confirmation, rien n'est effacé."""
    from app.services import reinitialisation as service

    monkeypatch.setattr(
        service.backup_service, "do_auto_backup",
        lambda: (_ for _ in ()).throw(AssertionError(
            "pas de sauvegarde sans confirmation")))
    response = auth_client.post(
        "/admin/reinitialiser",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/reinitialiser"
    db_session.expire_all()
    assert db_session.query(Patient).count() == 1
