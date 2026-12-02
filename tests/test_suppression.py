"""Tests Supprimer (v1.0.5) : confirmation détaillée + cascade + journal.

Règles d'Ibrahim (correction du 2026-12-01 23:24) :
- On PEUT supprimer même avec un historique : la suppression en cascade
  enlève l'élément AVEC tout ce qui est lié (consultations, ordonnances,
  factures, rendez-vous…), sans refus.
- Page de confirmation en deux étapes qui montre EXACTEMENT ce qui sera
  supprimé (nombres d'éléments liés).
- Chaque suppression écrit une ligne dans le journal (qui, quand, quoi).
- Réservé à l'administrateur, jeton CSRF obligatoire.
- L'archive des patients reste un autre chemin (archiver/restaurer).
- Exceptions (v1.0.6) : le médecin est SUPPRIMÉ vraiment (praticien +
  compte), ses consultations restent dans les dossiers des patients
  (nom du médecin gardé en texte) ; l'acte est désactivé et archivé.
"""
import json
from datetime import datetime, timedelta

from conftest import csrf_token

from app.models import (Appointment, AuditLog, Consultation, Invoice,
                        InvoiceLine, MedicationLot, Patient, Payment,
                        Practitioner, Prescription, StockMovement, User)
from app.schemas import PatientCreate
from app.security import hash_password
from app.services import patients as patients_service


def _patient_erreur(db_session):
    """Patient sans historique (cas d'erreur) : créable et supprimable."""
    admin = db_session.query(User).filter(User.username == "admin").first()
    patient = patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Erreur", last_name="Test", sex="M"),
        admin)
    db_session.commit()
    return patient


def _historique(db_session):
    """Donne à la patiente Aïcha (id 1) un historique complet :
    1 RDV + 1 consultation + 1 ordonnance + 1 facture + 1 paiement."""
    rdv = Appointment(
        patient_id=1, practitioner_id=1,
        start_at=datetime(2026, 12, 1, 9, 0),
        end_at=datetime(2026, 12, 1, 9, 30), status="termine")
    db_session.add(rdv)
    db_session.flush()
    consultation = Consultation(
        patient_id=1, practitioner_id=1, appointment_id=rdv.id,
        motif="Fièvre et maux de tête", diagnosis="Paludisme simple")
    db_session.add(consultation)
    db_session.flush()
    ordonnance = Prescription(
        patient_id=1, practitioner_id=1, consultation_id=consultation.id,
        number="ORD-TEST-001", status="validee")
    db_session.add(ordonnance)
    facture = Invoice(
        number="FAC-TEST-001", patient_id=1,
        consultation_id=consultation.id, status="payee", total=9755)
    db_session.add(facture)
    db_session.flush()
    db_session.add(InvoiceLine(
        invoice_id=facture.id, description="Consultation",
        quantity=1, unit_price=9755, amount=9755))
    db_session.add(Payment(
        invoice_id=facture.id, amount=9755, method="espece",
        idempotency_key="test-suppression-001"))
    db_session.commit()
    return rdv, consultation, ordonnance, facture


def _journal(db_session, action):
    db_session.expire_all()
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == action).order_by(AuditLog.id.desc()).first()
    assert entree is not None, f"aucune ligne de journal {action}"
    return entree


