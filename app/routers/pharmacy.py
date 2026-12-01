"""Routes Pharmacie / Stock : liste, création, entrées/sorties, alertes."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Medication, User
from app.schemas import MedicationCreate
from app.services import pharmacy as pharmacy_service
from app.ui import render

router = APIRouter()


@router.get("/pharmacie")
def pharmacy_list(request: Request, q: str = "", db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Liste des médicaments avec alertes de stock faible (recherche instantanée)."""
    medications = pharmacy_service.search_medications(db, q)
    alerts = pharmacy_service.low_stock_medications(db)
    expired = pharmacy_service.expired_medications(db)
    fefo = {m.id: pharmacy_service.fefo_suggestion(db, m) for m in medications}
    if request.headers.get("HX-Request"):
        return render(request, db, "partials/medication_rows.html",
                      {"user": user, "medications": medications, "fefo": fefo})
    return render(request, db, "pharmacy.html", {
        "user": user, "medications": medications, "alerts": alerts,
        "expired": expired, "q": q, "today": date.today(), "fefo": fefo,
    })


@router.get("/pharmacie/nouveau")
def medication_new(request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin", "infirmier"))):
    """Formulaire de création d'un médicament."""
    return render(request, db, "medication_form.html",
                  {"user": user, "error": None, "values": {}})


@router.post("/pharmacie")
async def medication_create(request: Request, db: Session = Depends(get_db),
                            user: User = Depends(require_roles("admin", "infirmier")),
                            _: None = Depends(verify_csrf_token)):
    """Crée un médicament dans le stock."""
    form_data = await request.form()
    values = dict(form_data)
    try:
        from datetime import date

        expiry = str(form_data.get("expiry_date", "")).strip()
        data = MedicationCreate(
            name=str(form_data.get("name", "")).strip(),
            form=str(form_data.get("form", "")).strip() or None,
            dosage=str(form_data.get("dosage", "")).strip() or None,
            price=int(form_data.get("price", 0) or 0),
            quantity=int(form_data.get("quantity", 0) or 0),
            alert_threshold=int(form_data.get("alert_threshold", 5) or 5),
        )
        med = pharmacy_service.create_medication(db, data, user)
        if expiry:
            med.expiry_date = date.fromisoformat(expiry)
            db.commit()
    except (ValidationError, ValueError) as exc:
        msg = exc.errors()[0]["msg"] if isinstance(exc, ValidationError) else str(exc)
        return render(request, db, "medication_form.html",
                      {"user": user, "error": msg, "values": values})
    return RedirectResponse(url="/pharmacie", status_code=303)


@router.post("/pharmacie/{med_id}/mouvement")
async def medication_movement(request: Request, med_id: int,
                              db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin", "infirmier")),
                              _: None = Depends(verify_csrf_token)):
    """Enregistre une entrée ou une sortie de stock."""
    form_data = await request.form()
    med = db.get(Medication, med_id)
    if med:
        try:
            movement_type = str(form_data.get("movement_type", "entree"))
            expiry = str(form_data.get("expiry_date", "")).strip()
            batch = str(form_data.get("batch", "")).strip() or None
            pharmacy_service.adjust_stock(
                db, med, movement_type,
                int(form_data.get("quantity", 0) or 0), user,
                reason=str(form_data.get("reason", "")).strip() or None,
                expiry_date=date.fromisoformat(expiry) if expiry else None,
                batch=batch,
            )
        except ValueError:
            pass
    return RedirectResponse(url="/pharmacie", status_code=303)
