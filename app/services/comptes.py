"""Comptes utilisateurs avec e-mail : création, changement d'e-mail,
désactivation / réactivation, réinitialisation du mot de passe par
l'administrateur.

Aucun envoi d'e-mail : l'application marche sans internet. Quand un
mot de passe est oublié, l'administrateur donne un nouveau mot de
passe temporaire en personne ; l'utilisateur doit le changer à sa
prochaine connexion. Un compte désactivé ne peut plus se connecter —
il n'est jamais supprimé, son historique reste dans le journal.
"""
import re

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import User
from app.security import hash_password, verify_password

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ROLES = ("admin", "medecin", "infirmier", "reception", "caissier")


def normalize_email(email: str | None) -> str | None:
    """Nettoie un e-mail : espaces enlevés, minuscules ; vide -> None."""
    if not email:
        return None
    cleaned = email.strip().lower()
    return cleaned or None


def is_valid_email(email: str | None) -> bool:
    """E-mail vide accepté (facultatif) ; sinon format « nom@domaine.xx »."""
    if not email:
        return True
    return bool(EMAIL_RE.match(email.strip()))


def email_taken(db: Session, email: str | None,
                exclude_user_id: int | None = None) -> bool:
    """Vrai si un autre compte utilise déjà cet e-mail (sans tenir compte
    de la casse). Un e-mail vide n'est jamais « pris »."""
    cleaned = normalize_email(email)
    if not cleaned:
        return False
    query = db.query(User).filter(func.lower(User.email) == cleaned)
    if exclude_user_id is not None:
        query = query.filter(User.id != exclude_user_id)
    return query.first() is not None


def create_user(db: Session, admin_user: User, username: str, full_name: str,
                email: str | None, password: str, role: str) -> User:
    """Crée un compte (mot de passe temporaire, à changer à la 1re
    connexion). Lève ValueError avec un message français si refusé."""
    username = (username or "").strip()
    full_name = (full_name or "").strip()
    email = normalize_email(email)
    if len(username) < 3:
        raise ValueError(
            "Le nom d'utilisateur doit faire au moins 3 caractères.")
    if not full_name:
        raise ValueError("Le nom complet est obligatoire.")
    if role not in ROLES:
        raise ValueError("Rôle inconnu.")
    if len(password or "") < 8:
        raise ValueError(
            "Le mot de passe doit faire au moins 8 caractères.")
    if email and not is_valid_email(email):
        raise ValueError(
            "L'e-mail n'est pas valide (exemple : marie@clinique.ml).")
    if db.query(User).filter(User.username == username).first():
        raise ValueError("Ce nom d'utilisateur existe déjà.")
    if email_taken(db, email):
        raise ValueError("Cet e-mail est déjà utilisé par un autre compte.")
    user = User(
        username=username, full_name=full_name, email=email,
        hashed_password=hash_password(password), role=role,
        must_change_password=True, created_by=admin_user.id,
    )
    db.add(user)
    db.flush()
    return user


def modifier_identite(db: Session, actor: User, target: User,
                      full_name: str, email: str | None,
                      phone: str | None) -> None:
    """Modifie le nom complet, l'e-mail et le téléphone d'un compte.

    `email=None` = on ne touche pas à l'e-mail (la modification
    d'e-mail avec mot de passe actuel reste sur « Mon compte ») ;
    `email=""` = on retire l'e-mail. Lève ValueError avec un message
    français si refusé. Le nom modifié est journalisé (qui, quand,
    nouveau nom) ; l'ancien nom reste dans les lignes de journal et
    sur les soins déjà faits, qui gardent le nom en texte.
    """
    from app.audit import log_action

    full_name = (full_name or "").strip()
    if not full_name:
        raise ValueError("Le nom complet est obligatoire.")
    if email is not None:
        email = normalize_email(email)
        if email and not is_valid_email(email):
            raise ValueError(
                "L'e-mail n'est pas valide (exemple : marie@clinique.ml).")
        if email_taken(db, email, exclude_user_id=target.id):
            raise ValueError(
                "Cet e-mail est déjà utilisé par un autre compte.")
        target.email = email
    target.full_name = full_name
    target.phone = (phone or "").strip() or None
    db.flush()
    log_action(db, actor, "user.name_change", "user", target.id,
               {"nom": full_name, "username": target.username})


def change_email(db: Session, user: User, new_email: str | None,
                 current_password: str) -> None:
    """Change l'e-mail du compte ; le mot de passe actuel est obligatoire
    pour confirmer. Lève ValueError avec un message français si refusé."""
    if not verify_password(current_password or "", user.hashed_password):
        raise ValueError("Mot de passe actuel incorrect.")
    cleaned = normalize_email(new_email)
    if cleaned and not is_valid_email(cleaned):
        raise ValueError(
            "L'e-mail n'est pas valide (exemple : marie@clinique.ml).")
    if email_taken(db, cleaned, exclude_user_id=user.id):
        raise ValueError("Cet e-mail est déjà utilisé par un autre compte.")
    user.email = cleaned
    db.flush()


def change_password(db: Session, user: User, current: str,
                    new_password: str, confirm: str) -> str | None:
    """Change le mot de passe ; retourne le message d'erreur ou None.

    Mêmes règles pour le changement forcé à la 1re connexion
    (/mot-de-passe) et le changement volontaire (« Mon compte »).
    """
    if not verify_password(current or "", user.hashed_password):
        return "Mot de passe actuel incorrect."
    if len(new_password or "") < 8:
        return "Le nouveau mot de passe doit faire au moins 8 caractères."
    if new_password != confirm:
        return "La confirmation ne correspond pas au nouveau mot de passe."
    if verify_password(new_password, user.hashed_password):
        return "Le nouveau mot de passe doit être différent de l'ancien."
    user.hashed_password = hash_password(new_password)
    user.must_change_password = False
    db.flush()
    return None


def set_active(db: Session, admin_user: User, target: User,
               active: bool) -> None:
    """Désactive ou réactive un compte (jamais de suppression)."""
    if target.id == admin_user.id and not active:
        raise ValueError("Vous ne pouvez pas désactiver votre propre compte.")
    target.is_active = active
    db.flush()


def reset_password(db: Session, admin_user: User, target: User,
                   temp_password: str) -> None:
    """Nouveau mot de passe temporaire, donné en personne par
    l'administrateur : l'utilisateur devra le changer à sa prochaine
    connexion. Le compte est aussi déverrouillé s'il était bloqué."""
    if target.id == admin_user.id:
        raise ValueError(
            "Pour votre propre mot de passe, utilisez « Mon compte ».")
    if len(temp_password or "") < 8:
        raise ValueError(
            "Le mot de passe temporaire doit faire au moins 8 caractères.")
    target.hashed_password = hash_password(temp_password)
    target.must_change_password = True
    target.failed_attempts = 0
    target.locked_until = None
    db.flush()
