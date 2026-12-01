"""Tests Sexe du patient : « Enfant (garçon) » et « Enfant (fille) ».

- Le formulaire propose 4 choix : Homme, Femme, Enfant (garçon), Enfant (fille).
- Création d'un enfant garçon et d'une enfant fille via le formulaire ;
  la valeur enregistrée distingue garçon (EG) et fille (EF).
- Modification d'un patient vers ces valeurs via le formulaire de modification.
- Une valeur de sexe invalide est refusée (formulaire réaffiché, rien enregistré).
- La fiche patient affiche le bon libellé ; les anciens « Homme » / « Femme »
  restent valides.
"""
import pytest
from pydantic import ValidationError

from conftest import csrf_token

from app.models import SEX_LABELS, Patient, User
from app.schemas import PatientCreate
from app.services import patients as patients_service


def _admin(db_session):
    return db_session.query(User).filter(User.username == "admin").first()


def _creer_par_formulaire(auth_client, first, last, sex):
    """Crée un patient via le formulaire ; renvoie la page de détail (redirection suivie)."""
    response = auth_client.post("/patients", data={
        "csrf_token": csrf_token(auth_client),
        "first_name": first, "last_name": last, "sex": sex,
    })
    assert response.status_code == 200
    return response


def test_formulaire_propose_quatre_choix(auth_client):
    """Le formulaire de création propose Homme / Femme / Enfant (garçon) / Enfant (fille)."""
    response = auth_client.get("/patients/nouveau")
    assert response.status_code == 200
    assert 'value="M"' in response.text and "Homme" in response.text
    assert 'value="F"' in response.text and "Femme" in response.text
    assert 'value="EG"' in response.text and "Enfant (garçon)" in response.text
    assert 'value="EF"' in response.text and "Enfant (fille)" in response.text


def test_creer_enfant_garcon(auth_client, db_session):
    """Création d'un enfant garçon : valeur EG enregistrée, libellé affiché sur la fiche."""
    response = _creer_par_formulaire(auth_client, "Moussa", "Enfant", "EG")
    assert "Enfant (garçon)" in response.text
    patient = db_session.query(Patient).filter(
        Patient.last_name == "Enfant").first()
    assert patient is not None
    assert patient.sex == "EG"
    assert patient.sex_label == "Enfant (garçon)"


def test_creer_enfant_fille(auth_client, db_session):
    """Création d'une enfant fille : valeur EF enregistrée, libellé affiché sur la fiche."""
    response = _creer_par_formulaire(auth_client, "Awa", "Enfante", "EF")
    assert "Enfant (fille)" in response.text
    patient = db_session.query(Patient).filter(
        Patient.last_name == "Enfante").first()
    assert patient is not None
    assert patient.sex == "EF"
    assert patient.sex_label == "Enfant (fille)"


def test_creer_adulte_reste_valide(auth_client, db_session):
    """Les anciens Homme / Femme restent valides et s'affichent avec le nouveau libellé."""
    response = _creer_par_formulaire(auth_client, "Ibrahim", "Adulte", "M")
    assert "Homme" in response.text
    patient = db_session.query(Patient).filter(
        Patient.last_name == "Adulte").first()
    assert patient is not None
    assert patient.sex == "M"
    assert patient.sex_label == "Homme"


def test_modifier_patient_vers_enfant_fille(auth_client, db_session):
    """Modification d'un patient adulte vers Enfant (fille) via le formulaire."""
    patient = patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Léa", last_name="Modif", sex="M",
                      blood_group="A+", phone="+223 70 00 00 01"),
        _admin(db_session),
    )
    response = auth_client.get(f"/patients/{patient.id}/modifier")
    assert response.status_code == 200
    assert "Modifier le patient" in response.text
    assert 'value="M" selected' in response.text
    assert 'value="EF"' in response.text
    response = auth_client.post(f"/patients/{patient.id}/modifier", data={
        "csrf_token": csrf_token(auth_client),
        "first_name": "Léa", "last_name": "Modif", "sex": "EF",
        "birth_date": "", "phone": "+223 70 00 00 01", "email": "",
        "address": "", "blood_group": "A+", "allergies": "",
        "medical_history": "",
    })
    assert response.status_code == 200
    assert "Enfant (fille)" in response.text
    db_session.refresh(patient)
    assert patient.sex == "EF"
    assert patient.blood_group == "A+"
    assert patient.phone == "+223 70 00 00 01"


def test_modifier_refuse_sexe_invalide(auth_client, db_session):
    """Modification avec un sexe invalide : formulaire réaffiché, rien modifié."""
    patient = patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Test", last_name="Invalide", sex="F"),
        _admin(db_session),
    )
    response = auth_client.post(f"/patients/{patient.id}/modifier", data={
        "csrf_token": csrf_token(auth_client),
        "first_name": "Test", "last_name": "Invalide", "sex": "X",
    })
    assert response.status_code == 200
    assert "Modifier le patient" in response.text
    db_session.refresh(patient)
    assert patient.sex == "F"


def test_creer_sexe_enfant_unique_refuse(auth_client, db_session):
    """Une seule valeur « Enfant » (sans garçon/fille) est refusée."""
    response = auth_client.post("/patients", data={
        "csrf_token": csrf_token(auth_client),
        "first_name": "Test", "last_name": "EnfantSeul", "sex": "Enfant",
    })
    assert response.status_code == 200
    assert "Nouveau patient" in response.text
    assert db_session.query(Patient).filter(
        Patient.last_name == "EnfantSeul").first() is None


def test_libelles_et_validation_modele():
    """Libellés des 4 sexes ; le schéma accepte EG/EF et refuse le reste."""
    assert SEX_LABELS == {
        "M": "Homme", "F": "Femme",
        "EG": "Enfant (garçon)", "EF": "Enfant (fille)",
    }
    assert PatientCreate(first_name="A", last_name="B", sex="EG").sex == "EG"
    assert PatientCreate(first_name="A", last_name="B", sex="EF").sex == "EF"
    assert PatientCreate(first_name="A", last_name="B", sex="M").sex == "M"
    assert PatientCreate(first_name="A", last_name="B", sex="F").sex == "F"
    for mauvais in ("X", "E", "Enfant", "Garçon", "Fille", "EGG", ""):
        with pytest.raises(ValidationError):
            PatientCreate(first_name="A", last_name="B", sex=mauvais)


def test_modifier_refuse_medecin(client, db_session):
    """Un médecin ne peut pas modifier un patient (ni voir le formulaire)."""
    patient = patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Test", last_name="Role", sex="M"),
        _admin(db_session),
    )
    response = client.post(
        "/login", data={"username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    response = client.get(f"/patients/{patient.id}/modifier",
                          follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    response = client.post(f"/patients/{patient.id}/modifier", data={
        "csrf_token": csrf_token(client),
        "first_name": "Test", "last_name": "Role", "sex": "EF",
    }, follow_redirects=False)
    assert response.status_code == 303
    db_session.refresh(patient)
    assert patient.sex == "M"
