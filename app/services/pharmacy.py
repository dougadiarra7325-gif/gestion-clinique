"""Service Pharmacie / Stock : entrées, sorties, dispensation, alertes, lots FEFO.

« Premier périmé, premier sorti » : chaque entrée de stock peut créer un
lot (n° de lot + date de péremption). Quand on dispense ou on sort du
stock, on consomme d'abord le lot dont la péremption est la plus proche.
La quantité totale du médicament reste la référence ; les lots en sont
le détail. Le stock sans lot (ancien stock) continue de fonctionner.
"""
from datetime import date

from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Medication, MedicationLot, Prescription, StockMovement, User
from app.schemas import MedicationCreate


def create_medication(db: Session, data: MedicationCreate, user: User) -> Medication:
    """Crée un médicament dans le stock."""
    med = Medication(created_by=user.id, **data.model_dump())
    db.add(med)
    db.flush()
    log_action(db, user, "medication.create", "medication", med.id, {"nom": med.name})
    db.commit()
    db.refresh(med)
    return med


def create_lot(db: Session, medication: Medication, quantity: int,
               expiry_date: date | None = None, batch: str | None = None,
               user: User | None = None) -> MedicationLot:
    """Crée un lot pour un médicament (sans toucher à la quantité totale)."""
    lot = MedicationLot(
        medication_id=medication.id, quantity=quantity,
        expiry_date=expiry_date, batch=batch, created_by=user.id if user else None,
    )
    db.add(lot)
    db.flush()
    return lot


def usable_lots(db: Session, medication: Medication) -> list[MedicationLot]:
    """Lots utilisables, triés « premier périmé, premier sorti ».

    D'abord les lots non périmés par date de péremption croissante, puis
    les lots sans date. Les lots périmés ne sont jamais dispensés.
    """
    today = date.today()
    lots = (
        db.query(MedicationLot)
        .filter(MedicationLot.medication_id == medication.id,
                MedicationLot.archived.is_(False),
                MedicationLot.quantity > 0)
        .all()
    )
    fresh = [lot for lot in lots
             if lot.expiry_date is None or lot.expiry_date >= today]
    fresh.sort(key=lambda lot: (lot.expiry_date is None, lot.expiry_date))
    return fresh


def fefo_lot(db: Session, medication: Medication) -> MedicationLot | None:
    """Lot à sortir en premier (péremption la plus proche), ou None."""
    lots = usable_lots(db, medication)
    return lots[0] if lots else None


def fefo_suggestion(db: Session, medication: Medication) -> str | None:
    """Texte « sortir d'abord » affiché dans la pharmacie (lot FEFO)."""
    lot = fefo_lot(db, medication)
    if not lot:
        return None
    label = f"lot {lot.batch}" if lot.batch else "lot sans numéro"
    if lot.expiry_date:
        return f"Sortir d'abord : {label} (péremption {lot.expiry_date.strftime('%d/%m/%Y')}, {lot.quantity} dispo)"
    return f"Sortir d'abord : {label} ({lot.quantity} dispo)"


def consume_fefo(db: Session, medication: Medication, quantity: int, user: User,
                 reason: str | None = None,
                 reference: str | None = None,
                 commit: bool = True) -> list[tuple[MedicationLot, int]]:
    """Consomme du stock « premier périmé, premier sorti » (une transaction).

    Décrémente les lots par ordre de péremption, puis la quantité totale.
    Le reste au-delà des lots est du stock ancien sans lot. Lève une
    erreur si le stock total est insuffisant ou si tous les lots sont
    périmés. Retourne les lots consommés.
    """
    if quantity <= 0:
        raise ValueError("La quantité doit être positive.")
    if medication.quantity < quantity:
        raise ValueError("Stock insuffisant pour cette sortie.")
    lots_with_stock = (
        db.query(MedicationLot)
        .filter(MedicationLot.medication_id == medication.id,
                MedicationLot.archived.is_(False),
                MedicationLot.quantity > 0)
        .count()
    )
    usable = usable_lots(db, medication)
    if lots_with_stock and not usable:
        raise ValueError("Tous les lots de ce médicament sont périmés.")
    remaining = quantity
    consumed: list[tuple[MedicationLot, int]] = []
    for lot in usable:
        if remaining <= 0:
            break
        take = min(lot.quantity, remaining)
        lot.quantity -= take
        remaining -= take
        consumed.append((lot, take))
        db.add(StockMovement(
            medication_id=medication.id,
            movement_type="sortie",
            quantity=take,
            reason=reason,
            reference=f"{reference or ''} lot {lot.batch or lot.id}".strip(),
            created_by=user.id,
        ))
    if remaining > 0:
        # Stock ancien sans lot.
        db.add(StockMovement(
            medication_id=medication.id,
            movement_type="sortie",
            quantity=remaining,
            reason=reason,
            reference=reference,
            created_by=user.id,
        ))
    medication.quantity -= quantity
    log_action(db, user, "stock.fefo", "medication", medication.id,
               {"quantite": quantity, "lots": len(consumed)})
    if commit:
        db.commit()
        db.refresh(medication)
    return consumed


