"""Tests des 20 améliorations : hospitalisation, laboratoire, tarifs,
assurance, RDV récurrents, fournisseurs, vaccination, gérant, médecins,
modèles, exports PDF/Excel, calendrier, salle d'attente, recherche."""
from datetime import date, datetime, timedelta

import pytest

from conftest import csrf_token
from app.models import (Acte, Admission, Expense, Invoice, LabRequest,
                        Medication, Patient, Payment, Practitioner,
                        PrescriptionTemplate, RecurringAppointment, Supplier,
                        SupplierOrder, User, Vaccination)
from app.schemas import (ActeCreate, AdmissionCreate, ExpenseCreate,
                         LabRequestCreate, LeaveCreate, PaymentCreate,
                         RecurringCreate, SupplierCreate, SupplierOrderCreate,
                         TemplateCreate, VaccinationCreate)
from app.services import billing as billing_service
from app.services import fournisseurs as fournisseurs_service
from app.services import gerant as gerant_service
from app.services import hospitalisation as hospi_service
from app.services import laboratoire as labo_service
from app.services import medecins as medecins_service
from app.services import modeles as modeles_service
from app.services import pharmacy as pharmacy_service
from app.services import recurrents as recurrents_service
from app.services import reports as reports_service
from app.services import tarifs as tarifs_service
from app.services import vaccination as vaccination_service


def _admin(db_session) -> User:
    return db_session.query(User).filter(User.username == "admin").first()


def _practitioner(db_session) -> Practitioner:
    return db_session.query(Practitioner).first()


def _patient(db_session) -> Patient:
    return db_session.query(Patient).first()


# ---------------------------------------------------------------- tarifs (9)
def test_create_acte_and_total(db_session):
    """Tarif créé puis total d'une facture calculé depuis les actes."""
    admin = _admin(db_session)
    acte = tarifs_service.create_acte(
        db_session, ActeCreate(label="Consultation", price=5000), admin)
    assert acte.price == 5000
    total = tarifs_service.total_from_actes(db_session, [acte.id])
    assert total == 5000


def test_archive_acte(db_session):
    """Un acte archivé ne sort plus dans la liste des tarifs actifs."""
    admin = _admin(db_session)
    acte = tarifs_service.create_acte(
        db_session, ActeCreate(label="Pansement", price=2000), admin)
    tarifs_service.archive_acte(db_session, acte, admin)
    assert tarifs_service.list_actes(db_session, only_active=True) == []


# ------------------------------------------------------- assurance (10)
def test_invoice_with_insurance(db_session):
    """Facture avec tiers payant : part patient = total - part assurance."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    invoice = billing_service.create_invoice(
        db_session, patient.id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 10000}],
        insurance_name="INPS", insurance_amount=7000)
    assert invoice.total == 10000
    assert invoice.insurance_name == "INPS"
    assert billing_service.patient_due(db_session, invoice) == 3000
    # Paiement de la part patient uniquement : facture payée.
    billing_service.add_payment(
        db_session, invoice, PaymentCreate(amount=3000, method="espece"),
        admin, "KEY-1")
    assert db_session.get(Invoice, invoice.id).status == "payee"


def test_insurance_capped_to_total(db_session):
    """La part assurance ne peut pas dépasser le total de la facture."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    with pytest.raises(ValueError):
        billing_service.create_invoice(
            db_session, patient.id, admin,
            [{"description": "Consultation", "quantity": 1, "unit_price": 5000}],
            insurance_name="INPS", insurance_amount=6000)


# ------------------------------------------------- hospitalisation (11)
def test_admit_and_discharge(db_session):
    """Admission puis sortie : un seul lit occupé par patient à la fois."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    admission = hospi_service.admit_patient(
        db_session, AdmissionCreate(patient_id=patient.id, room="101",
                                    bed="A", reason="Observation"), admin)
    assert admission.status == "admis"
    assert hospi_service.current_admission(db_session, patient.id) is not None
    with pytest.raises(ValueError):
        hospi_service.admit_patient(
            db_session, AdmissionCreate(patient_id=patient.id, room="102",
                                        bed="B"), admin)
    hospi_service.discharge_patient(db_session, admission, admin)
    assert db_session.get(Admission, admission.id).status == "sorti"


# ------------------------------------------------------- laboratoire (12)
def test_lab_request_flow(db_session):
    """Demande -> en cours -> résultat : statut terminee avec résultat."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    req = labo_service.create_request(
        db_session, LabRequestCreate(patient_id=patient.id, test_name="NFS"),
        admin)
    assert req.status == "demandee"
    labo_service.change_status(db_session, req, "en_cours", admin)
    assert db_session.get(LabRequest, req.id).status == "en_cours"
    labo_service.save_result(db_session, req, "Hb 12 g/dL", admin)
    req = db_session.get(LabRequest, req.id)
    assert req.status == "terminee"
    assert req.result == "Hb 12 g/dL"


