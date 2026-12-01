"""Schémas Pydantic : validation stricte des données entrantes."""
import re
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator


class PatientCreate(BaseModel):
    """Création d'un patient."""

    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    sex: str = Field(pattern="^(M|F|EG|EF)$")
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    address: str | None = None
    blood_group: str | None = Field(default=None, max_length=5)
    allergies: str | None = None
    medical_history: str | None = None

    @field_validator("birth_date")
    @classmethod
    def birth_not_in_future(cls, v: date | None) -> date | None:
        """La date de naissance ne peut pas être dans le futur."""
        if v and v > date.today():
            raise ValueError("La date de naissance ne peut pas être dans le futur.")
        return v


class AppointmentCreate(BaseModel):
    """Création d'un rendez-vous."""

    patient_id: int
    practitioner_id: int
    start_at: datetime
    end_at: datetime
    reason: str | None = None
    notes: str | None = None
    is_home_visit: bool = False
    home_address: str | None = None
    travel_fee: int = Field(default=0, ge=0)

    @field_validator("end_at")
    @classmethod
    def end_after_start(cls, v: datetime, info) -> datetime:
        """La fin doit être après le début."""
        start = info.data.get("start_at")
        if start and v <= start:
            raise ValueError("La fin du rendez-vous doit être après le début.")
        return v


class ConsultationCreate(BaseModel):
    """Création d'une consultation."""

    patient_id: int
    practitioner_id: int
    appointment_id: int | None = None
    motif: str = Field(min_length=1, max_length=300)
    observations: str | None = None
    diagnosis: str | None = None
    bp_systolic: int | None = Field(default=None, ge=0, le=300)
    bp_diastolic: int | None = Field(default=None, ge=0, le=200)
    temperature: float | None = Field(default=None, ge=30, le=45)
    pulse: int | None = Field(default=None, ge=0, le=250)
    spo2: int | None = Field(default=None, ge=0, le=100)
    weight: float | None = Field(default=None, ge=0)
    height: float | None = Field(default=None, ge=0)


class MedicationCreate(BaseModel):
    """Création d'un médicament."""

    name: str = Field(min_length=1, max_length=120)
    form: str | None = Field(default=None, max_length=50)
    dosage: str | None = Field(default=None, max_length=50)
    price: int = Field(ge=0)
    quantity: int = Field(ge=0)
    alert_threshold: int = Field(ge=0, default=5)


class PaymentCreate(BaseModel):
    """Encaissement : montant positif, méthode autorisée."""

    amount: int = Field(gt=0)
    method: str = Field(pattern="^(espece|carte|mobile|assurance)$")
    reference: str | None = Field(default=None, max_length=100)


class InvoiceCreate(BaseModel):
    """Création d'une facture."""

    patient_id: int
    consultation_id: int | None = None
    lines: list[dict] = Field(min_length=1)


class UserCreate(BaseModel):
    """Création d'un compte utilisateur."""

    username: str = Field(min_length=3, max_length=50)
    full_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=8, max_length=72)
    role: str = Field(pattern="^(admin|medecin|infirmier|reception|caissier)$")

    @field_validator("email")
    @classmethod
    def email_valide(cls, v: str | None) -> str | None:
        """E-mail facultatif, normalisé en minuscules, format vérifié."""
        if v is None:
            return None
        cleaned = v.strip().lower()
        if not cleaned:
            return None
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", cleaned):
            raise ValueError("L'e-mail n'est pas valide.")
        return cleaned


