"""Modèles SQLAlchemy 2.x (style moderne typé) — 14 tables.

Toutes les tables ont : id, created_at, updated_at, created_by.
Aucune suppression physique : champ `archived` (soft delete).
Montants en FCFA (entiers, pas de flottants).
"""
from datetime import date, datetime

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class TimestampMixin:
    """Champs communs à toutes les tables."""

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )


class User(TimestampMixin, Base):
    """Compte utilisateur local (rôle : admin, medecin, infirmier, reception, caissier)."""

    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="reception", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )  # Vrai tant que l'utilisateur n'a pas changé son mot de passe initial.

    practitioner: Mapped["Practitioner | None"] = relationship(
        "Practitioner", back_populates="user", uselist=False,
        foreign_keys="Practitioner.user_id",
    )
    work_schedules: Mapped[list["WorkSchedule"]] = relationship(
        "WorkSchedule", back_populates="user",
        foreign_keys="WorkSchedule.user_id",
    )
    assigned_tasks: Mapped[list["StaffTask"]] = relationship(
        "StaffTask", back_populates="assigned_to",
        foreign_keys="StaffTask.assigned_to_id",
    )
    staff_leaves: Mapped[list["StaffLeave"]] = relationship(
        "StaffLeave", back_populates="user",
        foreign_keys="StaffLeave.user_id",
    )


# E-mail unique sans tenir compte de la casse : « Marie@Clinique.ml » et
# « marie@clinique.ml » ne peuvent pas coexister. Les e-mails vides
# (NULL) ne comptent pas : un index unique ignore les NULL.
Index("uq_users_email_lower", func.lower(User.__table__.c.email), unique=True)


class Practitioner(TimestampMixin, Base):
    """Praticien lié à un compte de rôle medecin."""

    __tablename__ = "practitioners"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), unique=True, nullable=False
    )
    speciality: Mapped[str] = mapped_column(String(100), nullable=False)
    order_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped["User"] = relationship(
        "User", back_populates="practitioner",
        foreign_keys="Practitioner.user_id",
    )
    appointments: Mapped[list["Appointment"]] = relationship(
        "Appointment", back_populates="practitioner"
    )
    leaves: Mapped[list["PractitionerLeave"]] = relationship(
        "PractitionerLeave", back_populates="practitioner"
    )
    templates: Mapped[list["PrescriptionTemplate"]] = relationship(
        "PrescriptionTemplate", back_populates="practitioner"
    )


SEX_CHOICES = (
    ("M", "Homme"),
    ("F", "Femme"),
    ("EG", "Enfant (garçon)"),
    ("EF", "Enfant (fille)"),
)
SEX_LABELS = dict(SEX_CHOICES)


class Patient(TimestampMixin, Base):
    """Patient de la clinique (code auto PAT-000001)."""

    __tablename__ = "patients"

    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    sex: Mapped[str] = mapped_column(String(2), nullable=False)
    # M = Homme, F = Femme, EG = Enfant (garçon), EF = Enfant (fille)
    birth_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    blood_group: Mapped[str | None] = mapped_column(String(5), nullable=True)
    allergies: Mapped[str | None] = mapped_column(Text, nullable=True)
    medical_history: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    @property
    def sex_label(self) -> str:
        """Libellé du sexe : « Homme », « Femme », « Enfant (garçon) », « Enfant (fille) »."""
        return SEX_LABELS.get(self.sex, self.sex)

    appointments: Mapped[list["Appointment"]] = relationship(
        "Appointment", back_populates="patient"
    )
    consultations: Mapped[list["Consultation"]] = relationship(
        "Consultation", back_populates="patient"
    )
    invoices: Mapped[list["Invoice"]] = relationship(
        "Invoice", back_populates="patient"
    )
    prescriptions: Mapped[list["Prescription"]] = relationship(
        "Prescription", back_populates="patient"
    )
    admissions: Mapped[list["Admission"]] = relationship(
        "Admission", back_populates="patient"
    )
    lab_requests: Mapped[list["LabRequest"]] = relationship(
        "LabRequest", back_populates="patient"
    )
    vaccinations: Mapped[list["Vaccination"]] = relationship(
        "Vaccination", back_populates="patient"
    )
    recurring_appointments: Mapped[list["RecurringAppointment"]] = relationship(
        "RecurringAppointment", back_populates="patient"
    )
    certificates: Mapped[list["Certificate"]] = relationship(
        "Certificate", back_populates="patient"
    )
    nursing_cares: Mapped[list["NursingCare"]] = relationship(
        "NursingCare", back_populates="patient"
    )
    consents: Mapped[list["Consent"]] = relationship(
        "Consent", back_populates="patient"
    )
    waiting_entries: Mapped[list["WaitingListEntry"]] = relationship(
        "WaitingListEntry", back_populates="patient"
    )
    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription", back_populates="patient"
    )

    __table_args__ = (Index("ix_patients_last_name_phone", "last_name", "phone"),)


