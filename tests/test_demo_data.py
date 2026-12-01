"""Tests du bouton « Charger les données de démo » (v1.0.3).

Le jeu de données est celui de la démo web : 2 patients, 1 médecin,
1 employé, 1 consultation, 1 ordonnance, 1 paiement de 9 755 FCFA,
les horaires du médecin (lun–mar 08:00–17:00) et les réglages
« BRONBAH / Kati / 73255873 ». Après le chargement, le tableau de
bord doit montrer les chiffres de la démo : 1 consultation aujourd'hui,
9 755 FCFA de recettes du jour (et du mois), 2 patients enregistrés,
1 patient perdu de vue (Fatoumata, jamais vue).
"""
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import config
from app.database import Base
from app.models import (
    CashClosing, Consultation, Patient, Payment, Practitioner,
    Prescription, PrescriptionTemplate, Setting, User, WorkSchedule,
)
from app.security import hash_password
from app.services import demo_data as demo_data_service
from app.services import patients as patients_service
from app.services import reports as reports_service
from tests.conftest import csrf_token


@pytest.fixture()
def db_vide(tmp_path, monkeypatch):
    """Base vide avec le seul compte admin (comme une clinique cliente).

    Le logo de démo est copié dans un dossier temporaire, pas dans le
    vrai dossier data/ du projet.
    """
    db_file = tmp_path / "vide.db"
    engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine)
    Base.metadata.create_all(engine)
    session = TestingSession()
    admin = User(
        username="admin", full_name="Administrateur",
        email="admin@clinique.local", role="admin",
        hashed_password=hash_password("Admin1234!"),
        must_change_password=False, is_active=True)
    session.add(admin)
    session.commit()
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    yield session
    session.close()


def _admin(db):
    return db.query(User).filter(User.username == "admin").first()


def test_charger_demo_complet(db_vide):
    """Sur une base vide, le chargement crée tout le jeu de la démo."""
    compteurs = demo_data_service.charger_donnees_demo(db_vide, _admin(db_vide))
    assert compteurs["patients"] == 2
    assert compteurs["consultation"] == 1
    assert compteurs["paiement"] == 1
    assert compteurs["ordonnance"] == 1
    assert compteurs["modeles"] == 2
    assert compteurs["cloture"] == 1

    # Patients de la démo, avec leurs codes.
    codes = {p.code for p in db_vide.query(Patient).all()}
    assert codes == {"PAT-000002", "PAT-000003"}
    aicha = db_vide.query(Patient).filter(
        Patient.code == "PAT-000002").first()
    assert aicha.first_name == "Aïcha" and aicha.last_name == "Diallo"
    fatoumata = db_vide.query(Patient).filter(
        Patient.code == "PAT-000003").first()
    assert fatoumata.first_name == "Fatoumata" and fatoumata.last_name == "Koné"

    # Consultation du jour (Aïcha) + paiement de 9 755 FCFA en espèces.
    consultation = db_vide.query(Consultation).one()
    assert consultation.patient_id == aicha.id
    assert consultation.motif == "Fièvre et maux de tête"
    assert consultation.diagnosis == "Paludisme simple"
    paiement = db_vide.query(Payment).one()
    assert paiement.amount == 9755
    assert paiement.method == "espece"

    # Ordonnance ORD-000001 (Fatoumata), nom de clinique BRONBAH.
    ordonnance = db_vide.query(Prescription).one()
    assert ordonnance.number == "ORD-000001"
    assert ordonnance.patient_id == fatoumata.id
    assert ordonnance.clinic_name == "BRONBAH"

    # Médecin + horaires (lun–mar 08:00–17:00, mer–dim repos).
    medecin = db_vide.query(User).filter(
        User.username == "dr.traore").first()
    assert medecin is not None and medecin.role == "medecin"
    praticien = db_vide.query(Practitioner).filter(
        Practitioner.user_id == medecin.id).one()
    assert praticien.speciality == "Médecine générale"
    horaires = db_vide.query(WorkSchedule).filter(
        WorkSchedule.user_id == medecin.id).order_by(WorkSchedule.weekday).all()
    assert len(horaires) == 7
    assert horaires[0].start_time == "08:00" and horaires[0].end_time == "17:00"
    assert horaires[1].start_time == "08:00" and horaires[1].end_time == "17:00"
    assert all(h.is_off for h in horaires[2:])

    # Employé + modèles d'ordonnance.
    assert db_vide.query(User).filter(User.username == "douga").first() is not None
    noms_modeles = {t.name for t in db_vide.query(PrescriptionTemplate).all()}
    assert noms_modeles == {"Palu", "Fièvre"}

    # Réglages de la clinique de la démo + logo copié.
    settings = {s.key: s.value for s in db_vide.query(Setting).all()}
    assert settings["clinic_name"] == "BRONBAH"
    assert settings["clinic_phone"] == "73255873"
    assert settings["clinic_address"] == "Kati"
    assert settings["clinic_logo"] == "logo.jpg"
    assert (config.DATA_DIR / "logo.jpg").is_file()

    # Clôture de la journée.
    cloture = db_vide.query(CashClosing).one()
    assert cloture.closing_date == date.today()
    assert cloture.total == 9755
    assert cloture.payments_count == 1

    # Marqueur posé : un deuxième chargement est refusé.
    assert demo_data_service.demo_deja_charge(db_vide) is True


