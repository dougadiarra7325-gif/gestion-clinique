"""Routes Facturation & Caisse : factures, paiements idempotents, avoirs, PDF."""
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.audit import log_action
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Invoice, Patient, Payment, Setting, User
from app.pdf import _clinic_info, invoice_pdf, ticket_80mm_pdf, ticket_pdf
from app.schemas import PaymentCreate
from app.services import billing as billing_service
from app.ui import render

router = APIRouter()


@router.get("/facturation")
def invoices_list(request: Request, db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Liste des factures (plus récentes d'abord)."""
    invoices = (
        db.query(Invoice)
        .filter(Invoice.archived.is_(False))
        .order_by(Invoice.created_at.desc())
        .limit(100)
        .all()
    )
    paid = {inv.id: billing_service.amount_paid(db, inv.id) for inv in invoices}
    return render(request, db, "invoices.html",
                  {"user": user, "invoices": invoices, "paid": paid})


@router.get("/factures/nouvelle")
def invoice_new(request: Request, patient_id: int | None = None,
                home_visit_id: int | None = None,
                db: Session = Depends(get_db),
                user: User = Depends(require_roles("admin", "caissier", "reception"))):
    """Formulaire de création d'une facture."""
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    from app.models import Appointment
    from app.services import conventions as conventions_service
    from app.services import tarifs as tarifs_service

    actes = tarifs_service.list_actes(db, only_active=True)
    insurances = conventions_service.list_insurances(db)
    rates = conventions_service.rates_map(db)
    home_visit = None
    if home_visit_id:
        home_visit = db.get(Appointment, home_visit_id)
        if home_visit and (not home_visit.is_home_visit
                           or home_visit.travel_fee <= 0):
            home_visit = None
        elif home_visit:
            patient_id = home_visit.patient_id
    return render(request, db, "invoice_form.html", {
        "user": user, "patients": patients, "patient_id": patient_id,
        "actes": actes, "insurances": insurances, "rates": rates,
        "home_visit": home_visit,
        "idempotency_key": str(uuid.uuid4()), "error": None,
    })


@router.post("/factures")
async def invoice_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin", "caissier", "reception")),
                         _: None = Depends(verify_csrf_token)):
    """Crée une facture avec ses lignes."""
    form_data = await request.form()
    patients = db.query(Patient).filter(Patient.archived.is_(False)).order_by(
        Patient.last_name).all()
    try:
        descriptions = form_data.getlist("description")
        quantities = form_data.getlist("quantity")
        prices = form_data.getlist("unit_price")
        acte_ids = form_data.getlist("acte_id")
        lines = []
        for i, desc in enumerate(descriptions):
            desc = str(desc).strip()
            if not desc:
                continue
            line = {
                "description": desc,
                "quantity": int(quantities[i]) if i < len(quantities) else 1,
                "unit_price": int(prices[i]) if i < len(prices) else 0,
            }
            acte_id = str(acte_ids[i]).strip() if i < len(acte_ids) else ""
            if acte_id:
                line["acte_id"] = int(acte_id)
            lines.append(line)
        insurance_amount = int(form_data.get("insurance_amount", 0) or 0)
        insurance_id = str(form_data.get("insurance_id", "")).strip()
        insurance_name = str(form_data.get("insurance_name", "")).strip() or None
        if insurance_id:
            from app.models import Insurance

            chosen = db.get(Insurance, int(insurance_id))
            if chosen:
                insurance_name = chosen.name
        invoice = billing_service.create_invoice(
            db, int(form_data.get("patient_id")), user, lines,
            consultation_id=int(form_data.get("consultation_id"))
            if str(form_data.get("consultation_id", "")).strip() else None,
            insurance_name=insurance_name,
            insurance_amount=insurance_amount,
            insurance_id=int(insurance_id) if insurance_id else None,
        )
    except (ValueError, TypeError) as exc:
        from app.services import conventions as conventions_service
        from app.services import tarifs as tarifs_service

        return render(request, db, "invoice_form.html", {
            "user": user, "patients": patients, "patient_id": None,
            "actes": tarifs_service.list_actes(db, only_active=True),
            "insurances": conventions_service.list_insurances(db),
            "rates": conventions_service.rates_map(db),
            "home_visit": None,
            "idempotency_key": str(uuid.uuid4()), "error": str(exc),
        })
    return RedirectResponse(url=f"/factures/{invoice.id}", status_code=303)


@router.get("/factures/{invoice_id}")
def invoice_detail(request: Request, invoice_id: int, db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Détail d'une facture : lignes, paiements, reste à payer."""
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id, Invoice.archived.is_(False)).first()
    if not invoice:
        return RedirectResponse(url="/facturation", status_code=303)
    paid = billing_service.amount_paid(db, invoice.id)
    return render(request, db, "invoice_detail.html", {
        "user": user, "invoice": invoice, "paid": paid,
        "remaining": billing_service.patient_due(db, invoice) - paid,
        "idempotency_key": str(uuid.uuid4()),
    })


@router.post("/factures/{invoice_id}/payer")
async def invoice_pay(request: Request, invoice_id: int,
                      db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin", "caissier")),
                      _: None = Depends(verify_csrf_token)):
    """Encaisse un paiement (idempotent : clé unique anti double-clic)."""
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        return RedirectResponse(url="/facturation", status_code=303)
    form_data = await request.form()
    key = str(form_data.get("idempotency_key", "")).strip() or str(uuid.uuid4())
    try:
        data = PaymentCreate(
            amount=int(form_data.get("amount", 0) or 0),
            method=str(form_data.get("method", "espece")),
            reference=str(form_data.get("reference", "")).strip() or None,
        )
        billing_service.add_payment(db, invoice, data, user, key)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url=f"/factures/{invoice_id}", status_code=303)