class Appointment(TimestampMixin, Base):
    """Rendez-vous (statuts : planifie, confirme, en_cours, termine, annule, absent)."""

    __tablename__ = "appointments"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=True
    )
    # Nom du médecin gardé en texte quand le praticien est supprimé :
    # le rendez-vous passé reste dans l'agenda avec son médecin.
    practitioner_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True)
    start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="planifie", nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_home_visit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    home_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    travel_fee: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_urgent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="appointments")
    practitioner: Mapped["Practitioner | None"] = relationship(
        "Practitioner", back_populates="appointments"
    )

    @property
    def practitioner_display(self) -> str:
        """Nom du médecin à afficher (nom gardé en texte si le praticien
        a été supprimé)."""
        if self.practitioner is not None:
            return self.practitioner.user.full_name
        return self.practitioner_name or "—"

    __table_args__ = (
        Index("ix_appointments_start_practitioner", "start_at", "practitioner_id"),
    )


class Consultation(TimestampMixin, Base):
    """Consultation médicale, créée depuis un RDV ou directement."""

    __tablename__ = "consultations"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=True
    )
    # Nom du médecin gardé en texte quand le praticien est supprimé :
    # la consultation reste dans le dossier du patient avec son médecin.
    practitioner_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True)
    appointment_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("appointments.id"), nullable=True
    )
    motif: Mapped[str] = mapped_column(String(300), nullable=False)
    observations: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(Text, nullable=True)
    bp_systolic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bp_diastolic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    pulse: Mapped[int | None] = mapped_column(Integer, nullable=True)
    spo2: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    height: Mapped[float | None] = mapped_column(Float, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    covered_by_package: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    subscription_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("subscriptions.id"), nullable=True
    )

    patient: Mapped["Patient"] = relationship("Patient", back_populates="consultations")
    prescription: Mapped["Prescription | None"] = relationship(
        "Prescription", back_populates="consultation", uselist=False
    )
    practitioner: Mapped["Practitioner | None"] = relationship("Practitioner")

    @property
    def practitioner_display(self) -> str:
        """Nom du médecin à afficher (nom gardé en texte si le praticien
        a été supprimé)."""
        if self.practitioner is not None:
            return self.practitioner.user.full_name
        return self.practitioner_name or "—"


class Medication(TimestampMixin, Base):
    """Médicament du stock pharmacie (prix en FCFA, quantité, seuil d'alerte)."""

    __tablename__ = "medications"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    form: Mapped[str | None] = mapped_column(String(50), nullable=True)
    dosage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    price: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alert_threshold: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    movements: Mapped[list["StockMovement"]] = relationship(
        "StockMovement", back_populates="medication"
    )
    lots: Mapped[list["MedicationLot"]] = relationship(
        "MedicationLot", back_populates="medication"
    )


class StockMovement(TimestampMixin, Base):
    """Mouvement de stock : entrée ou sortie."""

    __tablename__ = "stock_movements"

    medication_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medications.id"), nullable=False
    )
    movement_type: Mapped[str] = mapped_column(String(10), nullable=False)  # entree/sortie
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)

    medication: Mapped["Medication"] = relationship(
        "Medication", back_populates="movements"
    )


