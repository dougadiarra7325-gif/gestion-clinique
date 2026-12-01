"""Tests des améliorations 23-32, 33/34/38/39/40/42, 43/44/48/49, 54/55/57/62."""
from datetime import date, datetime, timedelta

import pytest

from conftest import csrf_token
from app.models import (Acte, Consultation, DrugInteraction, Insurance,
                        Medication, Package, Patient, Practitioner,
                        SatisfactionSurvey, User)
from app.schemas import (ActeCreate, CertificateCreate, ConsentCreate,
                         ConsultationCreate, DrugInteractionCreate,
                         ExpenseCreate, InsuranceCreate, InsuranceRateCreate,
                         NursingCareCreate, PackageCreate, PaymentCreate,
                         SatisfactionCreate, SubscriptionCreate,
                         WaitingListCreate)
from app.services import archives as archives_service
from app.services import allergies as allergies_service
from app.services import billing as billing_service
from app.services import backup as backup_service
from app.services import carte as carte_service
from app.services import certificats as certificats_service
from app.services import cloture as cloture_service
from app.services import comptabilite as comptabilite_service
from app.services import consentements as consentements_service
from app.services import conventions as conventions_service
from app.services import forfaits as forfaits_service
from app.services import gerant as gerant_service
from app.services import interactions as interactions_service
from app.services import liste_attente as liste_attente_service
from app.services import patients as patients_service
from app.services import pharmacy as pharmacy_service
from app.services import rappels as rappels_service
from app.services import rapports_sanitaires as rapports_sanitaires_service
from app.services import satisfaction as satisfaction_service
from app.services import soins as soins_service
from app.services import tarifs as tarifs_service
from app.services import appointments as appointments_service
from app.schemas import AppointmentCreate


def _admin(db_session) -> User:
    return db_session.query(User).filter(User.username == "admin").first()


def _practitioner(db_session) -> Practitioner:
    return db_session.query(Practitioner).first()


def _patient(db_session) -> Patient:
    return db_session.query(Patient).first()


def _consultation(db_session, motif: str = "Fièvre", weight: float | None = None):
    from app.services import consultations as consult_service

    return consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=_patient(db_session).id,
                           practitioner_id=_practitioner(db_session).id,
                           motif=motif, weight=weight),
        _admin(db_session),
    )


def _appointment(db_session, days: int = 0, hours: int = 10, **kwargs):
    start = (datetime.now() + timedelta(days=days)).replace(
        hour=hours, minute=0, second=0, microsecond=0)
    data = AppointmentCreate(
        patient_id=_patient(db_session).id,
        practitioner_id=_practitioner(db_session).id,
        start_at=start, end_at=start + timedelta(minutes=30),
        reason="Contrôle",
    )
    for key, value in kwargs.items():
        setattr(data, key, value)
    return appointments_service.create_appointment(db_session, data, _admin(db_session))


