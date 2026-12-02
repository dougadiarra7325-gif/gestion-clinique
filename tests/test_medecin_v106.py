"""Tests v1.0.6 — médecins : suppression RÉELLE + « Nouveau médecin ».

Règles d'Ibrahim (2026-12-02 06:50) :
- supprimer un médecin le SUPPRIME vraiment (praticien + compte),
  comme un patient — fin de la désactivation (v1.0.5) ;
- ses consultations, ordonnances, avis et rendez-vous passés RESTENT
  dans les dossiers des patients (nom du médecin gardé en texte) ;
- ses rendez-vous à venir sont annulés et listés dans la confirmation ;
- bouton « Nouveau médecin » : compte + fiche praticien en une fois,
  mot de passe temporaire affiché en grand.
"""
import json
from datetime import datetime, timedelta

from conftest import csrf_token

from app.models import (
    Appointment, AuditLog, Consultation, Practitioner, Prescription,
    User,
)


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


# ------------------------------------------------------------------ Nouveau médecin
def test_nouveau_medecin_bout_en_bout(db_session, auth_client):
    """Inscription d'un médecin : compte + fiche, mot de passe temporaire
    affiché en grand, changement de mot de passe forcé à la 1re connexion."""
    response = auth_client.get("/medecins/nouveau")
    assert response.status_code == 200
    assert "Nouveau médecin" in response.text
    response = auth_client.post(
        "/medecins/nouveau",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Mariam Traoré",
              "username": "dr.traore",
              "email": "mariam@clinique.ml",
              "phone": "+223 70 00 00 01",
              "speciality": "Pédiatrie",
              "order_number": "ORD-2026-001",
              "temp_password": "Temporaire1!"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "Temporaire1!" in response.text
    assert "main propre" in response.text
    db_session.expire_all()
    compte = db_session.query(User).filter(
        User.username == "dr.traore").first()
    assert compte is not None
    assert compte.role == "medecin"
    assert compte.full_name == "Mariam Traoré"
    assert compte.email == "mariam@clinique.ml"
    assert compte.must_change_password is True
    praticien = db_session.query(Practitioner).filter(
        Practitioner.user_id == compte.id).first()
    assert praticien is not None
    assert praticien.speciality == "Pédiatrie"
    assert praticien.order_number == "ORD-2026-001"
    assert praticien.phone == "+223 70 00 00 01"
    _journal(db_session, "practitioner.create")
    # Le nouveau médecin se connecte : changement de mot de passe forcé.
    response = auth_client.post("/login", data={
        "username": "dr.traore", "password": "Temporaire1!"})
    assert response.status_code == 200
    assert "mot de passe" in response.text.lower()


def test_nouveau_medecin_erreurs(db_session, auth_client):
    """Nom d'utilisateur déjà pris / mot de passe trop court : refusé."""
    response = auth_client.post(
        "/medecins/nouveau",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Copie", "username": "dr.test",
              "email": "", "phone": "", "speciality": "Pédiatrie",
              "order_number": "", "temp_password": "Temporaire1!"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "existe déjà" in response.text
    response = auth_client.post(
        "/medecins/nouveau",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Copie", "username": "dr.copie",
              "email": "", "phone": "", "speciality": "Pédiatrie",
              "order_number": "", "temp_password": "court"},
        follow_redirects=False)
    assert response.status_code == 200
    assert "8 caractères" in response.text


def test_nouveau_medecin_non_admin_refuse(client):
    """Un médecin ne peut pas inscrire un médecin : redirigé."""
    medecin = _medecin_client(client)
    response = medecin.get("/medecins/nouveau", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


# ------------------------------------------------------------------ Suppression réelle
def test_supprimer_medecin_rdv_futurs_listes_et_annules(
        db_session, auth_client):
    """Confirmation liste les RDV à venir ; après suppression : praticien
    + compte partis, RDV futurs annulés, passé + consultation +
    ordonnance gardés avec le nom du médecin."""
    futur = Appointment(
        patient_id=1, practitioner_id=1,
        start_at=datetime.now() + timedelta(days=2),
        end_at=datetime.now() + timedelta(days=2, minutes=30),
        status="planifie")
    passe = Appointment(
        patient_id=1, practitioner_id=1,
        start_at=datetime(2026, 12, 1, 9, 0),
        end_at=datetime(2026, 12, 1, 9, 30), status="termine")
    db_session.add_all([futur, passe])
    db_session.flush()
    consultation = Consultation(
        patient_id=1, practitioner_id=1, appointment_id=passe.id,
        motif="Fièvre", diagnosis="Paludisme simple")
    db_session.add(consultation)
    db_session.flush()
    ordonnance = Prescription(
        patient_id=1, practitioner_id=1, consultation_id=consultation.id,
        number="ORD-TEST-106", status="validee")
    db_session.add(ordonnance)
    db_session.commit()
    futur_id, passe_id = futur.id, passe.id
    consultation_id, ordonnance_id = consultation.id, ordonnance.id

    response = auth_client.get("/supprimer/medecin/1")
    assert response.status_code == 200
    assert "SUPPRIMÉS" in response.text
    assert "à venir" in response.text
    response = auth_client.post(
        "/supprimer/medecin/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/medecins"
    db_session.expire_all()
    assert db_session.get(Practitioner, 1) is None
    assert db_session.query(User).filter(
        User.username == "dr.test").first() is None
    assert db_session.get(Appointment, futur_id) is None
    garde = db_session.get(Appointment, passe_id)
    assert garde is not None
    assert garde.practitioner_id is None
    assert garde.practitioner_name == "Dr Test"
    gardee = db_session.get(Consultation, consultation_id)
    assert gardee is not None
    assert gardee.practitioner_name == "Dr Test"
    gardee_ord = db_session.get(Prescription, ordonnance_id)
    assert gardee_ord is not None
    assert gardee_ord.practitioner_name == "Dr Test"
    entree = _journal(db_session, "medecin.supprimer")
    details = json.loads(entree.details)
    assert "Dr Test" in details["medecin"]
    assert details["rendez_vous_annules"] == 1


def test_supprimer_medecin_non_admin_refuse(db_session, client):
    """Un médecin ne peut pas supprimer un médecin : redirigé, rien
    n'est effacé."""
    medecin = _medecin_client(client)
    response = medecin.get("/supprimer/medecin/1", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    response = medecin.post(
        "/supprimer/medecin/1",
        data={"csrf_token": csrf_token(medecin)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.get(Practitioner, 1) is not None


def test_bouton_nouveau_medecin_visible_admin_seulement(
        db_session, auth_client):
    """Le bouton « Nouveau médecin » n'apparaît que pour l'admin."""
    response = auth_client.get("/medecins")
    assert response.status_code == 200
    assert "/medecins/nouveau" in response.text
    _medecin_client(auth_client)
    response = auth_client.get("/medecins")
    assert response.status_code == 200
    assert "/medecins/nouveau" not in response.text