class Prescription(TimestampMixin, Base):
    """Ordonnance modèle Mali (A5), feuille à écrire à la main.

    Numéro unique séquentiel ORD-000001… ; créée uniquement dans la
    partie « Ordonnance » (jamais depuis une consultation ni un dossier
    patient). Le docteur écrit les médicaments à la main sur des lignes
    vides : les nouvelles ordonnances n'ont pas de lignes saisies (les
    anciennes, avec leurs lignes, continuent de s'afficher).
    « clinic_name » est le nom de la clinique au moment de la génération
    (modifiable sur place à la génération, sinon celui de Réglages).
    """

    __tablename__ = "prescriptions"

    consultation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=True
    )
    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=True
    )
    # Nom du médecin gardé en texte quand le praticien est supprimé :
    # l'ordonnance reste dans le dossier du patient avec son médecin.
    practitioner_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True)
    number: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    clinic_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="brouillon", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    advice: Mapped[str | None] = mapped_column(Text, nullable=True)
    renewal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_appointment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    consultation: Mapped["Consultation"] = relationship(
        "Consultation", back_populates="prescription"
    )
    patient: Mapped["Patient"] = relationship("Patient", back_populates="prescriptions")
    lines: Mapped[list["PrescriptionLine"]] = relationship(
        "PrescriptionLine", back_populates="prescription",
        cascade="all, delete-orphan",
    )
    practitioner: Mapped["Practitioner | None"] = relationship("Practitioner")

    @property
    def practitioner_display(self) -> str:
        """Nom du médecin à afficher (nom gardé en texte si le praticien
        a été supprimé)."""
        if self.practitioner is not None:
            return self.practitioner.user.full_name
        return self.practitioner_name or "—"

    @property
    def renewal_display(self) -> str:
        """Libellé du renouvellement pour l'affichage (« À renouveler »…)."""
        return {"renouveler": "À renouveler",
                "ne_pas_renouveler": "À ne pas renouveler"}.get(
                    self.renewal or "", "—")


class PrescriptionLine(TimestampMixin, Base):
    """Ligne d'ordonnance : médicament du stock ou texte libre.

    Structure modèle Mali : nom en DCI (label), dosage, forme, quantité en
    boîtes, posologie détaillée (dose, horaire matin/midi/soir, durée,
    avant/après repas).
    """

    __tablename__ = "prescription_lines"

    prescription_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("prescriptions.id"), nullable=False
    )
    medication_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("medications.id"), nullable=True
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    dosage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    form: Mapped[str | None] = mapped_column(String(50), nullable=True)
    quantity_boxes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    posology: Mapped[str | None] = mapped_column(String(200), nullable=True)
    schedule: Mapped[str | None] = mapped_column(String(100), nullable=True)
    duration: Mapped[str | None] = mapped_column(String(100), nullable=True)
    meal_timing: Mapped[str | None] = mapped_column(String(20), nullable=True)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)

    prescription: Mapped["Prescription"] = relationship(
        "Prescription", back_populates="lines"
    )
    medication: Mapped["Medication | None"] = relationship("Medication")

    @property
    def meal_timing_display(self) -> str | None:
        """Libellé avant/après repas pour l'affichage (None si non précisé)."""
        return {"avant_repas": "Avant le repas",
                "apres_repas": "Après le repas"}.get(self.meal_timing or "")


class Invoice(TimestampMixin, Base):
    """Facture (numérotation auto FAC-000001). Suppression en cascade
    (lignes + paiements + avoirs) par l'administrateur, journalisée."""

    __tablename__ = "invoices"

    number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    consultation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default="impayee", nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    insurance_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("insurances.id"), nullable=True
    )
    insurance_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    insurance_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    covered_by_package: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    credit_note_of_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("invoices.id"), nullable=True
    )
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="invoices")
    lines: Mapped[list["InvoiceLine"]] = relationship(
        "InvoiceLine", back_populates="invoice", cascade="all, delete-orphan"
    )
    payments: Mapped[list["Payment"]] = relationship(
        "Payment", back_populates="invoice", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_invoices_status", "status"),)


class InvoiceLine(TimestampMixin, Base):
    """Ligne de facture."""

    __tablename__ = "invoice_lines"

    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id"), nullable=False
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="lines")


class Payment(TimestampMixin, Base):
    """Paiement (espèce, carte, mobile, assurance). Clé unique anti double-clic."""

    __tablename__ = "payments"

    invoice_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("invoices.id"), nullable=False
    )
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    reference: Mapped[str | None] = mapped_column(String(100), nullable=True)

    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="payments")

    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_payments_idempotency_key"),
    )


class AuditLog(TimestampMixin, Base):
    """Journal d'audit : toute action sensible, y compris la lecture d'un dossier."""

    __tablename__ = "audit_log"

    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (Index("ix_audit_log_created_at", "created_at"),)


class Setting(TimestampMixin, Base):
    """Paramètres de la clinique (nom, téléphone, couleurs du thème…)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    value: Mapped[str | None] = mapped_column(Text, nullable=True)


class Acte(TimestampMixin, Base):
    """Tarif d'un acte médical (consultation, pansement, analyse…)."""

    __tablename__ = "actes"

    label: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Archivé : l'acte a quitté la page Actes et apparaît dans les
    # Archives, d'où on peut le restaurer (v1.0.6).
    archived: Mapped[bool] = mapped_column(Boolean, default=False,
                                           nullable=False)


