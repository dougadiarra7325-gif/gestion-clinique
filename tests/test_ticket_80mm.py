"""Tests Ticket de caisse 80 mm (n°10) : format étroit pour imprimante
thermique, avec les mêmes informations que le ticket A4 (clinique, date,
actes, montant, reste à payer)."""
import re
import uuid

from conftest import csrf_token
from test_billing import _create_invoice
from test_ordonnance import _pdf_text

from app.models import Payment


def _payer(auth_client, db_session, invoice, montant=4000):
    auth_client.post(
        f"/factures/{invoice.id}/payer",
        data={"csrf_token": csrf_token(auth_client), "amount": montant,
              "method": "espece", "idempotency_key": str(uuid.uuid4())},
    )
    return db_session.query(Payment).filter(
        Payment.invoice_id == invoice.id).first()


def test_ticket_80mm_format_et_contenu(auth_client, db_session):
    """Le ticket 80 mm est un PDF de 80 mm de large, avec les actes,
    le total, le payé et le reste à payer."""
    invoice = _create_invoice(auth_client, db_session)
    paiement = _payer(auth_client, db_session, invoice)
    response = auth_client.get(
        f"/factures/{invoice.id}/ticket-80mm",
        params={"paiement": paiement.id})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    match = re.search(rb"/MediaBox \[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]",
                      response.content)
    assert match is not None
    largeur_pt = float(match.group(1))
    assert abs(largeur_pt - 80 * 72 / 25.4) < 0.5
    texte = _pdf_text(response.content)
    for morceau in ("TICKET DE CAISSE", "TC-000001", "FAC-000001",
                    "Consultation", "10 000 FCFA", "Reste",
                    "6 000 FCFA", "Merci de votre confiance"):
        assert morceau in texte, morceau


def test_ticket_80mm_tout_paye_reste_zero(auth_client, db_session):
    """Facture entièrement payée : le reste à payer est 0 FCFA."""
    invoice = _create_invoice(auth_client, db_session)
    paiement = _payer(auth_client, db_session, invoice, montant=10000)
    response = auth_client.get(
        f"/factures/{invoice.id}/ticket-80mm",
        params={"paiement": paiement.id})
    assert response.status_code == 200
    texte = _pdf_text(response.content)
    assert "Reste" in texte
    assert "0 FCFA" in texte


def test_ticket_80mm_lien_sur_facture(auth_client, db_session):
    """Le détail de la facture propose le lien « Ticket 80 mm »."""
    invoice = _create_invoice(auth_client, db_session)
    _payer(auth_client, db_session, invoice)
    response = auth_client.get(f"/factures/{invoice.id}")
    assert response.status_code == 200
    assert "ticket-80mm" in response.text
    assert "Ticket 80 mm" in response.text


def test_ticket_80mm_paiement_invalide(auth_client, db_session):
    """Un paiement qui n'appartient pas à la facture : redirection."""
    invoice = _create_invoice(auth_client, db_session)
    response = auth_client.get(
        f"/factures/{invoice.id}/ticket-80mm",
        params={"paiement": 9999}, follow_redirects=False)
    assert response.status_code == 303


def test_ticket_80mm_exige_connexion(client, db_session):
    """Le ticket 80 mm exige la connexion."""
    response = client.get("/factures/1/ticket-80mm", params={"paiement": 1},
                          follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