def adjust_stock(
    db: Session,
    medication: Medication,
    movement_type: str,
    quantity: int,
    user: User,
    reason: str | None = None,
    reference: str | None = None,
    expiry_date: date | None = None,
    batch: str | None = None,
) -> StockMovement:
    """Enregistre un mouvement de stock et met à jour la quantité (une transaction).

    Une entrée avec une date de péremption (ou un n° de lot) crée un lot.
    Une sortie consomme « premier périmé, premier sorti ».
    """
    if quantity <= 0:
        raise ValueError("La quantité doit être positive.")
    if movement_type == "sortie":
        consume_fefo(db, medication, quantity, user,
                     reason=reason, reference=reference)
        return db.query(StockMovement).filter(
            StockMovement.medication_id == medication.id
        ).order_by(StockMovement.id.desc()).first()
    medication.quantity += quantity
    movement = StockMovement(
        medication_id=medication.id,
        movement_type="entree",
        quantity=quantity,
        reason=reason,
        reference=reference,
        created_by=user.id,
    )
    db.add(movement)
    if expiry_date or batch:
        create_lot(db, medication, quantity, expiry_date=expiry_date,
                   batch=batch, user=user)
    db.flush()
    log_action(
        db, user, "stock.adjust", "medication", medication.id,
        {"type": movement_type, "quantite": quantity},
    )
    db.commit()
    db.refresh(medication)
    return movement


def dispense_prescription(db: Session, prescription: Prescription, user: User) -> None:
    """Dispense une ordonnance : décrémente le stock de chaque ligne (une transaction).

    Une ligne en texte libre (sans médicament) ne touche pas le stock.
    La quantité décrémentée est de 1 boîte par ligne (stock compté en boîtes).
    La dispensation consomme « premier périmé, premier sorti ».
    """
    if prescription.status == "dispensee":
        raise ValueError("Cette ordonnance a déjà été dispensée.")
    for line in prescription.lines:
        if line.medication_id:
            med = db.get(Medication, line.medication_id)
            if med is None or med.archived:
                raise ValueError(f"Médicament introuvable pour la ligne « {line.label} ».")
            if med.quantity < 1:
                raise ValueError(f"Stock insuffisant pour « {med.name} ».")
            consume_fefo(db, med, 1, user, reason="Dispensation ordonnance",
                         reference=f"ORD-{prescription.id}", commit=False)
    prescription.status = "dispensee"
    log_action(db, user, "prescription.dispense", "prescription", prescription.id, {})
    db.commit()


def low_stock_medications(db: Session) -> list[Medication]:
    """Médicaments dont le stock est inférieur ou égal au seuil d'alerte."""
    return (
        db.query(Medication)
        .filter(Medication.archived.is_(False))
        .filter(Medication.quantity <= Medication.alert_threshold)
        .order_by(Medication.name)
        .all()
    )


def expired_medications(db: Session) -> list[Medication]:
    """Médicaments périmés (date de péremption dépassée)."""
    return (
        db.query(Medication)
        .filter(Medication.archived.is_(False))
        .filter(Medication.expiry_date.is_not(None))
        .filter(Medication.expiry_date < date.today())
        .order_by(Medication.expiry_date)
        .all()
    )


def search_medications(db: Session, query: str = "", limit: int = 50) -> list[Medication]:
    """Recherche instantanée de médicaments par nom (non archivés)."""
    q = db.query(Medication).filter(Medication.archived.is_(False))
    if query:
        q = q.filter(Medication.name.ilike(f"%{query}%"))
    return q.order_by(Medication.name).limit(limit).all()