class Admission(TimestampMixin, Base):
    """Hospitalisation : admission d'un patient (chambre, lit, sortie)."""

    __tablename__ = "admissions"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    room: Mapped[str] = mapped_column(String(50), nullable=False)
    bed: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="admis", nullable=False)
    admitted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="admissions")


class LabRequest(TimestampMixin, Base):
    """Demande d'analyse de laboratoire (statuts : demandee, en_cours, terminee)."""

    __tablename__ = "lab_requests"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    consultation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=True
    )
    test_name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="demandee", nullable=False)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="lab_requests")


class PrescriptionTemplate(TimestampMixin, Base):
    """Modèle d'ordonnance favori d'un praticien (lignes en JSON)."""

    __tablename__ = "prescription_templates"

    practitioner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    lines_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    practitioner: Mapped["Practitioner"] = relationship(
        "Practitioner", back_populates="templates"
    )

    @property
    def lines(self) -> list[dict]:
        """Lignes du modèle (JSON décodé)."""
        import json

        try:
            lines = json.loads(self.lines_json or "[]")
            return lines if isinstance(lines, list) else []
        except (ValueError, TypeError):
            return []


class Vaccination(TimestampMixin, Base):
    """Vaccin du carnet de vaccination d'un patient."""

    __tablename__ = "vaccinations"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    vaccine: Mapped[str] = mapped_column(String(200), nullable=False)
    dose: Mapped[str | None] = mapped_column(String(100), nullable=True)
    date_given: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_due: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="vaccinations")


class RecurringAppointment(TimestampMixin, Base):
    """Rendez-vous récurrent : suivi chronique automatique (tous les N jours)."""

    __tablename__ = "recurring_appointments"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    frequency_days: Mapped[int] = mapped_column(Integer, nullable=False)
    next_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    patient: Mapped["Patient"] = relationship(
        "Patient", back_populates="recurring_appointments"
    )
    practitioner: Mapped["Practitioner"] = relationship("Practitioner")


class Supplier(TimestampMixin, Base):
    """Fournisseur de médicaments."""

    __tablename__ = "suppliers"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    email: Mapped[str | None] = mapped_column(String(120), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    orders: Mapped[list["SupplierOrder"]] = relationship(
        "SupplierOrder", back_populates="supplier"
    )


class SupplierOrder(TimestampMixin, Base):
    """Commande chez un fournisseur (statuts : commandee, livree, annulee)."""

    __tablename__ = "supplier_orders"

    supplier_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("suppliers.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), default="commandee", nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    supplier: Mapped["Supplier"] = relationship("Supplier", back_populates="orders")
    lines: Mapped[list["SupplierOrderLine"]] = relationship(
        "SupplierOrderLine", back_populates="order", cascade="all, delete-orphan"
    )


class SupplierOrderLine(TimestampMixin, Base):
    """Ligne de commande fournisseur."""

    __tablename__ = "supplier_order_lines"

    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("supplier_orders.id"), nullable=False
    )
    medication_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("medications.id"), nullable=True
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped["SupplierOrder"] = relationship(
        "SupplierOrder", back_populates="lines"
    )


class Expense(TimestampMixin, Base):
    """Charge de la clinique (loyer, salaires, fournitures…) pour le gérant."""

    __tablename__ = "expenses"

    label: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class PractitionerLeave(TimestampMixin, Base):
    """Congé d'un praticien : aucun RDV ne peut être créé sur ces jours."""

    __tablename__ = "practitioner_leaves"

    practitioner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=False
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    practitioner: Mapped["Practitioner"] = relationship(
        "Practitioner", back_populates="leaves"
    )


# Jours de la semaine : 0 = lundi … 6 = dimanche.
WEEKDAY_LABELS = (
    (0, "Lundi"), (1, "Mardi"), (2, "Mercredi"), (3, "Jeudi"),
    (4, "Vendredi"), (5, "Samedi"), (6, "Dimanche"),
)
WEEKDAY_NAMES = dict(WEEKDAY_LABELS)


class WorkSchedule(TimestampMixin, Base):
    """Horaire de travail d'un utilisateur pour un jour de la semaine.

    Une ligne par (utilisateur, jour) : heures d'arrivée et de départ
    (« 08:00 », « 17:00 ») ou jour de repos (is_off). Pour un médecin,
    les rendez-vous ne peuvent être pris que dans ces heures — mais
    seulement quand au moins une ligne existe pour lui : sans aucun
    horaire défini, l'ancien comportement est gardé (disponible à toute
    heure, sauf congé), pour ne pas bloquer les rendez-vous existants.
    """

    __tablename__ = "work_schedules"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=lundi … 6=dimanche
    start_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    end_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    is_off: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    user: Mapped["User"] = relationship(
        "User", back_populates="work_schedules",
        foreign_keys="WorkSchedule.user_id",
    )

    __table_args__ = (
        UniqueConstraint("user_id", "weekday", name="uq_work_schedules_user_day"),
    )


class StaffTask(TimestampMixin, Base):
    """Tâche du jour (ou d'un jour précis) attribuée à un employé.

    Statuts : a_faire, faite. La personne concernée (ou l'admin) marque
    la tâche comme faite ; le gérant voit ce qui est fait et ce qui ne
    l'est pas.
    """

    __tablename__ = "staff_tasks"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_to_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="a_faire", nullable=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    assigned_to: Mapped["User"] = relationship(
        "User", back_populates="assigned_tasks",
        foreign_keys="StaffTask.assigned_to_id",
    )


class StaffLeave(TimestampMixin, Base):
    """Congé ou absence d'un employé (tous rôles, médecins compris).

    Un médecin en congé n'apparaît plus comme disponible pour les
    rendez-vous sur ces jours-là (vérifié avec les congés praticiens
    existants) et apparaît « en congé » sur le tableau hebdomadaire.
    """

    __tablename__ = "staff_leaves"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default="conge", nullable=False)
    # kind : conge / absence
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)

    user: Mapped["User"] = relationship(
        "User", back_populates="staff_leaves",
        foreign_keys="StaffLeave.user_id",
    )


