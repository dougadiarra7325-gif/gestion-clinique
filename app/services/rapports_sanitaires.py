"""Service Rapport sanitaire mensuel : activité du mois à partir des données.

Consultations par motif, nouveaux patients, hospitalisations, analyses.
"""
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import Admission, Consultation, LabRequest, Patient


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Début et fin (exclue) d'un mois."""
    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)
    return start, end


def health_report(db: Session, year: int, month: int) -> dict:
    """Rapport sanitaire d'un mois : consultations, patients, hospitalisations, analyses."""
    start, end = month_bounds(year, month)
    consultations = (
        db.query(Consultation)
        .filter(Consultation.archived.is_(False),
                Consultation.created_at >= start,
                Consultation.created_at < end)
        .all()
    )
    motifs = Counter(c.motif for c in consultations)
    diagnostics = Counter(c.diagnosis for c in consultations if c.diagnosis)
    new_patients = (
        db.query(Patient)
        .filter(Patient.archived.is_(False),
                Patient.created_at >= start,
                Patient.created_at < end)
        .count()
    )
    admissions = (
        db.query(Admission)
        .filter(Admission.archived.is_(False),
                Admission.admitted_at >= start,
                Admission.admitted_at < end)
        .all()
    )
    lab_requests = (
        db.query(LabRequest)
        .filter(LabRequest.archived.is_(False),
                LabRequest.created_at >= start,
                LabRequest.created_at < end)
        .all()
    )
    lab_by_status = Counter(r.status for r in lab_requests)
    return {
        "year": year,
        "month": month,
        "consultations_count": len(consultations),
        "motifs": motifs.most_common(),
        "diagnostics": diagnostics.most_common(10),
        "new_patients": new_patients,
        "admissions": admissions,
        "admissions_count": len(admissions),
        "lab_requests": lab_requests,
        "lab_count": len(lab_requests),
        "lab_by_status": dict(lab_by_status),
    }
