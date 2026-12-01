"""Dépendances FastAPI : utilisateur courant (cookie JWT), contrôle par rôle,
vérification CSRF et changement de mot de passe obligatoire à la 1re connexion."""
import secrets

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import COOKIE_NAME, decode_access_token

PASSWORD_CHANGE_PATH = "/mot-de-passe"


def _load_user(request: Request, db: Session) -> User:
    """Lit le JWT du cookie et charge le compte (sans autre contrôle)."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Non authentifié"
        )
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expirée"
        )
    user = db.query(User).filter(User.username == payload.get("sub")).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Compte inactif"
        )
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Utilisateur courant ; impose le changement de mot de passe initial.

    Un compte qui n'a pas encore changé son mot de passe par défaut est
    redirigé vers /mot-de-passe (sauf sur cette page elle-même).
    """
    user = _load_user(request, db)
    if user.must_change_password and request.url.path != PASSWORD_CHANGE_PATH:
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            detail="Changement de mot de passe requis",
            headers={"Location": PASSWORD_CHANGE_PATH},
        )
    return user


def get_user_for_password_change(
    request: Request, db: Session = Depends(get_db)
) -> User:
    """Utilisateur courant sans le contrôle « mot de passe à changer ».

    Réservé à la page /mot-de-passe elle-même (évite une boucle de redirection).
    """
    return _load_user(request, db)


async def verify_csrf_token(request: Request) -> None:
    """Vérifie le jeton CSRF du formulaire contre celui du JWT de session.

    Le jeton est rendu dans chaque formulaire (champ caché « csrf_token ») et
    comparé en temps constant au claim « csrf » du JWT signé. Sans jeton
    valide : 403. Les formulaires de connexion n'en ont pas (pas de session
    encore) : ils sont couverts par le contrôle d'origine (middleware).
    """
    token = request.cookies.get(COOKIE_NAME)
    payload = decode_access_token(token) if token else None
    expected = str(payload.get("csrf", "")) if payload else ""
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Session invalide"
        )
    form = await request.form()
    submitted = str(form.get("csrf_token", ""))
    if not submitted or not secrets.compare_digest(submitted, expected):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Jeton CSRF invalide"
        )


def require_roles(*roles: str):
    """Fabrique une dépendance qui exige l'un des rôles donnés."""

    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles and user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Accès refusé"
            )
        return user

    return _check


def login_required_redirect(request: Request, db: Session = Depends(get_db)):
    """Variante pour les pages HTML : redirige vers /login au lieu d'une 401."""
    try:
        return get_current_user(request, db)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_303_SEE_OTHER:
            raise
        raise HTTPException(
            status_code=status.HTTP_303_SEE_OTHER,
            detail="Redirection login",
            headers={"Location": "/login"},
        )