def test_charger_demo_refuse_deuxieme_fois(db_vide):
    """Un deuxième clic ne crée aucun doublon : il est refusé."""
    admin = _admin(db_vide)
    demo_data_service.charger_donnees_demo(db_vide, admin)
    with pytest.raises(ValueError, match="déjà chargées"):
        demo_data_service.charger_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).count() == 2
    assert db_vide.query(Consultation).count() == 1
    assert db_vide.query(Payment).count() == 1
    assert db_vide.query(Prescription).count() == 1
    assert db_vide.query(CashClosing).count() == 1


def test_charger_demo_chiffres_tableau_de_bord(db_vide):
    """Après le chargement, les chiffres sont ceux de la démo."""
    demo_data_service.charger_donnees_demo(db_vide, _admin(db_vide))
    today = date.today()
    activity = reports_service.daily_activity(db_vide, today)
    assert activity["appointments"] == 0
    assert activity["consultations"] == 1
    assert activity["receipts"] == 9755
    assert reports_service.monthly_revenue(
        db_vide, today.year, today.month)["revenue"] == 9755
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(False)).count() == 2
    # 1 patiente perdue de vue : Fatoumata, jamais vue (ni consultation
    # ni rendez-vous) ; Aïcha a été vue aujourd'hui.
    perdus = patients_service.lost_patients(db_vide, months=3)
    assert len(perdus) == 1
    assert perdus[0]["patient"].code == "PAT-000003"
    assert perdus[0]["last_visit"] is None


def test_charger_demo_http(auth_client, db_session, tmp_path, monkeypatch):
    """Le bouton dans Réglages : page de confirmation puis chargement."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    token = csrf_token(auth_client)
    # Page de confirmation.
    reponse = auth_client.get("/admin/charger-demo")
    assert reponse.status_code == 200
    assert "Charger les données de démo" in reponse.text
    assert "Aïcha Diallo" in reponse.text
    # Sans confirmation, rien ne se charge (retour à la page de confirmation).
    reponse = auth_client.post(
        "/admin/charger-demo", data={"csrf_token": token},
        follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/admin/charger-demo"
    assert db_session.query(Patient).count() == 1
    # Avec confirmation, les données arrivent et on retourne au tableau de bord.
    reponse = auth_client.post(
        "/admin/charger-demo",
        data={"csrf_token": token, "confirmer": "oui"}, follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/"
    assert db_session.query(Patient).count() == 3
    assert db_session.query(Consultation).count() == 1
    # Le tableau de bord montre les chiffres de la démo (2 patients perdus
    # de vue ici : Fatoumata de la démo + la patiente déjà présente en base).
    reponse = auth_client.get("/")
    assert reponse.status_code == 200
    assert "9 755 FCFA" in reponse.text
    assert "patients perdus de vue" in reponse.text
    # Un deuxième chargement est refusé (page ré-affichée avec le message).
    reponse = auth_client.post(
        "/admin/charger-demo",
        data={"csrf_token": token, "confirmer": "oui"})
    assert reponse.status_code == 200
    assert "déjà chargées" in reponse.text
    assert db_session.query(Patient).count() == 3