# ------------------------------------------------------------------ 23 certificats
def test_certificate_aptitude_and_arret(db_session):
    """Certificat d'aptitude + arrêt de travail avec nombre de jours."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    cert = certificats_service.create_certificate(
        db_session,
        CertificateCreate(patient_id=patient.id, cert_type="aptitude"),
        admin)
    assert cert.cert_type == "aptitude"
    arret = certificats_service.create_certificate(
        db_session,
        CertificateCreate(patient_id=patient.id, cert_type="arret_travail",
                          days=7),
        admin)
    assert arret.days == 7
    with pytest.raises(ValueError):
        certificats_service.create_certificate(
            db_session,
            CertificateCreate(patient_id=patient.id, cert_type="arret_travail"),
            admin)


def test_certificates_pages(auth_client):
    """Pages certificats + export PDF."""
    assert auth_client.get("/certificats").status_code == 200
    assert auth_client.get("/certificats/nouveau").status_code == 200
    response = auth_client.post("/certificats", data={
        "csrf_token": csrf_token(auth_client), "patient_id": 1,
        "cert_type": "medical", "content": "Test",
    }, follow_redirects=False)
    assert response.status_code == 303
    pdf = auth_client.get("/certificats/1/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")


# ------------------------------------------------------------------ 24 dossier PDF
def test_patient_dossier_pdf(auth_client):
    """Dossier patient complet en PDF."""
    response = auth_client.get("/patients/1/dossier.pdf")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


# ------------------------------------------------------------------ 25 rappels WhatsApp
def test_normalize_phone_mali():
    """Normalisation des numéros maliens au format international."""
    assert rappels_service.normalize_phone_mali("+223 70 11 22 33") == "+22370112233"
    assert rappels_service.normalize_phone_mali("70 11 22 33") == "+22370112233"
    assert rappels_service.normalize_phone_mali("070112233") == "+22370112233"
    assert rappels_service.normalize_phone_mali("22370112233") == "+22370112233"
    assert rappels_service.normalize_phone_mali("abc") is None
    assert rappels_service.normalize_phone_mali(None) is None


def test_tomorrow_reminders(db_session, auth_client):
    """Rappels WhatsApp : RDV de demain avec lien wa.me pré-rempli."""
    _appointment(db_session, days=1)
    reminders = rappels_service.tomorrow_reminders(db_session, "Clinique Test")
    assert len(reminders) == 1
    assert reminders[0]["link"].startswith("https://wa.me/22370112233?text=")
    assert "Aïcha" in reminders[0]["message"]
    assert auth_client.get("/rappels").status_code == 200


# ------------------------------------------------------------------ 26 perdus de vue
def test_lost_patients(db_session, auth_client):
    """Patient sans visite depuis 3 mois = perdu de vue."""
    patient = _patient(db_session)
    patient.created_at = datetime.now() - timedelta(days=120)
    db_session.commit()
    lost = patients_service.lost_patients(db_session, months=3)
    assert len(lost) == 1
    assert lost[0]["patient"].id == patient.id
    assert auth_client.get("/patients/perdus-de-vue").status_code == 200


# ------------------------------------------------------------------ 27 courbe d'évolution
def test_evolution_series(db_session):
    """Courbe d'évolution : poids relevé sur deux consultations."""
    _consultation(db_session, weight=62.5)
    _consultation(db_session, weight=63.0)
    series = patients_service.evolution_series(_patient(db_session))
    assert len(series["weight"]) == 2
    assert series["weight"][0][1] == 62.5
    assert series["weight"][1][1] == 63.0


# ------------------------------------------------------------------ 28 visites à domicile
def test_home_visit_appointment(db_session):
    """RDV à domicile : adresse + frais de déplacement enregistrés."""
    appt = _appointment(db_session, is_home_visit=True,
                        home_address="Hamdallaye, rue 123",
                        travel_fee=5000)
    assert appt.is_home_visit is True
    assert appt.home_address == "Hamdallaye, rue 123"
    assert appt.travel_fee == 5000


# ------------------------------------------------------------------ 29 urgences
def test_waiting_order_urgent_first(db_session, auth_client):
    """Salle d'attente : les urgents passent en tête de file."""
    first = _appointment(db_session, hours=9)
    second = _appointment(db_session, hours=10)
    second.is_urgent = True
    db_session.commit()
    ordered = appointments_service.waiting_order([first, second])
    assert ordered[0].id == second.id
    response = auth_client.post(f"/salle-attente/{first.id}/urgent", data={
        "csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert response.status_code == 303
    db_session.refresh(first)
    assert first.is_urgent is True
    assert auth_client.get("/salle-attente/ecran").status_code == 200


# ------------------------------------------------------------------ 30 conventions
def test_convention_price(db_session):
    """Tarif conventionné : la facture utilise le tarif de l'assurance."""
    admin = _admin(db_session)
    acte = tarifs_service.create_acte(
        db_session, ActeCreate(label="Consultation", price=10000), admin)
    insurance = conventions_service.create_insurance(
        db_session, InsuranceCreate(name="INPS"), admin)
    conventions_service.set_rate(
        db_session, insurance,
        InsuranceRateCreate(acte_id=acte.id, price=6000),
        admin)
    assert conventions_service.price_for_acte(db_session, acte.id, insurance.id) == 6000
    assert conventions_service.price_for_acte(db_session, acte.id) == 10000
    invoice = billing_service.create_invoice(
        db_session, _patient(db_session).id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 10000,
          "acte_id": acte.id}],
        insurance_id=insurance.id)
    assert invoice.total == 6000
    assert invoice.insurance_name == "INPS"


# ------------------------------------------------------------------ 32 FEFO
def test_fefo_consumes_earliest_expiry_first(db_session):
    """Premier périmé, premier sorti : le lot le plus proche de la péremption sort d'abord."""
    admin = _admin(db_session)
    med = db_session.query(Medication).first()
    med.quantity = 10
    db_session.commit()
    pharmacy_service.create_lot(db_session, med, 6, expiry_date=date(2027, 6, 1),
                                batch="LOT-B", user=admin)
    pharmacy_service.create_lot(db_session, med, 4, expiry_date=date(2027, 1, 1),
                                batch="LOT-A", user=admin)
    assert pharmacy_service.fefo_lot(db_session, med).batch == "LOT-A"
    pharmacy_service.consume_fefo(db_session, med, 5, admin, reason="Test")
    lots = {lot.batch: lot.quantity for lot in med.lots}
    assert lots["LOT-A"] == 0
    assert lots["LOT-B"] == 5
    assert med.quantity == 5


