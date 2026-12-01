"""Tests du bouton « Charger les données de démo » et du vidage (v1.0.4).

Le jeu de données est celui de la démo web, élargi pour que chaque partie
ait des données : 6 patients (+ 1 archivé), 2 médecins, 1 employé,
2 consultations, 2 ordonnances, 2 rendez-vous aujourd'hui, 1 demain,
1 honoré hier, 2 factures (9 755 FCFA aujourd'hui + 5 000 FCFA
avant-hier), 6 médicaments, 5 actes, 3 tâches, 1 congé, 1 certificat,
1 consentement, 1 analyse, 1 hospitalisation, 1 soin, 1 vaccin,
1 forfait, 1 fournisseur, 2 charges, 1 satisfaction, 1 récurrent,
1 liste d'attente, 1 interaction, les horaires des médecins et les
réglages « BRONBAH / Kati / 73255873 ». Après le chargement, le tableau
de bord doit montrer les chiffres de la démo : 1 consultation aujourd'hui,
9 755 FCFA de recettes du jour, 6 patients enregistrés, 1 patiente perdue
de vue (Fatoumata, jamais vue).

Les rendez-vous dépendent du jour de la semaine (la clinique est fermée
le dimanche : les rendez-vous sont alors placés le prochain jour
ouvrable) — les attentes sont donc calculées à partir du jour courant.
"""
from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import config
from app.database import Base
from app.models import (
    Acte, Admission, Appointment, AuditLog, CashClosing, Certificate,
    Consent, Consultation, DrugInteraction, Expense, Invoice, LabRequest,
    Medication, NursingCare, Package, Patient, Payment, Practitioner,
    Prescription, PrescriptionTemplate, RecurringAppointment,
    SatisfactionSurvey, Setting, StaffLeave, StaffTask, Subscription,
    Supplier, SupplierOrder, User, Vaccination, WaitingListEntry,
    WorkSchedule,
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
    vrai dossier data/ du projet. Les clés étrangères sont vérifiées
    (comme dans la vraie application : PRAGMA foreign_keys=ON), pour
    que le vidage soit testé dans les mêmes conditions qu'en production.
    """
    from sqlalchemy import event

    db_file = tmp_path / "vide.db"
    engine = create_engine(
        f"sqlite:///{db_file}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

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


def _jour_ouvrable(jour: date) -> bool:
    """La clinique consulte-t-elle ce jour-là (lun–ven) ?"""
    return jour.weekday() < 5


def test_charger_demo_complet(db_vide):
    """Sur une base vide, le chargement crée tout le jeu de la démo élargi."""
    compteurs = demo_data_service.charger_donnees_demo(db_vide, _admin(db_vide))
    assert compteurs["patients"] == 6
    assert compteurs["archive"] == 1
    assert compteurs["consultation"] == 2
    assert compteurs["paiement"] == 2
    assert compteurs["ordonnance"] == 2
    assert compteurs["modeles"] == 2
    assert compteurs["cloture"] == 1
    assert compteurs["medicaments"] == 6
    assert compteurs["actes"] == 5
    assert compteurs["taches"] == 3
    assert compteurs["conge"] == 1
    assert compteurs["certificat"] == 1
    assert compteurs["consentement"] == 1
    assert compteurs["analyse"] == 1
    assert compteurs["admission"] == 1
    assert compteurs["soin"] == 1
    assert compteurs["vaccin"] == 1
    assert compteurs["forfait"] == 1
    assert compteurs["fournisseur"] == 1
    assert compteurs["charge"] == 2
    assert compteurs["satisfaction"] == 1
    assert compteurs["recurrent"] == 1
    assert compteurs["liste_attente"] == 1
    assert compteurs["interaction"] == 1
    # Rendez-vous : 2 aujourd'hui + 1 demain + 1 honoré hier (sauf si
    # hier était un dimanche : la clinique était fermée).
    hier = date.today() - timedelta(days=1)
    attendu_rdv = 4 if _jour_ouvrable(hier) else 3
    assert compteurs["rendez_vous"] == attendu_rdv
    assert db_vide.query(Appointment).count() == attendu_rdv

    # Patients de la démo, avec leurs codes (6 + 1 archivé).
    codes = {p.code for p in db_vide.query(Patient).all()}
    assert codes == {
        "PAT-000002", "PAT-000003", "PAT-000004", "PAT-000005",
        "PAT-000006", "PAT-000007", "PAT-000008",
    }
    aicha = db_vide.query(Patient).filter(
        Patient.code == "PAT-000002").first()
    assert aicha.first_name == "Aïcha" and aicha.last_name == "Diallo"
    fatoumata = db_vide.query(Patient).filter(
        Patient.code == "PAT-000003").first()
    assert fatoumata.first_name == "Fatoumata" and fatoumata.last_name == "Koné"
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(False)).count() == 6
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(True)).count() == 1

    # Consultation du jour (Aïcha) + paiement de 9 755 FCFA en espèces.
    consultations = db_vide.query(Consultation).order_by(
        Consultation.created_at).all()
    assert len(consultations) == 2
    assert consultations[1].patient_id == aicha.id
    assert consultations[1].motif == "Fièvre et maux de tête"
    assert consultations[1].diagnosis == "Paludisme simple"
    paiements = db_vide.query(Payment).order_by(Payment.amount).all()
    assert [p.amount for p in paiements] == [5000, 9755]
    assert all(p.method == "espece" for p in paiements)

    # Ordonnances ORD-000001 (Fatoumata) et ORD-000002 (Moussa).
    numeros = {o.number for o in db_vide.query(Prescription).all()}
    assert numeros == {"ORD-000001", "ORD-000002"}
    ordonnance = db_vide.query(Prescription).filter(
        Prescription.number == "ORD-000001").first()
    assert ordonnance.patient_id == fatoumata.id
    assert ordonnance.clinic_name == "BRONBAH"

    # Médecins + horaires.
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
    medecin2 = db_vide.query(User).filter(
        User.username == "dr.diallo").first()
    assert medecin2 is not None and medecin2.role == "medecin"
    horaires2 = db_vide.query(WorkSchedule).filter(
        WorkSchedule.user_id == medecin2.id).order_by(WorkSchedule.weekday).all()
    assert len(horaires2) == 7
    assert all(not h.is_off for h in horaires2[:5])
    assert all(h.is_off for h in horaires2[5:])

    # Employé + modèles d'ordonnance.
    assert db_vide.query(User).filter(User.username == "douga").first() is not None
    noms_modeles = {t.name for t in db_vide.query(PrescriptionTemplate).all()}
    assert noms_modeles == {"Palu", "Fièvre"}

    # Réglages de la clinique de la démo + logo copié (demo-logo.jpg).
    settings = {s.key: s.value for s in db_vide.query(Setting).all()}
    assert settings["clinic_name"] == "BRONBAH"
    assert settings["clinic_phone"] == "73255873"
    assert settings["clinic_address"] == "Kati"
    assert settings["clinic_logo"] == "demo-logo.jpg"
    assert (config.DATA_DIR / "demo-logo.jpg").is_file()

    # Clôture de la journée.
    cloture = db_vide.query(CashClosing).one()
    assert cloture.closing_date == date.today()
    assert cloture.total == 9755
    assert cloture.payments_count == 1

    # Stock, actes, forfait, fournisseur, charges, qualité…
    assert db_vide.query(Medication).count() == 6
    assert db_vide.query(Medication).filter(
        Medication.name == "Ibuprofène").one().quantity == 0
    assert db_vide.query(Acte).count() == 5
    assert db_vide.query(Package).one().name == "Forfait Famille"
    assert db_vide.query(Subscription).count() == 1
    commande = db_vide.query(SupplierOrder).one()
    assert commande.status == "commandee"
    assert db_vide.query(Supplier).one().name == "Pharma Plus"
    assert db_vide.query(Expense).count() == 2
    assert db_vide.query(SatisfactionSurvey).one().rating == 5
    assert db_vide.query(RecurringAppointment).count() == 1
    assert db_vide.query(WaitingListEntry).count() == 1
    assert db_vide.query(DrugInteraction).count() == 1
    assert db_vide.query(Certificate).count() == 1
    assert db_vide.query(Consent).count() == 1
    assert db_vide.query(LabRequest).one().status == "terminee"
    assert db_vide.query(Admission).one().status == "admis"
    assert db_vide.query(NursingCare).count() == 1
    assert db_vide.query(Vaccination).count() == 1
    assert db_vide.query(StaffTask).count() == 3
    assert db_vide.query(StaffLeave).count() == 1

    # Marqueur posé : un deuxième chargement est refusé.
    assert demo_data_service.demo_deja_charge(db_vide) is True


def test_charger_demo_refuse_deuxieme_fois(db_vide):
    """Un deuxième clic ne crée aucun doublon : il est refusé."""
    admin = _admin(db_vide)
    demo_data_service.charger_donnees_demo(db_vide, admin)
    with pytest.raises(ValueError, match="déjà chargées"):
        demo_data_service.charger_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(False)).count() == 6
    assert db_vide.query(Consultation).count() == 2
    assert db_vide.query(Payment).count() == 2
    assert db_vide.query(Prescription).count() == 2
    assert db_vide.query(CashClosing).count() == 1


def test_charger_demo_chiffres_tableau_de_bord(db_vide):
    """Après le chargement, les chiffres sont ceux de la démo."""
    demo_data_service.charger_donnees_demo(db_vide, _admin(db_vide))
    today = date.today()
    hier = today - timedelta(days=1)
    avant_hier = today - timedelta(days=2)
    activity = reports_service.daily_activity(db_vide, today)
    # 2 rendez-vous aujourd'hui (0 le dimanche : clinique fermée, les
    # rendez-vous sont placés le lundi).
    assert activity["appointments"] == (2 if _jour_ouvrable(today) else 0)
    assert activity["consultations"] == 1
    assert activity["receipts"] == 9755
    attendu_mois = 9755 + (5000 if avant_hier.month == today.month else 0)
    assert reports_service.monthly_revenue(
        db_vide, today.year, today.month)["revenue"] == attendu_mois
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(False)).count() == 6
    # Patientes perdues de vue : Fatoumata, jamais vue (ni consultation
    # ni rendez-vous) ; Mariam aussi si hier était un dimanche (pas de
    # rendez-vous honoré hier) — sinon elle a été vue hier.
    perdus = patients_service.lost_patients(db_vide, months=3)
    attendu_perdus = 1 if _jour_ouvrable(hier) else 2
    assert len(perdus) == attendu_perdus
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
    # 1 patiente déjà en base + 6 de la démo + 1 archivée.
    assert db_session.query(Patient).count() == 8
    assert db_session.query(Consultation).count() == 2
    # Le tableau de bord montre les chiffres de la démo.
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
    assert db_session.query(Patient).count() == 8


def test_vider_demo_service(db_vide):
    """Le vidage supprime les données de démo et laisse une appli propre."""
    admin = _admin(db_vide)
    demo_data_service.charger_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).count() == 7
    journal_avant = db_vide.query(AuditLog).count()
    assert journal_avant > 0
    compteurs = demo_data_service.vider_donnees_demo(db_vide, admin)
    assert compteurs["patients"] == 7
    assert compteurs["consultations"] == 2
    assert compteurs["ordonnances"] == 2
    assert compteurs["factures"] == 2
    assert compteurs["medicaments"] == 6
    # Plus aucune donnée métier.
    assert db_vide.query(Patient).count() == 0
    assert db_vide.query(Consultation).count() == 0
    assert db_vide.query(Prescription).count() == 0
    assert db_vide.query(Invoice).count() == 0
    assert db_vide.query(Payment).count() == 0
    assert db_vide.query(Appointment).count() == 0
    assert db_vide.query(Medication).count() == 0
    assert db_vide.query(CashClosing).count() == 0
    assert db_vide.query(StaffTask).count() == 0
    assert db_vide.query(Supplier).count() == 0
    # Le compte admin est gardé, les comptes de démo sont supprimés.
    assert db_vide.query(User).count() == 1
    assert db_vide.query(User).one().username == "admin"
    # Les réglages de démo sont remis à zéro, le logo de démo est retiré.
    assert db_vide.query(Setting).filter(
        Setting.key == "clinic_name").first() is None
    assert db_vide.query(Setting).filter(
        Setting.key == "clinic_logo").first() is None
    assert not (config.DATA_DIR / "demo-logo.jpg").exists()
    # Le journal est gardé, avec une ligne qui trace le vidage.
    assert db_vide.query(AuditLog).count() >= journal_avant
    assert db_vide.query(AuditLog).filter(
        AuditLog.action == "demo.vider").count() == 1
    # On peut recharger après un vidage.
    assert demo_data_service.demo_deja_charge(db_vide) is False
    demo_data_service.charger_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).count() == 7


def test_charger_auto_si_vide(db_vide):
    """Premier lancement, base vide : les données se chargent toutes seules."""
    admin = _admin(db_vide)
    assert demo_data_service.charger_auto_si_vide(db_vide, admin) is True
    assert db_vide.query(Patient).filter(
        Patient.archived.is_(False)).count() == 6
    assert demo_data_service.demo_deja_charge(db_vide) is True
    assert demo_data_service.demo_auto_deja_faite(db_vide) is True
    # Un deuxième appel ne recharge pas.
    assert demo_data_service.charger_auto_si_vide(db_vide, admin) is False
    assert db_vide.query(Patient).count() == 7


def test_charger_auto_refuse_base_non_vide(db_vide):
    """Base non vide : le chargement automatique ne se déclenche jamais."""
    admin = _admin(db_vide)
    patient = Patient(code="PAT-000099", first_name="Vrai", last_name="Patient",
                      sex="M", created_by=admin.id)
    db_vide.add(patient)
    db_vide.commit()
    assert demo_data_service.charger_auto_si_vide(db_vide, admin) is False
    assert db_vide.query(Patient).count() == 1
    assert demo_data_service.demo_deja_charge(db_vide) is False


def test_charger_auto_pas_apres_vider(db_vide):
    """Après un vidage, le redémarrage ne recharge pas les données."""
    admin = _admin(db_vide)
    assert demo_data_service.charger_auto_si_vide(db_vide, admin) is True
    demo_data_service.vider_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).count() == 0
    # Le marqueur automatique survit au vidage : pas de rechargement.
    assert demo_data_service.demo_auto_deja_faite(db_vide) is True
    assert demo_data_service.charger_auto_si_vide(db_vide, admin) is False
    assert db_vide.query(Patient).count() == 0
    # Mais le bouton « Charger » (manuel) fonctionne toujours.
    demo_data_service.charger_donnees_demo(db_vide, admin)
    assert db_vide.query(Patient).count() == 7


def test_vider_demo_http(auth_client, db_session, tmp_path, monkeypatch):
    """Le bouton « Vider » dans Réglages : confirmation puis appli vide."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    token = csrf_token(auth_client)
    # D'abord charger les données de démo.
    auth_client.post(
        "/admin/charger-demo",
        data={"csrf_token": token, "confirmer": "oui"})
    assert db_session.query(Patient).count() == 8
    # Page de confirmation du vidage.
    reponse = auth_client.get("/admin/vider-demo")
    assert reponse.status_code == 200
    assert "Vider les données de démo" in reponse.text
    # Sans confirmation, rien n'est vidé.
    reponse = auth_client.post(
        "/admin/vider-demo", data={"csrf_token": token},
        follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/admin/vider-demo"
    assert db_session.query(Patient).count() == 8
    # Avec confirmation, l'appli redevient vide : le vidage supprime
    # TOUTES les données métier (y compris la patiente déjà en base
    # avant le chargement — c'est le but : une appli vide pour un client).
    reponse = auth_client.post(
        "/admin/vider-demo",
        data={"csrf_token": token, "confirmer": "oui"}, follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/"
    assert db_session.query(Patient).count() == 0
    assert db_session.query(Consultation).count() == 0
    assert db_session.query(User).filter(User.username == "admin").count() == 1
    # Le tableau de bord est vide mais s'affiche.
    reponse = auth_client.get("/")
    assert reponse.status_code == 200
    assert "0" in reponse.text
