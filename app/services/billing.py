"""Service Facturation & Caisse : factures, paiements idempotents, avoirs."""
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import Invoice, InvoiceLine, Payment, User
from app.schemas import PaymentCreate


def generate_invoice_number(db: Session) -> str:
    """Génère le prochain numéro de facture : FAC-000001, FAC-000002…"""
    last = db.query(Invoice).order_by(Invoice.id.desc()).first()
    number = 1
    if last and last.number.startswith("FAC-"):
        try:
            number = int(last.number[4:]) + 1
        except ValueError:
            number = db.query(Invoice).count() + 1
    return f"FAC-{number:06d}"


def patient_due(db: Session, invoice: Invoice) -> int:
    """Reste à la charge du patient : total moins la part de l'assurance."""
    return max(invoice.total - (invoice.insurance_amount or 0), 0)


def create_invoice(
    db: Session, patient_id: int, user: User, lines: list[dict],
    consultation_id: int | None = None,
    insurance_name: str | None = None,
    insurance_amount: int = 0,
    insurance_id: int | None = None,
) -> Invoice:
    """Crée une facture avec ses lignes, dans une seule transaction.

    Prise en charge (tiers payant) : la part de l'assurance est déduite
    du reste à payer du patient, sans changer le total de la facture.
    Avec une assurance conventionnée (insurance_id), le prix de chaque
    ligne liée à un acte utilise le tarif conventionné (clé « acte_id »
    de la ligne) au lieu du tarif normal.
    """
    if insurance_amount < 0:
        raise ValueError("La part de l'assurance ne peut pas être négative.")
    insurance = None
    if insurance_id:
        from app.models import Insurance

        insurance = db.get(Insurance, insurance_id)
        if not insurance or insurance.archived:
            raise ValueError("Assurance introuvable.")
        insurance_name = insurance.name
    total = 0
    clean_lines = []
    for line in lines:
        quantity = int(line["quantity"])
        unit_price = int(line["unit_price"])
        acte_id = line.get("acte_id")
        if acte_id and insurance_id:
            from app.services.conventions import price_for_acte

            convention_price = price_for_acte(db, int(acte_id), insurance_id)
            if convention_price is not None:
                unit_price = convention_price
        if quantity <= 0 or unit_price < 0:
            raise ValueError("Quantité et prix doivent être positifs.")
        total += quantity * unit_price
        clean_lines.append({
            "description": str(line["description"]),
            "quantity": quantity,
            "unit_price": unit_price,
            "amount": quantity * unit_price,
        })
    if total <= 0:
        raise ValueError("Le total de la facture doit être positif.")
    if insurance_amount > total:
        raise ValueError("La part de l'assurance ne peut pas dépasser le total.")
    covered = False
    if consultation_id:
        from app.models import Consultation

        linked = db.get(Consultation, consultation_id)
        covered = bool(linked and linked.covered_by_package)
    invoice = Invoice(
        number=generate_invoice_number(db),
        patient_id=patient_id,
        consultation_id=consultation_id,
        status="impayee",
        total=total,
        insurance_id=insurance_id,
        insurance_name=insurance_name,
        insurance_amount=insurance_amount,
        covered_by_package=covered,
        created_by=user.id,
    )
    db.add(invoice)
    db.flush()
    for line in clean_lines:
        db.add(InvoiceLine(invoice_id=invoice.id, created_by=user.id, **line))
    log_action(db, user, "invoice.create", "invoice", invoice.id, {"numero": invoice.number})
    db.commit()
    db.refresh(invoice)
    return invoice


def amount_paid(db: Session, invoice_id: int) -> int:
    """Montant total déjà payé sur une facture (en FCFA)."""
    total = db.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
        Payment.invoice_id == invoice_id
    ).scalar()
    return int(total or 0)


def _refresh_status(db: Session, invoice: Invoice) -> None:
    """Recalcule le statut d'une facture selon le montant payé.

    Une facture est « payee » quand le patient a réglé sa part
    (total moins la part de l'assurance).
    """
    paid = amount_paid(db, invoice.id)
    due = patient_due(db, invoice)
    if paid <= 0:
        invoice.status = "impayee"
    elif paid < due:
        invoice.status = "partielle"
    else:
        invoice.status = "payee"


def add_payment(
    db: Session, invoice: Invoice, data: PaymentCreate, user: User,
    idempotency_key: str,
) -> Payment:
    """Encaisse un paiement. Idempotent : même clé = même paiement, pas de doublon.

    Facturation + paiement dans une seule transaction.
    """
    existing = db.query(Payment).filter(
        Payment.idempotency_key == idempotency_key
    ).first()
    if existing:
        return existing
    if invoice.status == "annulee":
        raise ValueError("Impossible de payer une facture annulée.")
    paid = amount_paid(db, invoice.id)
    if paid + data.amount > patient_due(db, invoice):
        raise ValueError("Le paiement dépasse le reste à payer du patient.")
    payment = Payment(
        invoice_id=invoice.id,
        amount=data.amount,
        method=data.method,
        reference=data.reference,
        idempotency_key=idempotency_key,
        created_by=user.id,
    )
    db.add(payment)
    db.flush()
    _refresh_status(db, invoice)
    log_action(
        db, user, "invoice.payment", "invoice", invoice.id,
        {"montant": data.amount, "methode": data.method},
    )
    db.commit()
    db.refresh(payment)
    return payment


def cancel_invoice(db: Session, invoice: Invoice, user: User) -> Invoice | None:
    """Annule une facture.

    - Facture impayée : simple annulation (statut annulee).
    - Facture payée ou partielle : on ne la supprime jamais ; on crée un avoir
      (facture négative liée) puis on annule l'originale.
    Retourne l'avoir créé, ou None si aucun avoir n'était nécessaire.
    """
    if invoice.status == "annulee":
        raise ValueError("Cette facture est déjà annulée.")
    avoir = None
    if invoice.status in ("payee", "partielle"):
        avoir = Invoice(
            number=generate_invoice_number(db),
            patient_id=invoice.patient_id,
            consultation_id=invoice.consultation_id,
            status="payee",
            total=-amount_paid(db, invoice.id),
            credit_note_of_id=invoice.id,
            created_by=user.id,
        )
        db.add(avoir)
        db.flush()
        log_action(
            db, user, "invoice.credit_note", "invoice", avoir.id,
            {"originale": invoice.number},
        )
    invoice.status = "annulee"
    log_action(db, user, "invoice.cancel", "invoice", invoice.id, {"numero": invoice.number})
    db.commit()
    return avoir


def archive_invoice(db: Session, invoice: Invoice, user: User) -> None:
    """Archive une facture impayée (soft delete). Une facture payée ne s'archive pas."""
    if invoice.status == "payee":
        raise ValueError("Une facture payée ne peut pas être supprimée : créez un avoir.")
    invoice.archived = True
    log_action(db, user, "invoice.archive", "invoice", invoice.id, {"numero": invoice.number})
    db.commit()