def test_fefo_refuses_expired_lots(db_session):
    """Tous les lots périmés : la dispensation est refusée."""
    admin = _admin(db_session)
    med = db_session.query(Medication).first()
    med.quantity = 5
    db_session.commit()
    pharmacy_service.create_lot(db_session, med, 5, expiry_date=date(2020, 1, 1),
                                batch="LOT-VIEUX", user=admin)
    with pytest.raises(ValueError):
        pharmacy_service.consume_fefo(db_session, med, 1, admin)


# ------------------------------------------------------------------ 33 clé USB
def test_copy_to_usb(tmp_path, monkeypatch):
    """Copie de la sauvegarde vers une clé USB (dossier choisi)."""
    import sqlite3
    from pathlib import Path

    fake_db = tmp_path / "clinique.db"
    conn = sqlite3.connect(str(fake_db))
    conn.execute("CREATE TABLE t (id INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()
    backups_dir = tmp_path / "backups"
    monkeypatch.setattr(backup_service, "DB_PATH", fake_db)
    monkeypatch.setattr(backup_service, "BACKUPS_DIR", backups_dir)
    zip_path = backup_service.do_backup()
    assert zip_path.exists()
    usb = tmp_path / "usb"
    usb.mkdir()
    copied = backup_service.copy_to_usb(str(usb))
    assert copied.exists()
    assert copied.name == zip_path.name
    with pytest.raises(ValueError):
        backup_service.copy_to_usb(str(tmp_path / "absent"))


# ------------------------------------------------------------------ 34 carte QR
def test_patient_qr_card(db_session, auth_client):
    """Carte patient : QR généré côté serveur, page 200 avec le code."""
    patient = _patient(db_session)
    b64 = carte_service.qr_png_base64(patient)
    import base64

    assert base64.b64decode(b64).startswith(b"\x89PNG")
    assert carte_service.qr_content(patient) == patient.code
    response = auth_client.get(f"/patients/{patient.id}/carte")
    assert response.status_code == 200
    assert patient.code in response.text


# ------------------------------------------------------------------ 38 clôture de caisse
def test_cash_closing(db_session, auth_client):
    """Clôture du jour : totaux par méthode, une seule clôture par jour, ticket PDF."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    invoice = billing_service.create_invoice(
        db_session, patient.id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 5000}])
    billing_service.add_payment(
        db_session, invoice, PaymentCreate(amount=5000, method="espece"),
        admin, "KEY-CLOSE-1")
    totals = cloture_service.day_totals(db_session)
    assert totals["total"] == 5000
    assert totals["by_method"]["espece"] == 5000
    assert totals["count"] == 1
    closing = cloture_service.close_day(db_session, admin)
    assert closing.total == 5000
    with pytest.raises(ValueError):
        cloture_service.close_day(db_session, admin)
    assert auth_client.get("/cloture").status_code == 200
    pdf = auth_client.get(f"/cloture/{closing.id}/ticket.pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")


# ------------------------------------------------------------------ 39 soins infirmiers
def test_nursing_care(db_session, auth_client):
    """Soins infirmiers : création, marquage fait, liste."""
    admin = _admin(db_session)
    care = soins_service.create_care(
        db_session,
        NursingCareCreate(patient_id=_patient(db_session).id,
                          care_type="pansement", scheduled_date=date.today(),
                          nurse="Awa"),
        admin)
    assert care.status == "a_faire"
    soins_service.mark_done(db_session, care, admin)
    assert care.status == "fait"
    assert auth_client.get("/soins").status_code == 200


# ------------------------------------------------------------------ 40 ordonnance : génération
def test_nouvelle_ordonnance_formulaire(db_session, auth_client):
    """Écran de génération : patient à choisir, nom de la clinique pré-rempli.

    L'ordonnance ne saisit plus de médicaments (le docteur écrit à la
    main) : le formulaire n'affiche donc plus le stock ni les alertes
    RUPTURE ; la pharmacie garde sa propre gestion du stock.
    """
    response = auth_client.get("/ordonnances/nouvelle")
    assert response.status_code == 200
    assert 'name="patient_id"' in response.text
    assert 'name="clinic_name"' in response.text
    assert 'value="Clinique"' in response.text
    assert "Médicament" not in response.text
    assert "RUPTURE" not in response.text


# ------------------------------------------------------------------ 42 rapport sanitaire
def test_health_report(db_session, auth_client):
    """Rapport sanitaire mensuel : consultations par motif, PDF et CSV."""
    _consultation(db_session, motif="Paludisme")
    today = date.today()
    report = rapports_sanitaires_service.health_report(db_session, today.year, today.month)
    assert report["consultations_count"] == 1
    assert dict(report["motifs"])["Paludisme"] == 1
    assert auth_client.get("/rapports/sanitaire").status_code == 200
    pdf = auth_client.get("/rapports/sanitaire.pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    csv_resp = auth_client.get("/rapports/sanitaire.csv")
    assert csv_resp.status_code == 200
    assert "Paludisme" in csv_resp.text


# ------------------------------------------------------------------ 43 consentements
def test_consent_pdf(db_session, auth_client):
    """Consentement éclairé : création + export PDF."""
    admin = _admin(db_session)
    consent = consentements_service.create_consent(
        db_session,
        ConsentCreate(patient_id=_patient(db_session).id,
                      act_type="Transfusion sanguine",
                      consent_text="Texte du consentement.",
                      signer_name="Aïcha Diarra",
                      signed_at=date.today()),
        admin)
    assert consent.signer_name == "Aïcha Diarra"
    assert auth_client.get("/consentements").status_code == 200
    pdf = auth_client.get(f"/consentements/{consent.id}/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")


# ------------------------------------------------------------------ 44 liste d'attente
def test_waiting_list_proposal(db_session, auth_client):
    """Liste d'attente : le premier est proposé sur le créneau libéré."""
    admin = _admin(db_session)
    entry = liste_attente_service.add_to_waiting_list(
        db_session,
        WaitingListCreate(patient_id=_patient(db_session).id,
                          practitioner_id=_practitioner(db_session).id,
                          reason="Contrôle"),
        admin)
    assert liste_attente_service.first_for_practitioner(
        db_session, _practitioner(db_session).id).id == entry.id
    start = datetime.now().replace(hour=15, minute=0, second=0, microsecond=0)
    appt = liste_attente_service.create_appointment_from_waiting(
        db_session, entry, start, start + timedelta(minutes=30), admin)
    assert appt.patient_id == _patient(db_session).id
    assert entry.status == "contacte"
    assert auth_client.get("/liste-attente").status_code == 200


