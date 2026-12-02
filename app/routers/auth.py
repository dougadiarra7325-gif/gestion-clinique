"""Authentification : login / logout (cookie JWT, verrouillage après 5 échecs),
changement de mot de passe obligatoire à la 1re connexion.

Toutes les tentatives de connexion (réussite, échec, verrouillage) sont
journalisées dans audit_log, sans jamais y écrire de mot de passe.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.audit import log_action
from app.config import LOCKOUT_MINUTES, MAX_LOGIN_ATTEMPTS
from app.database import get_db
from app.deps import (
    get_user_for_password_change, login_required_redirect, verify_csrf_token,
)
from app.models import User
from app.security import (
    COOKIE_NAME, create_access_token, verify_password,
)
from app.services import comptes
from app.ui import render

router = APIRouter()


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db),
               erreur: str = ""):
    """Affiche la page de connexion.

    `?erreur=session` : la session a expiré (jeton CSRF invalide) —
    on l'explique au lieu de laisser l'utilisateur bloqué sans message.
    """
    message = None
    if erreur == "session":
        message = "Votre session a expiré. Reconnectez-vous."
    return render(request, db, "login.html", {"error": message})


@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    """Vérifie les identifiants ; verrouille le compte après 5 échecs.

    On se connecte avec son nom d'utilisateur OU son e-mail (sans tenir
    compte de la casse), avec le même mot de passe. Un compte désactivé
    par l'administrateur ne peut plus se connecter.
    """
    form_data = await request.form()
    username = str(form_data.get("username", "")).strip()
    password = str(form_data.get("password", ""))
    user = db.query(User).filter(User.username == username).first()
    if user is None and "@" in username:
        user = db.query(User).filter(
            func.lower(User.email) == username.lower()).first()
    now = datetime.utcnow()
    if user and user.locked_until and user.locked_until > now:
        log_action(db, user, "auth.locked", "user", user.id,
                   {"username": username})
        db.commit()
        return render(
            request, db, "login.html",
            {"error": "Compte verrouillé. Réessayez plus tard."},
        )
    if user and not user.is_active:
        log_action(db, user, "auth.login_failed", "user", user.id,
                   {"username": username})
        db.commit()
        return render(
            request, db, "login.html",
            {"error": "Compte désactivé. "
                      "Demandez à l'administrateur de le réactiver."},
        )
    if not user or not verify_password(password, user.hashed_password):
        if user:
            user.failed_attempts += 1
            if user.failed_attempts >= MAX_LOGIN_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.failed_attempts = 0
                log_action(db, user, "auth.locked", "user", user.id,
                           {"username": username})
            log_action(db, user, "auth.login_failed", "user", user.id,
                       {"username": username})
        else:
            log_action(db, None, "auth.login_failed", "user", None,
                       {"username": username})
        db.commit()
        return render(
            request, db, "login.html",
            {"error": "Identifiants incorrects."},
        )
    user.failed_attempts = 0
    user.locked_until = None
    db.commit()
    log_action(db, user, "auth.login", "user", user.id, {"username": username})
    db.commit()
    token = create_access_token(user.username, user.role)
    target = "/mot-de-passe" if user.must_change_password else "/"
    response = RedirectResponse(url=target, status_code=303)
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="lax", max_age=8 * 3600
    )
    return response


@router.get("/mot-de-passe")
def password_change_page(
    request: Request, db: Session = Depends(get_db),
    user: User = Depends(get_user_for_password_change),
):
    """Formulaire de changement de mot de passe (1re connexion ou volontaire)."""
    return render(request, db, "change_password.html",
                  {"user": user, "error": None})


@router.post("/mot-de-passe")
async def password_change(
    request: Request, db: Session = Depends(get_db),
    user: User = Depends(get_user_for_password_change),
    _: None = Depends(verify_csrf_token),
):
    """Change le mot de passe de l'utilisateur connecté.

    Le nouveau mot de passe doit faire au moins 8 caractères et être
    différent de l'ancien. Après le changement, le compte n'est plus
    marqué « mot de passe à changer ».
    """
    form_data = await request.form()
    error = comptes.change_password(
        db, user,
        str(form_data.get("current_password", "")),
        str(form_data.get("new_password", "")),
        str(form_data.get("confirm_password", "")),
    )
    if error:
        return render(request, db, "change_password.html",
                      {"user": user, "error": error})
    db.commit()
    log_action(db, user, "auth.password_change", "user", user.id, {})
    db.commit()
    return RedirectResponse(url="/", status_code=303)


@router.get("/mon-compte")
def mon_compte_page(request: Request, db: Session = Depends(get_db),
                    user: User = Depends(login_required_redirect)):
    """Page « Mon compte » : mes informations, changer mon e-mail et
    mon mot de passe."""
    return render(request, db, "mon_compte.html",
                  {"user": user, "error": None, "message": None})


@router.post("/mon-compte/nom")
async def mon_compte_nom(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(login_required_redirect),
                         _: None = Depends(verify_csrf_token)):
    """Change mon nom complet (et mon téléphone) — v1.0.6.

    L'e-mail ne change pas ici (il a sa propre carte, avec le mot de
    passe actuel pour confirmer). Le nouveau nom est journalisé ; les
    soins déjà faits gardent l'ancien nom en texte.
    """
    form_data = await request.form()
    try:
        comptes.modifier_identite(
            db, user, user,
            str(form_data.get("full_name", "")),
            None,
            str(form_data.get("phone", "")),
        )
    except ValueError as exc:
        return render(request, db, "mon_compte.html",
                      {"user": user, "error": str(exc), "message": None})
    db.commit()
    return render(request, db, "mon_compte.html",
                  {"user": user, "error": None,
                   "message": "Nom modifié."})


@router.post("/mon-compte/email")
async def mon_compte_email(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(login_required_redirect),
                           _: None = Depends(verify_csrf_token)):
    """Change mon e-mail (mot de passe actuel obligatoire pour confirmer).

    L'e-mail doit être unique : deux comptes ne peuvent pas avoir le
    même. Le champ vide retire l'e-mail du compte.
    """
    form_data = await request.form()
    try:
        comptes.change_email(
            db, user,
            str(form_data.get("new_email", "")),
            str(form_data.get("current_password", "")),
        )
    except ValueError as exc:
        return render(request, db, "mon_compte.html",
                      {"user": user, "error": str(exc), "message": None})
    db.commit()
    log_action(db, user, "user.email_change", "user", user.id,
               {"email": user.email or ""})
    db.commit()
    return render(request, db, "mon_compte.html",
                  {"user": user, "error": None,
                   "message": "E-mail modifié."})


@router.post("/mon-compte/mot-de-passe")
async def mon_compte_password(request: Request, db: Session = Depends(get_db),
                              user: User = Depends(login_required_redirect),
                              _: None = Depends(verify_csrf_token)):
    """Change mon mot de passe (mêmes règles que /mot-de-passe)."""
    form_data = await request.form()
    error = comptes.change_password(
        db, user,
        str(form_data.get("current_password", "")),
        str(form_data.get("new_password", "")),
        str(form_data.get("confirm_password", "")),
    )
    if error:
        return render(request, db, "mon_compte.html",
                      {"user": user, "error": error, "message": None})
    db.commit()
    log_action(db, user, "auth.password_change", "user", user.id, {})
    db.commit()
    return render(request, db, "mon_compte.html",
                  {"user": user, "error": None,
                   "message": "Mot de passe modifié."})


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db),
           user: User = Depends(login_required_redirect),
           _: None = Depends(verify_csrf_token)):
    """Déconnecte (supprime le cookie JWT).

    En POST avec jeton CSRF : une page tierce ne peut pas déconnecter
    l'utilisateur à son insu (une simple image ne suffit plus).
    La déconnexion est journalisée, comme la connexion.
    """
    log_action(db, user, "auth.logout", "user", user.id, {})
    db.commit()
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(COOKIE_NAME)
    return response