# --------------------------------------------------------- médecins (13)
def test_leave_blocks_appointment(db_session):
    """Un RDV un jour de congé du praticien est refusé."""
    admin = _admin(db_session)
    practitioner = _practitioner(db_session)
    patient = _patient(db_session)
    tomorrow = date.today() + timedelta(days=1)
    medecins_service.add_leave(
        db_session, LeaveCreate(practitioner_id=practitioner.id,
                                start_date=tomorrow, end_date=tomorrow), admin)
    assert medecins_service.is_on_leave(db_session, practitioner.id, tomorrow)
    from app.schemas import AppointmentCreate
    from app.services import appointments as appt_service

    with pytest.raises(ValueError):
        appt_service.create_appointment(
            db_session, AppointmentCreate(
                patient_id=patient.id, practitioner_id=practitioner.id,
                start_at=datetime.combine(tomorrow, datetime.min.time()).replace(hour=9),
                end_at=datetime.combine(tomorrow, datetime.min.time()).replace(hour=9, minute=30)),
            admin)


def test_toggle_practitioner(db_session):
    """Désactivation / réactivation d'un praticien."""
    admin = _admin(db_session)
    practitioner = _practitioner(db_session)
    medecins_service.toggle_active(db_session, practitioner, admin)
    assert db_session.get(Practitioner, practitioner.id).is_active is False


# ------------------------------------------- modèles d'ordonnances (15)
def test_template_create(db_session):
    """Modèle d'ordonnance avec lignes, retrouvé par praticien."""
    admin = _admin(db_session)
    practitioner = _practitioner(db_session)
    template = modeles_service.create_template(
        db_session, practitioner.id,
        TemplateCreate(name="Paludisme simple", lines=[
            {"label": "Coartem", "posology": "1 cp x 2/j", "duration": "3 jours"},
        ]), admin)
    assert template.lines[0]["label"] == "Coartem"
    found = modeles_service.list_templates(db_session, practitioner.id)
    assert len(found) == 1


# ------------------------------------------------------ vaccination (16)
def test_vaccination_due_and_done(db_session):
    """Vaccin enregistré, rappel détecté, puis marqué fait."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    vacc = vaccination_service.add_vaccination(
        db_session, patient,
        VaccinationCreate(vaccine="Tétanos",
                          date_given=date.today(),
                          next_due=date.today() + timedelta(days=10)), admin)
    assert vaccination_service.vaccines_due_soon(db_session, days=30)
    vaccination_service.mark_done(db_session, vacc, admin)
    vacc = db_session.get(Vaccination, vacc.id)
    assert vacc.date_given == date.today()
    assert vacc.next_due is None
    assert not vaccination_service.vaccines_due_soon(db_session, days=30)


# --------------------------------------------------- RDV récurrents (17)
def test_recurring_generate(db_session):
    """Un suivi échu génère un RDV puis repousse la prochaine échéance."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    practitioner = _practitioner(db_session)
    start = datetime.now().replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    rec = recurrents_service.create_recurring(
        db_session, RecurringCreate(
            patient_id=patient.id, practitioner_id=practitioner.id,
            reason="Contrôle tension", frequency_days=30,
            next_at=start), admin)
    assert rec.active is True
    result = recurrents_service.generate_due(db_session, admin)
    assert result["created"] == 1
    db_session.refresh(rec)
    assert rec.next_at > start
    # Une 2e génération immédiate ne crée rien.
    assert recurrents_service.generate_due(db_session, admin)["created"] == 0


# ----------------------------------------------------- fournisseurs (22)
def test_supplier_order_delivers_stock(db_session):
    """Commande livrée : le stock du médicament augmente."""
    admin = _admin(db_session)
    med = db_session.query(Medication).first()
    before = med.quantity
    supplier = fournisseurs_service.create_supplier(
        db_session, SupplierCreate(name="PharmaPlus"), admin)
    order = fournisseurs_service.create_order(
        db_session, supplier,
        SupplierOrderCreate(lines=[{
            "label": med.name, "medication_id": str(med.id),
            "quantity": 20, "unit_price": 100}]), admin)
    assert order.total == 2000
    fournisseurs_service.deliver_order(db_session, order, admin)
    db_session.refresh(med)
    assert med.quantity == before + 20
    assert db_session.get(SupplierOrder, order.id).status == "livree"
    with pytest.raises(ValueError):
        fournisseurs_service.deliver_order(db_session, order, admin)


def test_supplier_order_cancel(db_session):
    """Annulation d'une commande en attente."""
    admin = _admin(db_session)
    supplier = fournisseurs_service.create_supplier(
        db_session, SupplierCreate(name="PharmaSud"), admin)
    order = fournisseurs_service.create_order(
        db_session, supplier,
        SupplierOrderCreate(lines=[{
            "label": "Bandages", "quantity": 5, "unit_price": 1000}]), admin)
    fournisseurs_service.cancel_order(db_session, order, admin)
    assert db_session.get(SupplierOrder, order.id).status == "annulee"


