"""Sécurité : hash bcrypt (passlib) et JWT local (python-jose)."""
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import JWT_ALGORITHM, JWT_EXPIRE_HOURS, SECRET_KEY

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
COOKIE_NAME = "access_token"


def hash_password(password: str) -> str:
    """Hash un mot de passe en clair avec bcrypt."""
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    """Vérifie un mot de passe en clair contre son hash bcrypt."""
    return pwd_context.verify(plain, hashed)


def create_access_token(username: str, role: str) -> str:
    """Crée un JWT local signé, expiration 8h.

    Le JWT porte aussi un jeton CSRF unique (claim « csrf ») : chaque
    formulaire qui modifie des données doit le renvoyer, ce qui empêche
    un site tiers de soumettre un formulaire à l'insu de l'utilisateur.
    """
    expire = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRE_HOURS)
    payload = {
        "sub": username,
        "role": role,
        "exp": expire,
        "csrf": secrets.token_urlsafe(32),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Décode un JWT ; retourne None si invalide ou expiré."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except JWTError:
        return None