CERTIFICATE_TYPES = ("aptitude", "arret_travail", "medical")

CERTIFICATE_LABELS = {
    "aptitude": "Certificat d'aptitude",
    "arret_travail": "Arrêt de travail",
    "medical": "Certificat médical",
}


class Certificate(TimestampMixin, Base):
    """Certificat médical imprimable (aptitude, arrêt de travail, médical)."""

    __tablename__ = "certificates"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    consultation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=True
    )
    cert_type: Mapped[str] = mapped_column(String(30), nullable=False)
    days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="certificates")


class Insurance(TimestampMixin, Base):
    """Assurance avec tarifs conventionnés par acte (INPS, CNAM…)."""

    __tablename__ = "insurances"

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    rates: Mapped[list["InsuranceRate"]] = relationship(
        "InsuranceRate", back_populates="insurance",
        cascade="all, delete-orphan",
    )


class InsuranceRate(TimestampMixin, Base):
    """Tarif conventionné d'un acte pour une assurance donnée."""

    __tablename__ = "insurance_rates"

    insurance_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("insurances.id"), nullable=False
    )
    acte_id: Mapped[int] = mapped_column(Integer, ForeignKey("actes.id"), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)

    insurance: Mapped["Insurance"] = relationship("Insurance", back_populates="rates")
    acte: Mapped["Acte"] = relationship("Acte")

    __table_args__ = (
        UniqueConstraint("insurance_id", "acte_id", name="uq_insurance_rates_pair"),
    )


class MedicationLot(TimestampMixin, Base):
    """Lot de médicament (n° de lot, date de péremption, quantité).

    Permet le « premier périmé, premier sorti » : on dispense toujours
    d'abord le lot dont la date de péremption est la plus proche.
    """

    __tablename__ = "medication_lots"

    medication_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("medications.id"), nullable=False
    )
    batch: Mapped[str | None] = mapped_column(String(50), nullable=True)
    expiry_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    medication: Mapped["Medication"] = relationship("Medication", back_populates="lots")


NURSING_CARE_TYPES = ("pansement", "injection", "perfusion", "autre")

NURSING_CARE_LABELS = {
    "pansement": "Pansement",
    "injection": "Injection",
    "perfusion": "Perfusion",
    "autre": "Autre soin",
}


class NursingCare(TimestampMixin, Base):
    """Acte infirmier à suivre : pansement, injection, perfusion (fait / à faire)."""

    __tablename__ = "nursing_cares"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    care_type: Mapped[str] = mapped_column(String(30), nullable=False)
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="a_faire", nullable=False)
    nurse: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="nursing_cares")


