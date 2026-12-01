from conftest import csrf_token
"""Tests Audit : lecture d'un dossier et création journalisées."""
from app.models import AuditLog, Patient


def test_patient_read_is_logged(auth_client, db_session):
    """Ouvrir un dossier patient crée une ligne audit_log (patient.read)."""
    patient = db_session.query(Patient).first()
    auth_client.get(f"/patients/{patient.id}")
    entry = db_session.query(AuditLog).filter(
        AuditLog.action == "patient.read",
        AuditLog.entity_id == patient.id,
    ).first()
    assert entry is not None


def test_patient_create_is_logged(auth_client, db_session):
    """Créer un patient crée une ligne audit_log (patient.create)."""
    auth_client.post("/patients", data={"csrf_token": csrf_token(auth_client), 
        "first_name": "Test", "last_name": "Audit", "sex": "M",
    })
    entry = db_session.query(AuditLog).filter(
        AuditLog.action == "patient.create").first()
    assert entry is not None


def test_admin_sees_audit_log(auth_client):
    """La page Admin affiche le journal d'audit."""
    auth_client.get("/patients/1")
    response = auth_client.get("/admin")
    assert response.status_code == 200
    assert "patient.read" in response.text
