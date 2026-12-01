"""Routes Forfaits de soins : gestion des forfaits (admin) + abonnements."""
from datetime import date

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import Package, Patient, User
from app.schemas import PackageCreate, SubscriptionCreate
from app.services import forfaits as forfaits_service
from app.ui import render

router = APIRouter()


@router.get("/forfaits")
def packages_list(request: Request, db: Session = Depends(get_db),
                  user: User = Depends(login_required_redirect)):
    """Forfaits de soins et abonnements (gestion admin + liste)."""
    packages = forfaits_service.list_packages(db)
    subscriptions = forfaits_service.list_subscriptions(db)
    return render(request, db, "forfaits.html", {
        "user": user, "packages": packages, "subscriptions": subscriptions,
    })


@router.post("/forfaits")
async def package_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin")),
                         _: None = Depends(verify_csrf_token)):
    """Crée un forfait de soins."""
    form_data = await request.form()
    try:
        data = PackageCreate(
            name=str(form_data.get("name", "")).strip(),
            price=int(form_data.get("price", 0) or 0),
            duration_days=int(form_data.get("duration_days", 0) or 0),
            consultations_included=int(form_data.get("consultations_included", 0) or 0),
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        forfaits_service.create_package(db, data, user)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url="/forfaits", status_code=303)


@router.post("/forfaits/abonnements")
async def subscription_create(request: Request, db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin", "reception")),
                              _: None = Depends(verify_csrf_token)):
    """Abonne un patient à un forfait."""
    form_data = await request.form()
    try:
        data = SubscriptionCreate(
            patient_id=int(form_data.get("patient_id")),
            package_id=int(form_data.get("package_id")),
            start_date=date.fromisoformat(str(form_data.get("start_date"))),
        )
        forfaits_service.subscribe(db, data, user)
    except (ValidationError, ValueError, TypeError):
        pass
    return RedirectResponse(url="/forfaits", status_code=303)