# ------------------------------------------------------- gérant (21)
def test_manager_summary(db_session):
    """Tableau du gérant : CA, charges, bénéfice du mois."""
    admin = _admin(db_session)
    patient = _patient(db_session)
    invoice = billing_service.create_invoice(
        db_session, patient.id, admin,
        [{"description": "Consultation", "quantity": 1, "unit_price": 10000}])
    billing_service.add_payment(
        db_session, invoice, PaymentCreate(amount=10000, method="espece"),
        admin, "KEY-G")
    gerant_service.add_expense(
        db_session, ExpenseCreate(label="Loyer", amount=40000,
                                  date=date.today()), admin)
    summary = gerant_service.manager_summary(db_session, date.today().year,
                                             date.today().month)
    assert summary["revenue"] == 10000
    assert summary["charges"] == 40000
    assert summary["profit"] == -30000


# ------------------------------------------- recherche & péremption (1, 6)
def test_search_medications(db_session):
    """Recherche instantanée : filtre par nom (insensible à la casse)."""
    assert len(pharmacy_service.search_medications(db_session, "parac")) == 1
    assert len(pharmacy_service.search_medications(db_session, "zzz")) == 0
    assert len(pharmacy_service.search_medications(db_session, "")) == 1


def test_expired_medications(db_session):
    """Médicaments périmés détectés par la date de péremption."""
    admin = _admin(db_session)
    med = db_session.query(Medication).first()
    med.expiry_date = date.today() - timedelta(days=1)
    db_session.commit()
    assert pharmacy_service.expired_medications(db_session)


def test_last_seven_days(db_session):
    """Graphique 7 jours : 7 entrées, une par jour."""
    series = reports_service.last_seven_days(db_session)
    assert len(series) == 7
    assert series[-1]["label"] == date.today().strftime("%d/%m")
    assert all("receipts" in d and "consultations" in d for d in series)


# ----------------------------------------------------------- routes HTTP
@pytest.mark.parametrize("path", [
    "/actes", "/hospitalisation", "/laboratoire", "/medecins",
    "/salle-attente", "/ordonnances/modeles", "/rendez-vous/recurrents",
    "/fournisseurs", "/gerant", "/agenda/mois",
])
def test_new_pages_200(auth_client, path):
    """Chaque nouveau module s'ouvre en 200 pour l'admin."""
    response = auth_client.get(path)
    assert response.status_code == 200


def test_reports_exports(auth_client):
    """Export PDF mensuel et Excel : 200 + bon type de contenu."""
    pdf = auth_client.get("/rapports/mensuel.pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:4] == b"%PDF"
    xlsx = auth_client.get("/rapports/export.xlsx")
    assert xlsx.status_code == 200
    assert "spreadsheetml" in xlsx.headers["content-type"]
    assert xlsx.content[:2] == b"PK"


def test_ticket_pdf(auth_client, db_session):
    """Ticket de caisse d'un paiement : PDF 200 avec numéro de ticket."""
    from test_billing import _create_invoice

    invoice = _create_invoice(auth_client, db_session)
    import uuid

    auth_client.post(f"/factures/{invoice.id}/payer", data={
        "csrf_token": csrf_token(auth_client), "amount": 5000,
        "method": "espece", "idempotency_key": str(uuid.uuid4()),
    })
    db_session.expire_all()
    payment = db_session.query(Payment).first()
    response = auth_client.get(
        f"/factures/{invoice.id}/ticket?paiement={payment.id}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"


def test_hospitalisation_http(auth_client, db_session):
    """Admission via HTTP : 200 et admission enregistrée."""
    response = auth_client.post("/hospitalisation", data={
        "csrf_token": csrf_token(auth_client), "patient_id": 1,
        "room": "201", "bed": "B", "reason": "Observation",
    })
    assert response.status_code == 200
    assert db_session.query(Admission).count() == 1


def test_lab_http(auth_client, db_session):
    """Demande d'analyse via HTTP : 200 et demande enregistrée."""
    response = auth_client.post("/laboratoire", data={
        "csrf_token": csrf_token(auth_client), "patient_id": 1,
        "test_name": "NFS",
    })
    assert response.status_code == 200
    assert db_session.query(LabRequest).count() == 1


def test_recurring_http(auth_client, db_session):
    """Suivi récurrent via HTTP : 200 et suivi enregistré."""
    start = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    response = auth_client.post("/rendez-vous/recurrents", data={
        "csrf_token": csrf_token(auth_client), "patient_id": 1,
        "practitioner_id": 1, "reason": "Tension",
        "frequency_days": 30, "next_at": start,
    })
    assert response.status_code == 200
    assert db_session.query(RecurringAppointment).count() == 1
