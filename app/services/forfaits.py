"""Service Forfaits de soins : forfaits, abonnements, couverture des consultations."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Package, Subscription, User
from app.schemas import PackageCreate, SubscriptionCreate


def list_packages(db: Session) -> list[Package]:
    """Liste des forfaits (non archivés)."""
    return (
        db.query(Package)
        .filter(Package.archived.is_(False))
        .order_by(Package.name)
        .all()
    )


def create_package(db: Session, data: PackageCreate, user: User) -> Package:
    """Crée un forfait de soins (nom unique)."""
    existing = (
        db.query(Package).filter(Package.name.ilike(data.name.strip())).first()
    )
    if existing and not existing.archived:
        raise ValueError("Ce forfait existe déjà.")
    package = Package(
        name=data.name.strip(), price=data.price,
        duration_days=data.duration_days,
        consultations_included=data.consultations_included,
        notes=data.notes, created_by=user.id,
    )
    db.add(package)
    db.flush()
    log_action(db, user, "package.create", "package", package.id,
               {"nom": package.name})
    db.commit()
    db.refresh(package)
    return package


def subscribe(db: Session, data: SubscriptionCreate, user: User) -> Subscription:
    """Abonne un patient à un forfait (fin = début + durée du forfait)."""
    package = db.get(Package, data.package_id)
    if not package or package.archived:
        raise ValueError("Forfait introuvable.")
    subscription = Subscription(
        patient_id=data.patient_id,
        package_id=package.id,
        start_date=data.start_date,
        end_date=data.start_date + timedelta(days=package.duration_days),
        consultations_used=0,
        status="active",
        created_by=user.id,
    )
    db.add(subscription)
    db.flush()
    log_action(db, user, "subscription.create", "subscription",
               subscription.id, {"forfait": package.name})
    db.commit()
    db.refresh(subscription)
    return subscription


def active_subscription(db: Session, patient_id: int,
                        day: date | None = None) -> Subscription | None:
    """Abonnement actif d'un patient avec des consultations restantes.

    Actif = en cours de validité (début ≤ jour ≤ fin), statut « active »,
    et consultations utilisées < consultations incluses.
    """
    day = day or date.today()
    candidates = (
        db.query(Subscription)
        .filter(Subscription.patient_id == patient_id,
                Subscription.archived.is_(False),
                Subscription.status == "active",
                Subscription.start_date <= day,
                Subscription.end_date >= day)
        .order_by(Subscription.start_date)
        .all()
    )
    for sub in candidates:
        if sub.consultations_used < sub.package.consultations_included:
            return sub
    return None


def use_consultation(db: Session, subscription: Subscription) -> None:
    """Consomme une consultation du forfait (sans valider la transaction)."""
    subscription.consultations_used += 1
    if subscription.consultations_used >= subscription.package.consultations_included:
        subscription.status = "epuise"


def list_subscriptions(db: Session, patient_id: int | None = None) -> list[Subscription]:
    """Abonnements (tous, ou ceux d'un patient)."""
    q = db.query(Subscription).filter(Subscription.archived.is_(False))
    if patient_id:
        q = q.filter(Subscription.patient_id == patient_id)
    return q.order_by(Subscription.start_date.desc()).all()
