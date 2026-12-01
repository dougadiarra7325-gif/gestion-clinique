from conftest import csrf_token
"""Tests Pharmacie / Stock : création, mouvements, dispensation, alertes."""
from app.models import Medication, Prescription
from app.schemas import ConsultationCreate
from app.services import consultations as consult_service
from app.services import pharmacy as pharmacy_service


def test_create_medication(auth_client, db_session):
    """Création d'un médicament : il apparaît dans la pharmacie."""
    response = auth_client.post("/pharmacie", data={"csrf_token": csrf_token(auth_client), 
        "name": "Amoxicilline 500 mg", "form": "gélule", "dosage": "500 mg",
        "price": 500, "quantity": 20, "alert_threshold": 5,
    })
    assert response.status_code == 200
    med = db_session.query(Medication).filter(
        Medication.name == "Amoxicilline 500 mg").first()
    assert med is not None and med.quantity == 20


def test_stock_entry_and_exit(auth_client, db_session):
    """Entrée +10 puis sortie -3 : la quantité passe de 10 à 17."""
    med = db_session.query(Medication).first()
    auth_client.post(f"/pharmacie/{med.id}/mouvement", data={"csrf_token": csrf_token(auth_client), 
        "movement_type": "entree", "quantity": 10,
    })
    auth_client.post(f"/pharmacie/{med.id}/mouvement", data={"csrf_token": csrf_token(auth_client), 
        "movement_type": "sortie", "quantity": 3,
    })
    db_session.expire_all()
    assert db_session.get(Medication, med.id).quantity == 17


def test_stock_exit_insufficient_refused(auth_client, db_session):
    """Sortie supérieure au stock : refusée, quantité inchangée."""
    med = db_session.query(Medication).first()
    auth_client.post(f"/pharmacie/{med.id}/mouvement", data={"csrf_token": csrf_token(auth_client), 
        "movement_type": "sortie", "quantity": 999,
    })
    db_session.expire_all()
    assert db_session.get(Medication, med.id).quantity == 10


def test_dispense_decrements_stock(db_session):
    """Dispensation d'une ordonnance (service) : le stock diminue de 1.

    La dispensation ne se fait plus depuis l'ordonnance (bouton supprimé) :
    le service reste testé ici, la gestion du stock pharmacie est inchangée.
    """
    from app.models import User
    admin_user = db_session.query(User).filter(User.username == "admin").first()
    consultation = consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=1, practitioner_id=1, motif="Fièvre"),
        admin_user,
    )
    med = db_session.query(Medication).first()
    prescription = consult_service.create_prescription(
        db_session, consultation, admin_user,
        [{"medication_id": med.id, "label": med.name,
          "posology": "1 cp x 3/j", "duration": "5 jours"}],
    )
    pharmacy_service.dispense_prescription(db_session, prescription, admin_user)
    db_session.expire_all()
    assert db_session.get(Medication, med.id).quantity == 9
    assert db_session.get(Prescription, prescription.id).status == "dispensee"


def test_low_stock_alert(auth_client, db_session):
    """Stock <= seuil : le médicament apparaît dans les alertes."""
    med = db_session.query(Medication).first()
    med.quantity = 2
    db_session.commit()
    alerts = pharmacy_service.low_stock_medications(db_session)
    assert any(m.id == med.id for m in alerts)