@router.post("/factures/{invoice_id}/annuler")
def invoice_cancel(request: Request, invoice_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "caissier")),
                   _: None = Depends(verify_csrf_token)):
    """Annule une facture (avoir automatique si elle était payée)."""
    invoice = db.get(Invoice, invoice_id)
    if invoice:
        try:
            billing_service.cancel_invoice(db, invoice, user)
        except ValueError:
            pass
    return RedirectResponse(url="/facturation", status_code=303)


@router.get("/factures/{invoice_id}/pdf")
def invoice_pdf_export(request: Request, invoice_id: int,
                       db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Export PDF de la facture."""
    invoice = db.get(Invoice, invoice_id)
    if not invoice:
        return RedirectResponse(url="/facturation", status_code=303)
    clinic = _clinic_info(db)
    pdf = invoice_pdf(invoice, clinic["name"], clinic["phone"], clinic["address"],
                      logo_path=clinic["logo_path"])
    log_action(db, user, "invoice.pdf", "invoice", invoice.id,
               {"numero": invoice.number})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=facture-{invoice.number}.pdf"},
    )


@router.get("/factures/{invoice_id}/ticket")
def invoice_ticket(request: Request, invoice_id: int, paiement: int,
                   db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Ticket de caisse imprimable d'un paiement."""
    invoice = db.get(Invoice, invoice_id)
    payment = db.get(Payment, paiement) if invoice else None
    if not invoice or not payment or payment.invoice_id != invoice.id:
        return RedirectResponse(url=f"/factures/{invoice_id}", status_code=303)
    clinic = _clinic_info(db)
    pdf = ticket_pdf(payment, invoice, clinic["name"], clinic["phone"],
                     clinic["address"], logo_path=clinic["logo_path"])
    log_action(db, user, "invoice.ticket", "payment", payment.id,
               {"numero": invoice.number})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=ticket-TC-{payment.id:06d}.pdf"},
    )


@router.get("/factures/{invoice_id}/ticket-80mm")
def invoice_ticket_80mm(request: Request, invoice_id: int, paiement: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(login_required_redirect)):
    """Ticket de caisse 80 mm d'un paiement (imprimante thermique)."""
    invoice = db.get(Invoice, invoice_id)
    payment = db.get(Payment, paiement) if invoice else None
    if not invoice or not payment or payment.invoice_id != invoice.id:
        return RedirectResponse(url=f"/factures/{invoice_id}", status_code=303)
    clinic = _clinic_info(db)
    pdf = ticket_80mm_pdf(payment, invoice, clinic["name"], clinic["phone"],
                          clinic["address"])
    log_action(db, user, "invoice.ticket_80mm", "payment", payment.id,
               {"numero": invoice.number})
    db.commit()
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=ticket-80mm-TC-{payment.id:06d}.pdf"},
    )
