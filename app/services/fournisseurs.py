"""Service Fournisseurs : fournisseurs, commandes, livraisons (stock)."""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Medication, Supplier, SupplierOrder, SupplierOrderLine, User
from app.schemas import SupplierCreate, SupplierOrderCreate
from app.services.pharmacy import adjust_stock


def list_suppliers(db: Session) -> list[Supplier]:
    """Liste des fournisseurs (non archivés)."""
    return db.query(Supplier).filter(Supplier.archived.is_(False)).order_by(
        Supplier.name).all()


def create_supplier(db: Session, data: SupplierCreate, user: User) -> Supplier:
    """Crée un fournisseur."""
    supplier = Supplier(
        name=data.name, phone=data.phone, email=data.email,
        address=data.address, created_by=user.id,
    )
    db.add(supplier)
    db.flush()
    log_action(db, user, "supplier.create", "supplier", supplier.id,
               {"nom": data.name})
    db.commit()
    db.refresh(supplier)
    return supplier


def create_order(db: Session, supplier: Supplier, data: SupplierOrderCreate,
                 user: User) -> SupplierOrder:
    """Crée une commande fournisseur avec ses lignes."""
    total = 0
    clean_lines = []
    for line in data.lines:
        label = str(line.get("label", "")).strip()
        if not label:
            continue
        quantity = int(line.get("quantity", 0))
        unit_price = int(line.get("unit_price", 0))
        if quantity <= 0 or unit_price < 0:
            raise ValueError("Quantité et prix doivent être positifs.")
        total += quantity * unit_price
        clean_lines.append({
            "medication_id": int(line["medication_id"])
            if str(line.get("medication_id", "")).strip() else None,
            "label": label,
            "quantity": quantity,
            "unit_price": unit_price,
            "amount": quantity * unit_price,
        })
    if not clean_lines:
        raise ValueError("La commande doit contenir au moins une ligne.")
    order = SupplierOrder(supplier_id=supplier.id, status="commandee",
                          total=total, created_by=user.id)
    db.add(order)
    db.flush()
    for line in clean_lines:
        db.add(SupplierOrderLine(order_id=order.id, created_by=user.id, **line))
    log_action(db, user, "supplier_order.create", "supplier_order", order.id,
               {"fournisseur": supplier.name, "total": total})
    db.commit()
    db.refresh(order)
    return order


def deliver_order(db: Session, order: SupplierOrder, user: User) -> None:
    """Marque une commande livrée et augmente le stock (une seule transaction).

    Chaque ligne liée à un médicament du stock ajoute sa quantité et
    crée un lot (péremption du médicament, lot « CMD-<n° commande> »).
    """
    if order.status != "commandee":
        raise ValueError("Seule une commande en attente peut être livrée.")
    from app.services.pharmacy import create_lot

    for line in order.lines:
        if line.medication_id:
            med = db.get(Medication, line.medication_id)
            if med and not med.archived:
                adjust_stock(db, med, "entree", line.quantity, user,
                             reason=f"Livraison commande #{order.id}",
                             reference=f"CMD-{order.id}")
                create_lot(db, med, line.quantity,
                           expiry_date=med.expiry_date,
                           batch=f"CMD-{order.id}", user=user)
    order.status = "livree"
    log_action(db, user, "supplier_order.deliver", "supplier_order", order.id, {})
    db.commit()


def cancel_order(db: Session, order: SupplierOrder, user: User) -> None:
    """Annule une commande en attente (jamais une commande livrée)."""
    if order.status != "commandee":
        raise ValueError("Seule une commande en attente peut être annulée.")
    order.status = "annulee"
    log_action(db, user, "supplier_order.cancel", "supplier_order", order.id, {})
    db.commit()
