"""Routes Recherche globale : page de résultats + suggestions (HTMX)
+ recherches récentes."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import login_required_redirect
from app.models import User
from app.services import recherche as recherche_service
from app.ui import render

router = APIRouter()

# Filtres de la page de résultats (n°6) : slug -> titre du groupe.
FILTRES = [
    ("tous", "Tous"),
    ("patients", "Patients"),
    ("consultations", "Consultations"),
    ("ordonnances", "Ordonnances"),
    ("medicaments", "Médicaments"),
    ("factures", "Factures"),
    ("rendez-vous", "Rendez-vous"),
    ("medecins", "Médecins"),
    ("paiements", "Paiements"),
]


@router.get("/recherche")
def recherche_page(request: Request, q: str = "", type: str = "tous",
                   db: Session = Depends(get_db),
                   user: User = Depends(login_required_redirect)):
    """Page de résultats complète (touche Entrée dans la barre).

    `type` filtre sur un seul groupe (n°6) et montre alors jusqu'à 20
    résultats de ce groupe. La recherche est enregistrée dans les
    recherches récentes de l'utilisateur (n°3).
    """
    slug = type if type in dict(FILTRES) else "tous"
    if slug == "tous":
        types = None
        par_groupe = recherche_service.PAR_GROUPE
    else:
        types = {dict(FILTRES)[slug]}
        par_groupe = 20
    resultat = recherche_service.global_search(
        db, q, par_groupe=par_groupe, types=types)
    if q.strip():
        recherche_service.enregistrer_recherche(db, user.id, q)
    return render(request, db, "recherche.html",
                  {"user": user, "q": q, "groups": resultat["groups"],
                   "total": resultat["total"],
                   "action": resultat["action"],
                   "jour_label": resultat["jour_label"],
                   "filtres": FILTRES, "type_actif": slug})


@router.get("/recherche/suggestions")
def recherche_suggestions(request: Request, q: str = "",
                          db: Session = Depends(get_db),
                          user: User = Depends(login_required_redirect)):
    """Fragment HTML du menu déroulant (appelé en direct pendant la frappe)."""
    resultat = recherche_service.global_search(db, q)
    return render(request, db, "partials/recherche_suggestions.html",
                  {"user": user, "q": q, "groups": resultat["groups"],
                   "total": resultat["total"],
                   "action": resultat["action"],
                   "lien_tout": resultat["lien_tout"]})


@router.get("/recherche/recentes")
def recherche_recentes(request: Request,
                       db: Session = Depends(get_db),
                       user: User = Depends(login_required_redirect)):
    """Fragment HTML des recherches récentes (barre vide, au focus — n°3)."""
    recentes = recherche_service.dernieres_recherches(db, user.id)
    return render(request, db, "partials/recherche_recentes.html",
                  {"user": user, "recentes": recentes})
