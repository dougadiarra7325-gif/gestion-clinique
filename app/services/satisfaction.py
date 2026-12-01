"""Service Satisfaction : fiche après consultation + tableau de bord qualité."""
from collections import defaultdict
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Consultation, SatisfactionSurvey, User
from app.schemas import SatisfactionCreate


def save_survey(db: Session, consultation: Consultation, data: SatisfactionCreate,
                user: User) -> SatisfactionSurvey:
    """Enregistre la satisfaction d'un patient après une consultation.

    Une seule fiche par consultation.
    """
    existing = (
        db.query(SatisfactionSurvey)
        .filter(SatisfactionSurvey.consultation_id == consultation.id)
        .first()
    )
    if existing:
        raise ValueError("Une fiche de satisfaction existe déjà pour cette consultation.")
    survey = SatisfactionSurvey(
        consultation_id=consultation.id,
        patient_id=consultation.patient_id,
        practitioner_id=consultation.practitioner_id,
        rating=data.rating,
        comment=data.comment,
        created_by=user.id,
    )
    db.add(survey)
    db.flush()
    log_action(db, user, "satisfaction.create", "satisfaction_survey",
               survey.id, {"note": data.rating})
    db.commit()
    db.refresh(survey)
    return survey


def quality_dashboard(db: Session, year: int, month: int | None = None) -> dict:
    """Tableau de bord qualité : score moyen par praticien et par mois.

    `month` est facultatif : sans mois, le tableau couvre toute l'année.
    """
    q = db.query(SatisfactionSurvey)
    if month:
        start = datetime(year, month, 1)
        end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
        q = q.filter(SatisfactionSurvey.created_at >= start,
                     SatisfactionSurvey.created_at < end)
    else:
        start = datetime(year, 1, 1)
        end = datetime(year + 1, 1, 1)
        q = q.filter(SatisfactionSurvey.created_at >= start,
                     SatisfactionSurvey.created_at < end)
    surveys = q.all()
    by_practitioner: dict[str, list[int]] = defaultdict(list)
    by_month: dict[str, list[int]] = defaultdict(list)
    for survey in surveys:
        name = survey.practitioner.user.full_name
        by_practitioner[name].append(survey.rating)
        by_month[survey.created_at.strftime("%Y-%m")].append(survey.rating)
    overall = (
        round(sum(s.rating for s in surveys) / len(surveys), 2)
        if surveys else None
    )
    return {
        "year": year,
        "month": month,
        "count": len(surveys),
        "overall": overall,
        "by_practitioner": sorted(
            (name, round(sum(ratings) / len(ratings), 2), len(ratings))
            for name, ratings in by_practitioner.items()
        ),
        "by_month": sorted(
            (label, round(sum(ratings) / len(ratings), 2), len(ratings))
            for label, ratings in by_month.items()
        ),
        "surveys": surveys,
    }