class ActeCreate(BaseModel):
    """Création d'un tarif d'acte."""

    label: str = Field(min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    price: int = Field(ge=0)


class AdmissionCreate(BaseModel):
    """Admission en hospitalisation."""

    patient_id: int
    room: str = Field(min_length=1, max_length=50)
    bed: str = Field(min_length=1, max_length=50)
    reason: str | None = Field(default=None, max_length=300)
    notes: str | None = None


class LabRequestCreate(BaseModel):
    """Demande d'analyse de laboratoire."""

    patient_id: int
    consultation_id: int | None = None
    test_name: str = Field(min_length=1, max_length=200)


class TemplateCreate(BaseModel):
    """Création d'un modèle d'ordonnance."""

    name: str = Field(min_length=1, max_length=200)
    lines: list[dict] = Field(min_length=1)


class VaccinationCreate(BaseModel):
    """Vaccin du carnet de vaccination."""

    vaccine: str = Field(min_length=1, max_length=200)
    dose: str | None = Field(default=None, max_length=100)
    date_given: date | None = None
    next_due: date | None = None
    notes: str | None = None


class RecurringCreate(BaseModel):
    """Création d'un rendez-vous récurrent."""

    patient_id: int
    practitioner_id: int
    reason: str | None = Field(default=None, max_length=200)
    frequency_days: int = Field(ge=1, le=365)
    next_at: datetime


class SupplierCreate(BaseModel):
    """Création d'un fournisseur."""

    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    address: str | None = None


class SupplierOrderCreate(BaseModel):
    """Création d'une commande fournisseur."""

    lines: list[dict] = Field(min_length=1)


class ExpenseCreate(BaseModel):
    """Création d'une charge."""

    label: str = Field(min_length=1, max_length=300)
    category: str | None = Field(default=None, max_length=100)
    amount: int = Field(gt=0)
    date: date
    notes: str | None = None


class LeaveCreate(BaseModel):
    """Création d'un congé de praticien."""

    practitioner_id: int
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("end_date")
    @classmethod
    def end_after_start(cls, v: date, info) -> date:
        """La fin du congé doit être après le début."""
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("La fin du congé doit être après le début.")
        return v


class StaffTaskCreate(BaseModel):
    """Création d'une tâche du jour pour un employé."""

    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    assigned_to_id: int
    due_date: date


class StaffLeaveCreate(BaseModel):
    """Création d'un congé ou d'une absence d'un employé."""

    user_id: int
    start_date: date
    end_date: date
    kind: str = Field(default="conge", pattern="^(conge|absence)$")
    reason: str | None = Field(default=None, max_length=200)

    @field_validator("end_date")
    @classmethod
    def end_after_start(cls, v: date, info) -> date:
        """La fin doit être après le début."""
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("La fin du congé doit être après le début.")
        return v


class CertificateCreate(BaseModel):
    """Création d'un certificat médical."""

    patient_id: int
    consultation_id: int | None = None
    cert_type: str = Field(pattern="^(aptitude|arret_travail|medical)$")
    days: int | None = Field(default=None, ge=1, le=365)
    content: str | None = None


class InsuranceCreate(BaseModel):
    """Création d'une assurance conventionnée."""

    name: str = Field(min_length=1, max_length=100)
    notes: str | None = None


class InsuranceRateCreate(BaseModel):
    """Tarif conventionné d'un acte pour une assurance."""

    acte_id: int
    price: int = Field(ge=0)


class NursingCareCreate(BaseModel):
    """Création d'un soin infirmier à suivre."""

    patient_id: int
    care_type: str = Field(pattern="^(pansement|injection|perfusion|autre)$")
    scheduled_date: date
    nurse: str | None = None
    notes: str | None = None


class ConsentCreate(BaseModel):
    """Création d'un consentement éclairé signé."""

    patient_id: int
    practitioner_id: int | None = None
    consultation_id: int | None = None
    act_type: str = Field(min_length=1, max_length=200)
    consent_text: str = Field(min_length=1)
    signer_name: str = Field(min_length=1, max_length=100)
    signed_at: date


class WaitingListCreate(BaseModel):
    """Inscription d'un patient sur la liste d'attente."""

    patient_id: int
    practitioner_id: int
    reason: str | None = None
    desired_date: date | None = None


class PackageCreate(BaseModel):
    """Création d'un forfait de soins."""

    name: str = Field(min_length=1, max_length=100)
    price: int = Field(ge=0)
    duration_days: int = Field(ge=1)
    consultations_included: int = Field(ge=1)
    notes: str | None = None


class SubscriptionCreate(BaseModel):
    """Abonnement d'un patient à un forfait."""

    patient_id: int
    package_id: int
    start_date: date


class DrugInteractionCreate(BaseModel):
    """Création d'une interaction médicamenteuse (paire + message)."""

    medication_a: str = Field(min_length=1, max_length=100)
    medication_b: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1)


class SatisfactionCreate(BaseModel):
    """Fiche de satisfaction après consultation (note 1 à 5 + commentaire)."""

    rating: int = Field(ge=1, le=5)
    comment: str | None = None
