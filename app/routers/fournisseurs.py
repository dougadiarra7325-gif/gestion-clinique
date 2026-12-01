"""Routes Fournisseurs : fournisseurs, commandes, livraisons (stock)."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Medication, Supplier, SupplierOrder, User
from app.schemas import SupplierCreate, SupplierOrderCreate
from app.services import fournisseurs as fournisseurs_service
from app.ui import render

router = APIRouter()


@router.get("/fournisseurs")
def suppliers_list(request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin"))):
    """Liste des fournisseurs et de leurs commandes."""
    suppliers = fournisseurs_service.list_suppliers(db)
    orders = db.query(SupplierOrder).order_by(
        SupplierOrder.created_at.desc()).limit(50).all()
    return render(request, db, "fournisseurs.html", {
        "user": user, "suppliers": suppliers, "orders": orders,
    })


@router.post("/fournisseurs")
async def supplier_create(request: Request, db: Session = Depends(get_db),
                          user: User = Depends(require_roles("admin")),
                          _: None = Depends(verify_csrf_token)):
    """Crée un fournisseur."""
    form_data = await request.form()
    try:
        data = SupplierCreate(
            name=str(form_data.get("name", "")).strip(),
            phone=str(form_data.get("phone", "")).strip() or None,
            email=str(form_data.get("email", "")).strip() or None,
            address=str(form_data.get("address", "")).strip() or None,
        )
        fournisseurs_service.create_supplier(db, data, user)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url="/fournisseurs", status_code=303)


@router.get("/fournisseurs/{supplier_id}")
def supplier_detail(request: Request, supplier_id: int,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin"))):
    """Détail d'un fournisseur : commandes + formulaire de commande."""
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        return RedirectResponse(url="/fournisseurs", status_code=303)
    medications = db.query(Medication).filter(
        Medication.archived.is_(False)).order_by(Medication.name).all()
    return render(request, db, "fournisseur_detail.html", {
        "user": user, "supplier": supplier, "medications": medications,
        "error": None,
    })


@router.post("/fournisseurs/{supplier_id}/commandes")
async def order_create(request: Request, supplier_id: int,
                       db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin")),
                       _: None = Depends(verify_csrf_token)):
    """Crée une commande chez un fournisseur."""
    supplier = db.get(Supplier, supplier_id)
    if not supplier:
        return RedirectResponse(url="/fournisseurs", status_code=303)
    form_data = await request.form()
    medications = db.query(Medication).filter(
        Medication.archived.is_(False)).order_by(Medication.name).all()
    try:
        labels = form_data.getlist("label")
        med_ids = form_data.getlist("medication_id")
        quantities = form_data.getlist("quantity")
        prices = form_data.getlist("unit_price")
        lines = []
        for i, label in enumerate(labels):
            if not str(label).strip():
                continue
            lines.append({
                "label": str(label).strip(),
                "medication_id": str(med_ids[i]).strip() if i < len(med_ids) else None,
                "quantity": int(quantities[i]) if i < len(quantities) else 0,
                "unit_price": int(prices[i]) if i < len(prices) else 0,
            })
        data = SupplierOrderCreate(lines=lines)
        fournisseurs_service.create_order(db, supplier, data, user)
    except (ValidationError, ValueError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "fournisseur_detail.html", {
            "user": user, "supplier": supplier, "medications": medications,
            "error": msg,
        })
    return RedirectResponse(url=f"/fournisseurs/{supplier_id}", status_code=303)


@router.post("/fournisseurs/commandes/{order_id}/livrer")
def order_deliver(request: Request, order_id: int,
                  db: Session = Depends(get_db),
                  user: User = Depends(require_roles("admin")),
                  _: None = Depends(verify_csrf_token)):
    """Marque une commande livrée : le stock augmente."""
    order = db.get(SupplierOrder, order_id)
    if order:
        try:
            fournisseurs_service.deliver_order(db, order, user)
        except ValueError:
            pass
        return RedirectResponse(
            url=f"/fournisseurs/{order.supplier_id}", status_code=303)
    return RedirectResponse(url="/fournisseurs", status_code=303)


@router.post("/fournisseurs/commandes/{order_id}/annuler")
def order_cancel(request: Request, order_id: int,
                 db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin")),
                 _: None = Depends(verify_csrf_token)):
    """Annule une commande en attente."""
    order = db.get(SupplierOrder, order_id)
    if order:
        try:
            fournisseurs_service.cancel_order(db, order, user)
        except ValueError:
            pass
        return RedirectResponse(
            url=f"/fournisseurs/{order.supplier_id}", status_code=303)
    return RedirectResponse(url="/fournisseurs", status_code=303)
