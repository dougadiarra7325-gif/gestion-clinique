"""Service Rappels WhatsApp : rendez-vous de demain + liens wa.me pré-remplis.

Aucun envoi depuis le serveur : l'utilisateur clique sur le lien et envoie
le message depuis son propre téléphone (aucune API payante).
"""
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.models import Appointment, Patient
from app.services.appointments import day_agenda


def normalize_phone_mali(phone: str | None) -> str | None:
    """Normalise un numéro malien au format international (+223…).

    Accepte : +223 70 11 22 33, 70 11 22 33, 070 11 22 33, 22370112233.
    Retourne None si le numéro est inutilisable.
    """
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("223") and len(digits) == 11:
        return f"+{digits}"
    if len(digits) == 8:
        return f"+223{digits}"
    if len(digits) == 9 and digits.startswith("0"):
        return f"+223{digits[1:]}"
    return None


def reminder_message(patient: Patient, appointment: Appointment,
                     clinic_name: str) -> str:
    """Message de rappel pré-rempli pour le patient."""
    day = appointment.start_at.strftime("%d/%m/%Y")
    hour = appointment.start_at.strftime("%H:%M")
    practitioner = appointment.practitioner.user.full_name
    return (
        f"Bonjour {patient.first_name}, la {clinic_name} vous rappelle "
        f"votre rendez-vous du {day} à {hour} avec {practitioner}. "
        "Merci de confirmer votre présence."
    )


def whatsapp_link(phone: str, message: str) -> str:
    """Lien wa.me avec le message pré-rempli (encodé)."""
    return f"https://wa.me/{phone.lstrip('+')}?text={quote(message)}"


def tomorrow_reminders(db: Session, clinic_name: str) -> list[dict]:
    """Rendez-vous de demain avec lien WhatsApp (quand le patient a un numéro).

    Ne retient que les RDV actifs (planifiés ou confirmés).
    """
    tomorrow = date.today() + timedelta(days=1)
    agenda = day_agenda(db, tomorrow)
    reminders = []
    for appt in agenda:
        if appt.status not in ("planifie", "confirme"):
            continue
        patient = appt.patient
        phone = normalize_phone_mali(patient.phone)
        message = reminder_message(patient, appt, clinic_name)
        reminders.append({
            "appointment": appt,
            "patient": patient,
            "phone": phone,
            "message": message,
            "link": whatsapp_link(phone, message) if phone else None,
        })
    return reminders
