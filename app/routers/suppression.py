"""Routes Suppression : confirmation en deux étapes, puis suppression.

Administrateur seulement. La page de confirmation montre EXACTEMENT ce
qui sera supprimé (l'élément + chaque groupe lié, avec les nombres) ;
la suppression se fait en cascade et est notée dans le journal
d'activité. La suppression elle-même n'a lieu que sur le POST confirmé
(avec jeton CSRF) — un simple lien ne supprime jamais rien.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_roles, verify_csrf_token
from app.models import User
from app.services import suppression as suppression_service
from app.ui import render

router = APIRouter()


@router.get("/supprimer/{kind}/{obj_id}")
def supprimer_confirmer(request: Request, kind: str, obj_id: int,
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin"))):
    """Page de confirmation : ce qui sera supprimé, en détail."""
    spec = suppression_service.get_kind(kind)
    if spec is None:
        raise HTTPException(status_code=404, detail="Type inconnu")
    obj = suppression_service.load_object(db, spec, obj_id)
    if obj is None:
        return RedirectResponse(url=spec.redirect, status_code=303)
    try:
        apercu = spec.apercu(db, obj)
    except ValueError:
        # Ex. supprimer un compte qui n'est pas un infirmier, ou son
        # propre compte : l'élément n'est pas supprimable par cette
        # route — 404, comme un type inconnu.
        raise HTTPException(status_code=404, detail="Non supprimable ici")
    # Pour un patient, la page propose aussi l'archivage à la place :
    # l'archive n'a pas de bouton dans l'interface, la route existe.
    # Pas de proposition si le patient est déjà archivé.
    archiver_action = None
    if kind == "patient" and not getattr(obj, "archived", False):
        archiver_action = f"/patients/{obj_id}/archiver"
    return render(request, db, "supprimer_confirmer.html", {
        "user": user, "kind": kind, "obj_id": obj_id,
        "label": spec.label, "titre": spec.titre(obj),
        "apercu": apercu, "note": spec.note,
        "retour": spec.redirect, "archiver_action": archiver_action,
    })


@router.post("/supprimer/{kind}/{obj_id}")
def supprimer_executer(request: Request, kind: str, obj_id: int,
                       db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin")),
                       _: None = Depends(verify_csrf_token)):
    """Supprime l'élément (cascade) et journalise, puis redirige.

    L'aperçu est recalculé juste avant la suppression : si les données
    ont changé entre la confirmation et le clic, c'est bien ce qui est
    supprimé qui est journalisé.
    """
    spec = suppression_service.get_kind(kind)
    if spec is None:
        raise HTTPException(status_code=404, detail="Type inconnu")
    obj = suppression_service.load_object(db, spec, obj_id)
    if obj is None:
        return RedirectResponse(url=spec.redirect, status_code=303)
    try:
        spec.supprimer(db, obj, user)
    except ValueError:
        raise HTTPException(status_code=404, detail="Non supprimable ici")
    return RedirectResponse(url=spec.redirect, status_code=303)


@router.get("/vider/{partie}")
def vider_confirmer(request: Request, partie: str,
                    db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin"))):
    """Page de confirmation : vider entièrement une partie (v1.0.6).

    Chaque élément est supprimé avec sa cascade et sa ligne de journal,
    comme une suppression individuelle ; une ligne de synthèse trace
    l'opération. La suppression elle-même n'a lieu que sur le POST
    confirmé (avec jeton CSRF).
    """
    spec = suppression_service.get_partie(partie)
    if spec is None:
        raise HTTPException(status_code=404, detail="Partie inconnue")
    apercu = suppression_service.apercu_vider_partie(db, spec)
    if not apercu:
        return RedirectResponse(url=spec.redirect, status_code=303)
    return render(request, db, "vider_confirmer.html", {
        "user": user, "partie": partie, "label": spec.label,
        "apercu": apercu, "retour": spec.redirect,
    })


@router.post("/vider/{partie}")
def vider_executer(request: Request, partie: str,
                   db: Session = Depends(get_db),
                   user: User = Depends(require_roles("admin")),
                   _: None = Depends(verify_csrf_token)):
    """Vide entièrement une partie, puis redirige vers elle."""
    spec = suppression_service.get_partie(partie)
    if spec is None:
        raise HTTPException(status_code=404, detail="Partie inconnue")
    suppression_service.vider_partie(db, user, spec)
    return RedirectResponse(url=spec.redirect, status_code=303)