# ------------------------------------------------------------------ 48 forfaits
def test_package_covers_consultation(db_session):
    """Forfait : la consultation d'un abonné est couverte, le compteur avance."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    package = forfaits_service.create_package(
        db_session,
        PackageCreate(name="Famille", price=50000, duration_days=365,
                      consultations_included=12),
        admin)
    subscription = forfaits_service.subscribe(
        db_session,
        SubscriptionCreate(patient_id=patient.id, package_id=package.id,
                           start_date=date.today()),
        admin)
    assert subscription.end_date == date.today() + timedelta(days=365)
    consultation = _consultation(db_session)
    assert consultation.covered_by_package is True
    assert consultation.subscription_id == subscription.id
    db_session.refresh(subscription)
    assert subscription.consultations_used == 1
    invoice = billing_service.create_invoice(
        db_session, patient.id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 5000}],
        consultation_id=consultation.id)
    assert invoice.covered_by_package is True


def test_package_exhausted_no_coverage(db_session):
    """Forfait épuisé : plus de couverture."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    package = forfaits_service.create_package(
        db_session,
        PackageCreate(name="Solo", price=5000, duration_days=30,
                      consultations_included=1),
        admin)
    forfaits_service.subscribe(
        db_session,
        SubscriptionCreate(patient_id=patient.id, package_id=package.id,
                           start_date=date.today()),
        admin)
    _consultation(db_session)
    second = _consultation(db_session, motif="Contrôle")
    assert second.covered_by_package is False


