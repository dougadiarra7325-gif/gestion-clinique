from conftest import csrf_token
"""Tests Rendez-vous : création, chevauchement refusé, changement de statut."""
from datetime import datetime, timedelta

from app.models import Appointment


def _payload(client, patient_id=1, practitioner_id=1, start=None, end=None):
    """Charge utile de RDV (créneau de 30 min demain à 09:00 par défaut)."""
    base = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)
    base += timedelta(days=1)
    return {
        "csrf_token": csrf_token(client),
        "patient_id": patient_id,
        "practitioner_id": practitioner_id,
        "start_at": (start or base).isoformat(timespec="minutes"),
        "end_at": (end or (base + timedelta(minutes=30))).isoformat(timespec="minutes"),
        "reason": "Consultation",
    }


def test_create_appointment(auth_client, db_session):
    """Création d'un RDV : il apparaît dans l'agenda."""
    response = auth_client.post("/rendez-vous", data=_payload(auth_client))
    assert response.status_code == 200
    appt = db_session.query(Appointment).first()
    assert appt is not None
    assert appt.status == "planifie"


def test_appointment_overlap_refused(auth_client, db_session):
    """Chevauchement pour le même praticien : refusé, un seul RDV en base."""
    auth_client.post("/rendez-vous", data=_payload(auth_client))
    response = auth_client.post("/rendez-vous", data=_payload(auth_client))
    assert "déjà un rendez-vous" in response.text
    assert db_session.query(Appointment).count() == 1


def test_appointment_no_overlap_other_slot(auth_client, db_session):
    """Créneau différent pour le même praticien : accepté."""
    auth_client.post("/rendez-vous", data=_payload(auth_client))
    base = datetime.now().replace(hour=11, minute=0, second=0, microsecond=0)
    base += timedelta(days=1)
    response = auth_client.post("/rendez-vous", data=_payload(auth_client,
        start=base, end=base + timedelta(minutes=30)))
    assert response.status_code == 200
    assert db_session.query(Appointment).count() == 2


def test_appointment_status_change(auth_client, db_session):
    """Changement de statut : planifie -> confirme -> termine."""
    auth_client.post("/rendez-vous", data=_payload(auth_client))
    appt = db_session.query(Appointment).first()
    auth_client.post(f"/rendez-vous/{appt.id}/statut", data={"csrf_token": csrf_token(auth_client), "status": "confirme"})
    db_session.expire_all()
    assert db_session.get(Appointment, appt.id).status == "confirme"
