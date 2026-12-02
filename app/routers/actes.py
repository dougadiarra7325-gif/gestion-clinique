"""Routes Tarifs des actes : liste, création, désactivation (admin) + conventions assurances."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import Acte, Insurance, InsuranceRate, User
from app.schemas import ActeCreate, InsuranceCreate, InsuranceRateCreate
from app.services import conventions as conventions_service
from app.services import tarifs as tarifs_service
from app.ui import render

router = APIRouter()


@router.get("/actes")
def actes_list(request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_roles("admin"))):
    """Liste des tarifs des actes (utilisés pour calculer les factures) + conventions.

    Seuls les actes non archivés sont affichés : un acte archivé vit
    dans les Archives (v1.0.6). `tous_actes` sert à l'affichage des
    tarifs conventionnés (un acte archivé peut encore en avoir).
    """
    tous_actes = tarifs_service.list_actes(db)
    actes = [a for a in tous_actes if not a.archived]
    insurances = conventions_service.list_insurances(db)
    rates = conventions_service.rates_map(db)
    return render(request, db, "actes.html", {
        "user": user, "actes": actes, "tous_actes": tous_actes,
        "insurances": insurances, "rates": rates,
    })


@router.get("/actes/supprimer-tout")
def actes_supprimer_tout_page(request: Request, db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin"))):
    """Page de confirmation : supprimer DÉFINITIVEMENT tous les actes
    (v1.0.6, règle finale)."""
    actes = [a for a in tarifs_service.list_actes(db) if not a.archived]
    if not actes:
        return RedirectResponse(url="/actes", status_code=303)
    return render(request, db, "actes_tout_supprimer.html", {
        "user": user, "actes": actes,
    })


@router.post("/actes/supprimer-tout")
def actes_supprimer_tout(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin")),
                         _: None = Depends(verify_csrf_token)):
    """Supprime définitivement tous les actes : la page Actes devient
    vide. Règle finale v1.0.6 : « Supprimer » ne désactive jamais."""
    tarifs_service.supprimer_tous_actes(db, user)
    return RedirectResponse(url="/actes", status_code=303)


@router.post("/actes")
async def acte_create(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin")),
                      _: None = Depends(verify_csrf_token)):
    """Crée un tarif d'acte."""
    form_data = await request.form()
    try:
        data = ActeCreate(
            label=str(form_data.get("label", "")).strip(),
            category=str(form_data.get("category", "")).strip() or None,
            price=int(form_data.get("price", 0) or 0),
        )
        tarifs_service.create_acte(db, data, user)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url="/actes", status_code=303)


@router.post("/actes/{acte_id}/archiver")
def acte_archive(request: Request, acte_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin")),
                 _: None = Depends(verify_csrf_token)):
    """Désactive un tarif d'acte (il reste sur les anciennes factures)."""
    acte = db.get(Acte, acte_id)
    if acte:
        tarifs_service.archive_acte(db, acte, user)
    return RedirectResponse(url="/actes", status_code=303)


@router.post("/actes/assurances")
async def insurance_create(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_roles("admin")),
                           _: None = Depends(verify_csrf_token)):
    """Crée une assurance conventionnée."""
    form_data = await request.form()
    try:
        data = InsuranceCreate(
            name=str(form_data.get("name", "")).strip(),
            notes=str(form_data.get("notes", "")).strip() or None,
        )
        conventions_service.create_insurance(db, data, user)
    except (ValidationError, ValueError):
        pass
    return RedirectResponse(url="/actes", status_code=303)


@router.post("/actes/assurances/{insurance_id}/tarifs")
async def insurance_rate_set(request: Request, insurance_id: int,
                             db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin")),
                             _: None = Depends(verify_csrf_token)):
    """Définit le tarif conventionné d'un acte pour une assurance."""
    insurance = db.get(Insurance, insurance_id)
    form_data = await request.form()
    if insurance:
        try:
            data = InsuranceRateCreate(
                acte_id=int(form_data.get("acte_id")),
                price=int(form_data.get("price", 0) or 0),
            )
            conventions_service.set_rate(db, insurance, data, user)
        except (ValidationError, ValueError, TypeError):
            pass
    return RedirectResponse(url="/actes", status_code=303)


@router.post("/actes/assurances/{insurance_id}/tarifs/{rate_id}/supprimer")
def insurance_rate_delete(request: Request, insurance_id: int, rate_id: int,
                          db: Session = Depends(get_db),
                          user: User = Depends(require_roles("admin")),
                          _: None = Depends(verify_csrf_token)):
    """Supprime un tarif conventionné (l'acte repasse au tarif normal)."""
    rate = db.get(InsuranceRate, rate_id)
    if rate and rate.insurance_id == insurance_id:
        conventions_service.delete_rate(db, rate, user)
    return RedirectResponse(url="/actes", status_code=303)
