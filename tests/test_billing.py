from conftest import csrf_token
"""Tests Facturation & Caisse : facture, paiement, idempotence, avoir."""
import uuid

from app.models import Invoice, Payment
from app.services import billing as billing_service


def _create_invoice(auth_client, db_session):
    """Crée une facture de 10 000 FCFA pour le patient de démo."""
    response = auth_client.post("/factures", data={"csrf_token": csrf_token(auth_client), 
        "patient_id": 1,
        "description": ["Consultation générale"],
        "quantity": [1],
        "unit_price": [10000],
    })
    assert response.status_code == 200
    invoice = db_session.query(Invoice).first()
    assert invoice.number == "FAC-000001"
    assert invoice.total == 10000
    return invoice


def test_create_invoice(auth_client, db_session):
    """Création d'une facture : numéro auto FAC-000001, statut impayee."""
    invoice = _create_invoice(auth_client, db_session)
    assert invoice.status == "impayee"


def test_payment_partial_then_full(auth_client, db_session):
    """Paiement partiel puis complet : impayee -> partielle -> payee."""
    invoice = _create_invoice(auth_client, db_session)
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 4000, "method": "espece", "idempotency_key": str(uuid.uuid4()),
    })
    db_session.expire_all()
    assert db_session.get(Invoice, invoice.id).status == "partielle"
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 6000, "method": "mobile", "idempotency_key": str(uuid.uuid4()),
    })
    db_session.expire_all()
    assert db_session.get(Invoice, invoice.id).status == "payee"


def test_payment_idempotent(auth_client, db_session):
    """Double-clic : même clé d'idempotence = un seul paiement enregistré."""
    invoice = _create_invoice(auth_client, db_session)
    key = str(uuid.uuid4())
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 5000, "method": "espece", "idempotency_key": key,
    })
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 5000, "method": "espece", "idempotency_key": key,
    })
    assert db_session.query(Payment).filter(
        Payment.invoice_id == invoice.id).count() == 1


def test_overpayment_refused(auth_client, db_session):
    """Paiement supérieur au total : refusé, aucun paiement enregistré."""
    invoice = _create_invoice(auth_client, db_session)
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 15000, "method": "espece", "idempotency_key": str(uuid.uuid4()),
    })
    assert db_session.query(Payment).filter(
        Payment.invoice_id == invoice.id).count() == 0


def test_cancel_paid_invoice_creates_credit_note(auth_client, db_session):
    """Annuler une facture payée crée un avoir (jamais de suppression)."""
    invoice = _create_invoice(auth_client, db_session)
    auth_client.post(f"/factures/{invoice.id}/payer", data={"csrf_token": csrf_token(auth_client), 
        "amount": 10000, "method": "espece", "idempotency_key": str(uuid.uuid4()),
    })
    auth_client.post(f"/factures/{invoice.id}/annuler", data={"csrf_token": csrf_token(auth_client)})
    db_session.expire_all()
    assert db_session.get(Invoice, invoice.id).status == "annulee"
    avoir = db_session.query(Invoice).filter(
        Invoice.credit_note_of_id == invoice.id).first()
    assert avoir is not None
    assert avoir.total == -10000
    assert db_session.query(Invoice).count() == 2