def _medecin_client(client):
    """Connecte le médecin dr.test sur le client de la fixture.

    (Un nouveau TestClient n'aurait pas l'override get_db de la fixture
    et taperait dans la vraie base : la connexion échouerait.)
    """
    response = client.post("/login", data={
        "username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    assert "Tableau de bord" in response.text
    return client


# ------------------------------------------------------------------ Patient sans historique
def test_supprimer_patient_sans_historique(db_session, auth_client):
    """Patient d'erreur : confirmation puis suppression, journal écrit."""
    patient = _patient_erreur(db_session)
    response = auth_client.get(f"/supprimer/patient/{patient.id}")
    assert response.status_code == 200
    assert "Erreur Test" in response.text
    assert "Supprimer" in response.text
    response = auth_client.post(
        f"/supprimer/patient/{patient.id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/patients"
    db_session.expire_all()
    assert db_session.query(Patient).filter(
        Patient.id == patient.id).first() is None
    entree = _journal(db_session, "patient.supprimer")
    details = json.loads(entree.details)
    assert "Erreur Test" in details["patient"]
    assert entree.user_id == 1  # admin


def test_supprimer_patient_bouton_visible_admin_seulement(
        db_session, auth_client):
    """Le bouton Supprimer n'apparaît que pour l'administrateur."""
    patient = _patient_erreur(db_session)
    response = auth_client.get("/patients")
    assert f"/supprimer/patient/{patient.id}" in response.text
    _medecin_client(auth_client)  # reconnexion en médecin
    response = auth_client.get("/patients")
    assert response.status_code == 200
    assert "/supprimer/patient/" not in response.text


# ------------------------------------------------------------------ Patient AVEC historique (cascade)
def test_supprimer_patient_avec_historique_cascade(db_session, auth_client):
    """Patient avec consultation + ordonnance + facture + RDV : tout est
    supprimé en cascade, avec la trace dans le journal."""
    rdv, consultation, ordonnance, facture = _historique(db_session)
    rdv_id, consultation_id = rdv.id, consultation.id
    ordonnance_id, facture_id = ordonnance.id, facture.id
    response = auth_client.get("/supprimer/patient/1")
    assert response.status_code == 200
    # L'aperçu montre exactement ce qui sera supprimé.
    assert "1 consultation" in response.text
    assert "1 ordonnance" in response.text
    assert "1 facture" in response.text
    assert "1 rendez-vous" in response.text
    assert "Archiver ce patient à la place" in response.text
    response = auth_client.post(
        "/supprimer/patient/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Patient).filter(Patient.id == 1).first() is None
    assert db_session.query(Consultation).filter(
        Consultation.id == consultation_id).first() is None
    assert db_session.query(Prescription).filter(
        Prescription.id == ordonnance_id).first() is None
    assert db_session.query(Invoice).filter(
        Invoice.id == facture_id).first() is None
    assert db_session.query(Payment).filter(
        Payment.invoice_id == facture_id).first() is None
    assert db_session.query(Appointment).filter(
        Appointment.id == rdv_id).first() is None
    entree = _journal(db_session, "patient.supprimer")
    details = json.loads(entree.details)
    assert details["consultations"] == 1
    assert details["ordonnances"] == 1
    assert details["factures"] == 1
    assert details["paiements"] == 1
    assert details["rendez_vous"] == 1
    assert "PAT-000001" in details["patient"]


def test_archiver_patient_avec_historique_toujours_possible(
        db_session, auth_client):
    """L'archive reste un autre chemin : le patient est gardé, restorable."""
    _historique(db_session)
    response = auth_client.post(
        "/patients/1/archiver",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    patient = db_session.query(Patient).filter(Patient.id == 1).first()
    assert patient is not None
    assert patient.archived is True
    # Son historique est intact.
    assert db_session.query(Consultation).filter(
        Consultation.patient_id == 1).count() == 1
    assert db_session.query(Invoice).filter(
        Invoice.patient_id == 1).count() == 1


# ------------------------------------------------------------------ Rôles et CSRF
def test_supprimer_refuse_non_admin(db_session, client):
    """Un médecin ne peut pas supprimer : redirigé vers l'accueil (403 du
    gestionnaire d'exceptions), rien n'est effacé."""
    patient = _patient_erreur(db_session)
    medecin = _medecin_client(client)
    response = medecin.get(f"/supprimer/patient/{patient.id}",
                           follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    response = medecin.post(
        f"/supprimer/patient/{patient.id}",
        data={"csrf_token": csrf_token(medecin)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.query(Patient).filter(
        Patient.id == patient.id).first() is not None


def test_supprimer_sans_csrf_redirige_connexion(db_session, auth_client):
    """POST sans jeton CSRF : refusé, redirection vers la connexion."""
    patient = _patient_erreur(db_session)
    response = auth_client.post(
        f"/supprimer/patient/{patient.id}", data={},
        follow_redirects=False)
    assert response.status_code == 303
    assert "/login?erreur=session" in response.headers["location"]
    db_session.expire_all()
    assert db_session.query(Patient).filter(
        Patient.id == patient.id).first() is not None


def test_supprimer_type_inconnu_404(auth_client):
    """Type inconnu : 404."""
    assert auth_client.get("/supprimer/bidule/1").status_code == 404


def test_supprimer_objet_inexistant_redirige(db_session, auth_client):
    """Objet inexistant : redirection vers la liste, sans erreur."""
    response = auth_client.get("/supprimer/patient/9999",
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/patients"


# ------------------------------------------------------------------ Consultation, facture, RDV
def test_supprimer_consultation_cascade(db_session, auth_client):
    """La consultation part avec son ordonnance et sa facture."""
    _, consultation, ordonnance, facture = _historique(db_session)
    consultation_id, ordonnance_id = consultation.id, ordonnance.id
    facture_id = facture.id
    response = auth_client.post(
        f"/supprimer/consultation/{consultation_id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Consultation).filter(
        Consultation.id == consultation_id).first() is None
    assert db_session.query(Prescription).filter(
        Prescription.id == ordonnance_id).first() is None
    assert db_session.query(Invoice).filter(
        Invoice.id == facture_id).first() is None
    assert db_session.query(Patient).filter(Patient.id == 1).first() is not None
    _journal(db_session, "consultation.supprimer")


def test_supprimer_facture_avec_paiement(db_session, auth_client):
    """La facture part avec ses lignes et son paiement (cascade)."""
    _, _, _, facture = _historique(db_session)
    facture_id = facture.id
    response = auth_client.get(f"/supprimer/facture/{facture_id}")
    assert response.status_code == 200
    assert "1 paiement" in response.text
    response = auth_client.post(
        f"/supprimer/facture/{facture_id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Invoice).filter(
        Invoice.id == facture_id).first() is None
    assert db_session.query(Payment).filter(
        Payment.invoice_id == facture_id).first() is None
    assert db_session.query(InvoiceLine).filter(
        InvoiceLine.invoice_id == facture_id).count() == 0
    _journal(db_session, "invoice.supprimer")


def test_supprimer_rendez_vous_cascade(db_session, auth_client):
    """Le rendez-vous part avec la consultation faite depuis lui."""
    rdv, consultation, _, _ = _historique(db_session)
    rdv_id, consultation_id = rdv.id, consultation.id
    response = auth_client.post(
        f"/supprimer/rendez-vous/{rdv_id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Appointment).filter(
        Appointment.id == rdv_id).first() is None
    assert db_session.query(Consultation).filter(
        Consultation.id == consultation_id).first() is None
    _journal(db_session, "appointment.supprimer")


# ------------------------------------------------------------------ Médecin : suppression réelle (v1.0.6)
def test_supprimer_medecin_supprime_vraiment_sans_historique(
        db_session, auth_client):
    """Médecin sans historique : praticien + compte SUPPRIMÉS vraiment."""
    user = User(
        username="dr.deux", full_name="Dr Deux", role="medecin",
        hashed_password=hash_password("Medecin123!"))
    db_session.add(user)
    db_session.flush()
    praticien = Practitioner(user_id=user.id, speciality="Pédiatrie")
    db_session.add(praticien)
    db_session.commit()
    response = auth_client.get(f"/supprimer/medecin/{praticien.id}")
    assert response.status_code == 200
    assert "SUPPRIMÉS" in response.text
    response = auth_client.post(
        f"/supprimer/medecin/{praticien.id}",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Practitioner).filter(
        Practitioner.id == praticien.id).first() is None
    assert db_session.query(User).filter(
        User.id == user.id).first() is None
    _journal(db_session, "medecin.supprimer")


def test_supprimer_medecin_avec_historique_garde_consultations(
        db_session, auth_client):
    """Médecin avec consultations : SUPPRIMÉ vraiment, ses consultations
    restent dans les dossiers des patients (nom du médecin gardé)."""
    _, consultation, _, _ = _historique(db_session)
    consultation_id = consultation.id
    response = auth_client.post(
        "/supprimer/medecin/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(Practitioner).filter(
        Practitioner.id == 1).first() is None
    assert db_session.query(User).filter(
        User.username == "dr.test").first() is None
    gardee = db_session.query(Consultation).filter(
        Consultation.id == consultation_id).first()
    assert gardee is not None
    assert gardee.practitioner_id is None
    assert gardee.practitioner_name == "Dr Test"


# ------------------------------------------------------------------ Médicament : lots et mouvements
def test_supprimer_medicament_avec_lot_et_mouvement(db_session, auth_client):
    """Le médicament part avec ses lots et ses mouvements de stock."""
    db_session.add(MedicationLot(
        medication_id=1, batch="LOT-TEST", quantity=10))
    db_session.add(StockMovement(
        medication_id=1, movement_type="entree", quantity=10,
        reason="Test suppression"))
    db_session.commit()
    response = auth_client.get("/supprimer/medicament/1")
    assert response.status_code == 200
    assert "1 lot" in response.text
    assert "1 mouvement" in response.text
    response = auth_client.post(
        "/supprimer/medicament/1",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    assert db_session.query(MedicationLot).filter(
        MedicationLot.medication_id == 1).count() == 0
    assert db_session.query(StockMovement).filter(
        StockMovement.medication_id == 1).count() == 0
    _journal(db_session, "medication.supprimer")


# ------------------------------------------------------------------ Aide
def test_aide_section_suppression(auth_client):
    """L'aide explique la suppression (admin, confirmation, cascade)."""
    response = auth_client.get("/aide")
    assert response.status_code == 200
    assert "Supprimer un élément" in response.text
    assert "sauvegardes automatiques" in response.text.lower()