class CashClosing(TimestampMixin, Base):
    """Clôture de caisse d'une journée : totaux par méthode de paiement.

    `by_method` contient le détail par méthode au format JSON
    ({"especes": 50000, "mobile_money": 25000, ...}).
    """

    __tablename__ = "cash_closings"

    closing_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    by_method: Mapped[str | None] = mapped_column(Text, nullable=True)


class Consent(TimestampMixin, Base):
    """Consentement éclairé signé par le patient (ou son représentant)."""

    __tablename__ = "consents"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=True
    )
    # Nom du médecin gardé en texte quand le praticien est supprimé :
    # le consentement reste dans le dossier du patient avec son médecin.
    practitioner_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True)
    consultation_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=True
    )
    act_type: Mapped[str] = mapped_column(String(200), nullable=False)
    consent_text: Mapped[str] = mapped_column(Text, nullable=False)
    signer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    signed_at: Mapped[date] = mapped_column(Date, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="consents")
    practitioner: Mapped["Practitioner | None"] = relationship("Practitioner")

    @property
    def practitioner_display(self) -> str:
        """Nom du médecin à afficher (nom gardé en texte si le praticien
        a été supprimé)."""
        if self.practitioner is not None:
            return self.practitioner.user.full_name
        return self.practitioner_name or "—"


class WaitingListEntry(TimestampMixin, Base):
    """Liste d'attente : patient en attente d'un créneau chez un praticien.

    Ordre d'arrivée = created_at. Statuts : en_attente, contacte, annule.
    """

    __tablename__ = "waiting_list"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    desired_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="en_attente", nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="waiting_entries")
    practitioner: Mapped["Practitioner"] = relationship("Practitioner")


class Package(TimestampMixin, Base):
    """Forfait de soins : nom, prix, durée, nombre de consultations incluses."""

    __tablename__ = "packages"

    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    consultations_included: Mapped[int] = mapped_column(Integer, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    subscriptions: Mapped[list["Subscription"]] = relationship(
        "Subscription", back_populates="package"
    )


class Subscription(TimestampMixin, Base):
    """Abonnement d'un patient à un forfait de soins."""

    __tablename__ = "subscriptions"

    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    package_id: Mapped[int] = mapped_column(Integer, ForeignKey("packages.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    consultations_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="subscriptions")
    package: Mapped["Package"] = relationship("Package", back_populates="subscriptions")


class DrugInteraction(TimestampMixin, Base):
    """Interaction médicamenteuse courante (table locale, modifiable par l'admin).

    Une paire de médicaments + un message d'alerte affiché dans
    le formulaire d'ordonnance quand les deux sont prescrits ensemble.
    """

    __tablename__ = "drug_interactions"

    medication_a: Mapped[str] = mapped_column(String(100), nullable=False)
    medication_b: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SatisfactionSurvey(TimestampMixin, Base):
    """Satisfaction du patient après une consultation (note 1 à 5 + commentaire)."""

    __tablename__ = "satisfaction_surveys"

    consultation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("consultations.id"), nullable=False, unique=True
    )
    patient_id: Mapped[int] = mapped_column(Integer, ForeignKey("patients.id"), nullable=False)
    practitioner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("practitioners.id"), nullable=True
    )
    # Nom du médecin gardé en texte quand le praticien est supprimé :
    # l'avis reste dans le tableau qualité avec son médecin.
    practitioner_name: Mapped[str | None] = mapped_column(
        String(120), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    patient: Mapped["Patient"] = relationship("Patient")
    practitioner: Mapped["Practitioner | None"] = relationship("Practitioner")

    @property
    def practitioner_display(self) -> str:
        """Nom du médecin à afficher (nom gardé en texte si le praticien
        a été supprimé)."""
        if self.practitioner is not None:
            return self.practitioner.user.full_name
        return self.practitioner_name or "—"


class RecentSearch(TimestampMixin, Base):
    """Dernière recherche d'un utilisateur (barre de recherche globale).

    Une ligne par (utilisateur, requête) : une recherche déjà faite remonte
    en tête au lieu de se dupliquer. Les plus anciennes au-delà de 8 par
    utilisateur sont effacées à l'enregistrement — rien d'autre n'est
    jamais supprimé.
    """

    __tablename__ = "recherches_recentes"

    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=False
    )
    requete: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[int | None] = mapped_column(Integer, nullable=True)

    user: Mapped["User"] = relationship("User")