# ------------------------------------------------------------------ 49 allergies
def test_allergy_detection(db_session, auth_client):
    """Allergies : détection d'un médicament correspondant à une allergie."""
    patient = _patient(db_session)
    patient.allergies = "Pénicilline, Aspirine"
    db_session.commit()
    words = allergies_service.allergy_words(patient)
    assert "pénicilline" in words
    assert allergies_service.medication_matches_allergy("Amoxicilline", words) is None
    assert allergies_service.medication_matches_allergy("Pénicilline V", words) == "pénicilline"
    warnings = allergies_service.prescription_allergy_warnings(
        patient, ["Pénicilline V", "Paracétamol"])
    assert len(warnings) == 1
    # L'alerte s'affiche sur le détail de la consultation dont l'ordonnance
    # (ancienne, avec lignes saisies) contient le médicament allergène.
    from app.services import consultations as consult_service

    consultation = _consultation(db_session)
    consult_service.create_prescription(
        db_session, consultation, _admin(db_session),
        [{"label": "Pénicilline V", "posology": "1x/j"}])
    response = auth_client.get(f"/consultations/{consultation.id}")
    assert response.status_code == 200
    assert "ALERTE ALLERGIE" in response.text


# ------------------------------------------------------------------ 54 archives
def test_auto_archive_and_restore(db_session, auth_client):
    """Archivage automatique après 5 ans d'inactivité, restauration possible."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    patient.created_at = datetime.now() - timedelta(days=365 * 6)
    db_session.commit()
    archived = archives_service.archive_inactive_patients(db_session, admin, years=5)
    assert len(archived) == 1
    assert archived[0].archived is True
    assert patients_service.search_patients(db_session, "") == []
    archives_service.restore_patient(db_session, patient, admin)
    assert patient.archived is False
    assert auth_client.get("/archives").status_code == 200


# ------------------------------------------------------------------ 55 interactions
def test_drug_interactions(db_session, auth_client):
    """Interactions médicamenteuses : alerte quand les deux sont prescrits."""
    admin = _admin(db_session)
    interactions_service.create_interaction(
        db_session,
        DrugInteractionCreate(medication_a="Warfarine", medication_b="Aspirine",
                              message="Risque hémorragique majoré."),
        admin)
    alerts = interactions_service.check_interactions(
        db_session, ["Warfarine 5 mg", "Aspirine 100 mg"])
    assert len(alerts) == 1
    assert "hémorragique" in alerts[0]["message"]
    assert interactions_service.check_interactions(
        db_session, ["Warfarine 5 mg", "Paracétamol"]) == []
    assert auth_client.get("/interactions").status_code == 200


# ------------------------------------------------------------------ 57 comptabilité
def test_accounting_journal(db_session, auth_client):
    """Journal comptable : recettes par méthode, dépenses par catégorie, solde."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    invoice = billing_service.create_invoice(
        db_session, patient.id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 5000}])
    billing_service.add_payment(
        db_session, invoice, PaymentCreate(amount=5000, method="espece"),
        admin, "KEY-ACCT-1")
    gerant_service.add_expense(
        db_session,
        ExpenseCreate(label="Loyer", category="Loyer", amount=20000,
                      date=date.today()),
        admin)
    today = date.today()
    journal = comptabilite_service.accounting_journal(db_session, today.year, today.month)
    assert journal["receipts"] == 5000
    assert journal["receipts_by_method"]["espece"] == 5000
    assert journal["expenses_by_category"]["Loyer"] == 20000
    assert journal["balance"] == 5000 - 20000
    assert auth_client.get("/rapports/comptable").status_code == 200
    xlsx = auth_client.get("/rapports/comptable.xlsx")
    assert xlsx.status_code == 200
    csv_resp = auth_client.get("/rapports/comptable.csv")
    assert csv_resp.status_code == 200
    assert "espece" in csv_resp.text


# ------------------------------------------------------------------ 62 satisfaction
def test_satisfaction_dashboard(db_session, auth_client):
    """Satisfaction : une fiche par consultation, score moyen par praticien."""
    admin = _admin(db_session)
    first = _consultation(db_session)
    satisfaction_service.save_survey(
        db_session, first, SatisfactionCreate(rating=5, comment="Très bien"), admin)
    with pytest.raises(ValueError):
        satisfaction_service.save_survey(
            db_session, first, SatisfactionCreate(rating=4), admin)
    second = _consultation(db_session, motif="Contrôle")
    satisfaction_service.save_survey(
        db_session, second, SatisfactionCreate(rating=3), admin)
    today = date.today()
    dashboard = satisfaction_service.quality_dashboard(db_session, today.year)
    assert dashboard["count"] == 2
    assert dashboard["overall"] == 4.0
    assert dashboard["by_practitioner"][0][1] == 4.0
    assert auth_client.get("/qualite").status_code == 200
    assert auth_client.get(f"/consultations/{first.id}/satisfaction",
                           follow_redirects=False).status_code == 303
