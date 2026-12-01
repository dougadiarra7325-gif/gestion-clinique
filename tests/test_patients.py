from conftest import csrf_token
"""Tests Patients : création, code auto, recherche, validation, archivage."""
from app.models import Patient


def test_create_patient(auth_client, db_session):
    """Création d'un patient : code PAT-000002 généré (PAT-000001 existe déjà)."""
    response = auth_client.post("/patients", data={"csrf_token": csrf_token(auth_client), 
        "first_name": "Moussa", "last_name": "Coulibaly", "sex": "M",
        "phone": "+223 76 00 11 22",
    })
    assert response.status_code == 200
    patient = db_session.query(Patient).filter(
        Patient.last_name == "Coulibaly").first()
    assert patient is not None
    assert patient.code == "PAT-000002"


def test_search_patient(auth_client):
    """Recherche par nom : le patient de démo est trouvé."""
    response = auth_client.get("/patients", params={"q": "Diarra"})
    assert response.status_code == 200
    assert "Diarra" in response.text
    response = auth_client.get("/patients", params={"q": "Inexistant"})
    assert "Aucun patient" in response.text


def test_create_patient_invalid_sex(auth_client):
    """Sexe invalide : le formulaire est réaffiché avec une erreur."""
    response = auth_client.post("/patients", data={"csrf_token": csrf_token(auth_client), 
        "first_name": "Test", "last_name": "Test", "sex": "X",
    })
    assert response.status_code == 200
    assert "Nouveau patient" in response.text


def test_create_patient_future_birth_date(auth_client):
    """Date de naissance dans le futur : refusée par la validation."""
    response = auth_client.post("/patients", data={"csrf_token": csrf_token(auth_client), 
        "first_name": "Test", "last_name": "Futur", "sex": "F",
        "birth_date": "2999-01-01",
    })
    assert response.status_code == 200
    assert "Nouveau patient" in response.text


def test_archive_patient(auth_client, db_session):
    """Archivage (soft delete) : le patient disparaît de la liste, pas de la base."""
    patient = db_session.query(Patient).first()
    response = auth_client.post(f"/patients/{patient.id}/archiver", data={"csrf_token": csrf_token(auth_client)})
    assert response.status_code == 200
    db_session.expire_all()
    assert db_session.get(Patient, patient.id).archived is True
    assert "Diarra" not in auth_client.get("/patients").text
