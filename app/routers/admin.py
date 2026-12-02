"""Routes Admin : utilisateurs, praticiens, audit, paramètres, sauvegarde."""
import io
import re
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import (
    FileResponse, PlainTextResponse, RedirectResponse, Response,
)
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import config
from app.audit import action_label, log_action, log_journal_reset
from app.config import THEME_DEFAULTS, USB_BACKUP_FOLDER
from app.database import get_db
from app.deps import login_required_redirect, require_roles, verify_csrf_token
from app.models import AuditLog, Practitioner, Setting, User
from app.pdf import LOGO_EXTENSIONS, LOGO_MAX_BYTES, clinic_logo_path
from app.services import backup as backup_service
from app.services import comptes as comptes_service
from app.services import demo_data as demo_data_service
from app.services import reinitialisation as reinitialisation_service
from app.services.themes import PALETTES
from app.ui import render

router = APIRouter()

# Couleurs du thème : seules les valeurs hexadécimales sont acceptées.
# Sans ce contrôle, un administrateur (ou un formulaire piégé) pouvait
# injecter du CSS arbitraire via les paramètres, les couleurs étant
# injectées dans un bloc <style> du gabarit.
COLOR_KEYS = {
    "theme_primary", "theme_secondary", "theme_background",
    "theme_card", "theme_text", "theme_border",
}
HEX_COLOR = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


@router.get("/admin")
def admin_page(request: Request, db: Session = Depends(get_db),
               user: User = Depends(require_roles("admin"))):
    """Panneau d'administration : comptes, praticiens, audit, paramètres, sauvegardes."""
    return render(request, db, "admin.html", {
        "user": user, **_admin_page_context(db),
    })


def _admin_page_context(db: Session, error: str | None = None) -> dict:
    """Contexte de la page Administration (Réglages), avec erreur éventuelle.

    Partagé entre la page elle-même et les routes qui la ré-affichent
    avec un message d'erreur (ex : restauration d'une sauvegarde
    introuvable) au lieu d'une redirection silencieuse.
    """
    users = db.query(User).order_by(User.username).all()
    practitioners = db.query(Practitioner).all()
    infirmiers = db.query(User).filter(User.role == "infirmier").order_by(
        User.full_name).all()
    audit = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100).all()
    settings = {s.key: s.value for s in db.query(Setting).all()}
    for key, default in THEME_DEFAULTS.items():
        settings.setdefault(key, default)
    backups = backup_service.list_backups()
    auto_backups = backup_service.list_auto_backups()
    auto_info = []
    for path in auto_backups:
        size = backup_service.backup_size(path)
        auto_info.append({
            "name": path.name,
            "date": datetime.fromtimestamp(
                path.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
            "size": f"{size / 1024:.0f} Ko" if size >= 1024 else f"{size} o",
        })
    status = backup_service.get_auto_backup_status(db)
    last_at_display = ""
    if status["last_at"]:
        try:
            last_at_display = datetime.fromisoformat(
                status["last_at"]).strftime("%d/%m/%Y %H:%M")
        except ValueError:
            last_at_display = status["last_at"]
    auto_status = {
        **status,
        "last_at_display": last_at_display,
        "last_usb_display": {
            "ok": "OK",
            "absente": "Clé USB absente",
            "erreur": "Erreur",
        }.get(status["last_usb"], "—"),
    }
    return {
        "users": users, "practitioners": practitioners,
        "infirmiers": infirmiers,
        "audit": audit, "settings": settings, "backups": backups,
        "auto_backups": auto_info, "auto_status": auto_status,
        "auto_dir": str(backup_service.AUTO_BACKUPS_DIR),
        "usb_folder": USB_BACKUP_FOLDER, "error": error,
        "demo_deja_charge": demo_data_service.demo_deja_charge(db),
        "palettes": PALETTES,
    }


@router.get("/admin/journal")
def journal_page(request: Request, page: int = 1, utilisateur: str = "",
                 action: str = "", date: str = "",
                 db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin"))):
    """Journal d'activité complet (administrateur / gérant).

    Tout l'historique, jamais effacé : qui a fait quoi et quand
    (création, modification, archivage, connexion, sauvegarde…).
    50 lignes par page, filtres par utilisateur, par action et par date.
    """
    PAR_PAGE = 50
    if page < 1:
        page = 1
    query = (
        db.query(AuditLog, User)
        .outerjoin(User, AuditLog.user_id == User.id)
    )
    utilisateur_id = None
    if utilisateur.strip().isdigit():
        utilisateur_id = int(utilisateur.strip())
        query = query.filter(AuditLog.user_id == utilisateur_id)
    if action.strip():
        query = query.filter(AuditLog.action == action.strip())
    date_filtre = ""
    if date.strip():
        try:
            datetime.strptime(date.strip(), "%Y-%m-%d")
            date_filtre = date.strip()
            query = query.filter(func.date(AuditLog.created_at) == date_filtre)
        except ValueError:
            pass
    total = query.count()
    pages = max(1, (total + PAR_PAGE - 1) // PAR_PAGE)
    if page > pages:
        page = pages
    lignes = (
        query.order_by(AuditLog.created_at.desc())
        .offset((page - 1) * PAR_PAGE).limit(PAR_PAGE).all()
    )
    entrees = []
    for entree, auteur in lignes:
        if auteur is not None:
            nom = f"{auteur.full_name} ({auteur.username})"
        elif entree.user_id:
            nom = f"Utilisateur #{entree.user_id}"
        else:
            nom = "—"
        entrees.append({
            "date": entree.created_at.strftime("%d/%m/%Y %H:%M"),
            "utilisateur": nom,
            "action": entree.action,
            "libelle": action_label(entree.action),
            "entite": (f"{entree.entity_type} {entree.entity_id}"
                       if entree.entity_id else entree.entity_type),
            "details": entree.details or "",
        })
    utilisateurs = db.query(User).order_by(User.username).all()
    actions = [a for (a,) in db.query(AuditLog.action).distinct()
               .order_by(AuditLog.action).all()]
    return render(request, db, "journal.html", {
        "user": user, "entrees": entrees, "total": total,
        "page": page, "pages": pages,
        "utilisateurs": utilisateurs, "utilisateur_id": utilisateur_id,
        "actions": actions, "action_filtre": action.strip(),
        "date_filtre": date_filtre,
        "action_label": action_label,
    })


@router.get("/admin/journal/reinitialiser")
def journal_reinitialiser_page(request: Request,
                               db: Session = Depends(get_db),
                               user: User = Depends(require_roles("admin"))):
    """Page de confirmation de la réinitialisation du journal.

    Affiche combien de lignes vont être effacées. La suppression
    elle-même n'a lieu que sur le POST confirmé (avec jeton CSRF).
    """
    total = db.query(AuditLog).count()
    return render(request, db, "journal_reinitialiser.html", {
        "user": user, "total": total,
    })


@router.post("/admin/journal/reinitialiser")
async def journal_reinitialiser(request: Request,
                                db: Session = Depends(get_db),
                                user: User = Depends(require_roles("admin")),
                                _: None = Depends(verify_csrf_token)):
    """Réinitialise le journal d'activité (administrateur seulement).

    Efface TOUTES les lignes puis écrit aussitôt la ligne de
    réinitialisation (« Journal réinitialisé par … le … »), seule ligne
    qui survit — la réinitialisation reste donc visible et traçable.
    Sans le champ de confirmation, rien n'est effacé : retour à la page
    de confirmation.
    """
    form_data = await request.form()
    if str(form_data.get("confirmer", "")) != "oui":
        return RedirectResponse(url="/admin/journal/reinitialiser",
                                status_code=303)
    db.query(AuditLog).delete()
    log_journal_reset(db, user)
    db.commit()
    return RedirectResponse(url="/admin/journal", status_code=303)


@router.get("/admin/charger-demo")
def charger_demo_page(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(require_roles("admin"))):
    """Page de confirmation du chargement des données de démo.

    Les données de démo sont celles de la démo web : 2 patients, 1 médecin,
    1 employé, 1 consultation, 1 ordonnance, 1 paiement de 9 755 FCFA, les
    horaires du médecin et les réglages « BRONBAH / Kati / 73255873 ».
    L'application démarre vide par défaut : rien n'est chargé sans ce clic.
    """
    return render(request, db, "charger_demo.html", {
        "user": user,
        "deja_charge": demo_data_service.demo_deja_charge(db),
    })


@router.post("/admin/charger-demo")
async def charger_demo(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin")),
                       _: None = Depends(verify_csrf_token)):
    """Charge les données de démo (administrateur seulement, avec confirmation).

    Un deuxième clic est refusé : les données ne sont chargées qu'une fois.
    Après le chargement, redirection vers le tableau de bord, qui montre
    alors les chiffres de la démo (1 consultation aujourd'hui, 9 755 FCFA).
    """
    form_data = await request.form()
    if str(form_data.get("confirmer", "")) != "oui":
        return RedirectResponse(url="/admin/charger-demo", status_code=303)
    try:
        demo_data_service.charger_donnees_demo(db, user)
    except ValueError as exc:
        return render(request, db, "charger_demo.html", {
            "user": user, "deja_charge": True, "error": str(exc),
        })
    return RedirectResponse(url="/", status_code=303)


@router.get("/admin/vider-demo")
def vider_demo_page(request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_roles("admin"))):
    """Page de confirmation du vidage des données de démo (v1.0.4).

    Explique ce qui sera supprimé et ce qui est gardé (compte admin,
    journal d'activité). Le vidage lui-même n'a lieu que sur le POST
    confirmé (avec jeton CSRF).
    """
    return render(request, db, "vider_demo.html", {
        "user": user,
        "deja_charge": demo_data_service.demo_deja_charge(db),
    })


@router.post("/admin/vider-demo")
async def vider_demo(request: Request, db: Session = Depends(get_db),
                     user: User = Depends(require_roles("admin")),
                     _: None = Depends(verify_csrf_token)):
    """Vide les données de démo (administrateur seulement, avec confirmation).

    L'application redevient vide (compte admin seulement), prête à être
    donnée à une clinique cliente. Le journal est gardé, avec une ligne
    « demo.vider ». Sans confirmation, rien n'est effacé : retour à la
    page de confirmation.
    """
    form_data = await request.form()
    if str(form_data.get("confirmer", "")) != "oui":
        return RedirectResponse(url="/admin/vider-demo", status_code=303)
    demo_data_service.vider_donnees_demo(db, user)
    return RedirectResponse(url="/", status_code=303)


@router.get("/admin/infirmiers/nouveau")
def infirmier_nouveau_form(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_roles("admin"))):
    """Formulaire d'inscription d'un infirmier (v1.0.6)."""
    return render(request, db, "infirmier_nouveau.html", {
        "user": user, "error": None, "values": {},
    })


@router.post("/admin/infirmiers/nouveau")
async def infirmier_nouveau_creer(request: Request,
                                  db: Session = Depends(get_db),
                                  user: User = Depends(require_roles("admin")),
                                  _: None = Depends(verify_csrf_token)):
    """Inscrit l'infirmier (compte rôle infirmier, mot de passe
    temporaire à changer à la 1re connexion) et affiche le mot de passe
    temporaire en grand, pour le donner en main propre."""
    form_data = await request.form()
    values = {
        "full_name": str(form_data.get("full_name", "")).strip(),
        "username": str(form_data.get("username", "")).strip(),
        "email": str(form_data.get("email", "")).strip(),
        "phone": str(form_data.get("phone", "")).strip(),
    }
    temp_password = str(form_data.get("temp_password", "")).strip()
    try:
        new_user = comptes_service.create_user(
            db, user, values["username"], values["full_name"],
            values["email"] or None, temp_password, "infirmier")
    except ValueError as exc:
        return render(request, db, "infirmier_nouveau.html", {
            "user": user, "error": str(exc), "values": values,
        })
    if values["phone"]:
        new_user.phone = values["phone"]
    log_action(db, user, "user.create", "user", new_user.id,
               {"username": new_user.username, "role": "infirmier"})
    db.commit()
    return render(request, db, "infirmier_cree.html", {
        "user": user, "infirmier": new_user,
        "temp_password": temp_password,
    })


@router.get("/admin/comptes/{user_id}/modifier")
def compte_modifier_form(request: Request, user_id: int,
                         db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin"))):
    """Formulaire de modification du nom (et e-mail, téléphone) d'un
    compte (v1.0.6)."""
    target = db.get(User, user_id)
    if target is None:
        return RedirectResponse(url="/admin/comptes", status_code=303)
    return render(request, db, "compte_modifier.html", {
        "user": user, "target": target, "error": None,
    })


@router.post("/admin/comptes/{user_id}/modifier")
async def compte_modifier(request: Request, user_id: int,
                          db: Session = Depends(get_db),
                          user: User = Depends(require_roles("admin")),
                          _: None = Depends(verify_csrf_token)):
    """Modifie le nom complet (et e-mail, téléphone) d'un compte."""
    target = db.get(User, user_id)
    if target is None:
        return RedirectResponse(url="/admin/comptes", status_code=303)
    form_data = await request.form()
    try:
        comptes_service.modifier_identite(
            db, user, target,
            str(form_data.get("full_name", "")),
            str(form_data.get("email", "")),
            str(form_data.get("phone", "")),
        )
    except ValueError as exc:
        return render(request, db, "compte_modifier.html", {
            "user": user, "target": target, "error": str(exc),
        })
    db.commit()
    return RedirectResponse(url="/admin/comptes", status_code=303)


@router.get("/admin/reinitialiser")
def reinitialiser_page(request: Request, db: Session = Depends(get_db),
                       user: User = Depends(require_roles("admin"))):
    """Page de confirmation de la réinitialisation complète (v1.0.6).

    Liste tout ce qui sera effacé. La réinitialisation elle-même n'a
    lieu que sur le POST confirmé (avec jeton CSRF).
    """
    apercu = reinitialisation_service.apercu_reinitialisation(db)
    return render(request, db, "reinitialiser.html", {
        "user": user, "compteurs": apercu["compteurs"],
        "journal": apercu["journal"],
    })


@router.post("/admin/reinitialiser")
async def reinitialiser(request: Request, db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin")),
                        _: None = Depends(verify_csrf_token)):
    """Réinitialise TOUTE l'application (administrateur seulement).

    Une sauvegarde automatique est créée AVANT tout effacement (dossier
    daté dans Sauvegardes + copie USB). Sans confirmation, rien n'est
    effacé : retour à la page de confirmation.
    """
    form_data = await request.form()
    if str(form_data.get("confirmer", "")) != "oui":
        return RedirectResponse(url="/admin/reinitialiser", status_code=303)
    reinitialisation_service.reinitialiser_application(db, user)
    return RedirectResponse(url="/admin", status_code=303)


def _save_setting(db: Session, key: str, value: str, user_id: int) -> None:
    """Écrit un réglage (créé s'il n'existe pas)."""
    setting = db.query(Setting).filter(Setting.key == key).first()
    if setting:
        setting.value = value
    else:
        db.add(Setting(key=key, value=value, created_by=user_id))


@router.post("/admin/utilisateurs")
async def admin_create_user(request: Request, db: Session = Depends(get_db),
                            user: User = Depends(require_roles("admin")),
                            _: None = Depends(verify_csrf_token)):
    """Crée un compte utilisateur (mot de passe hashé bcrypt).

    Le nouveau compte doit changer son mot de passe initial à la
    1re connexion : l'administrateur ne connaît jamais le mot de passe
    définitif de l'utilisateur.
    """
    form_data = await request.form()
    try:
        new_user = comptes_service.create_user(
            db, user,
            str(form_data.get("username", "")),
            str(form_data.get("full_name", "")),
            str(form_data.get("email", "")),
            str(form_data.get("password", "")),
            str(form_data.get("role", "reception")),
        )
    except ValueError:
        return RedirectResponse(url="/admin", status_code=303)
    log_action(db, user, "user.create", "user", new_user.id,
               {"username": new_user.username, "role": new_user.role})
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin/comptes")
def comptes_page(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin"))):
    """Liste de tous les comptes + création (administrateur seulement).

    L'administrateur voit le compte de chacun : nom d'utilisateur,
    e-mail, rôle, actif ou désactivé.
    """
    users = db.query(User).order_by(User.username).all()
    return render(request, db, "comptes.html", {
        "user": user, "users": users, "error": None,
    })


@router.post("/admin/comptes")
async def comptes_create(request: Request, db: Session = Depends(get_db),
                         user: User = Depends(require_roles("admin")),
                         _: None = Depends(verify_csrf_token)):
    """Crée un compte depuis la page Comptes (mot de passe temporaire,
    à changer à la 1re connexion)."""
    form_data = await request.form()
    try:
        new_user = comptes_service.create_user(
            db, user,
            str(form_data.get("username", "")),
            str(form_data.get("full_name", "")),
            str(form_data.get("email", "")),
            str(form_data.get("password", "")),
            str(form_data.get("role", "reception")),
        )
    except ValueError as exc:
        users = db.query(User).order_by(User.username).all()
        return render(request, db, "comptes.html", {
            "user": user, "users": users, "error": str(exc),
        })
    log_action(db, user, "user.create", "user", new_user.id,
               {"username": new_user.username, "role": new_user.role})
    db.commit()
    return RedirectResponse(url="/admin/comptes", status_code=303)


@router.post("/admin/comptes/{user_id}/desactiver")
async def comptes_desactiver(request: Request, user_id: int,
                             db: Session = Depends(get_db),
                             user: User = Depends(require_roles("admin")),
                             _: None = Depends(verify_csrf_token)):
    """Désactive un compte : il ne peut plus se connecter, mais il
    n'est jamais supprimé — son historique reste dans le journal."""
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(url="/admin/comptes", status_code=303)
    try:
        comptes_service.set_active(db, user, target, False)
    except ValueError as exc:
        users = db.query(User).order_by(User.username).all()
        return render(request, db, "comptes.html", {
            "user": user, "users": users, "error": str(exc),
        })
    log_action(db, user, "user.desactiver", "user", target.id,
               {"username": target.username})
    db.commit()
    return RedirectResponse(url="/admin/comptes", status_code=303)


@router.post("/admin/comptes/{user_id}/reactiver")
async def comptes_reactiver(request: Request, user_id: int,
                            db: Session = Depends(get_db),
                            user: User = Depends(require_roles("admin")),
                            _: None = Depends(verify_csrf_token)):
    """Réactive un compte désactivé : il peut se reconnecter."""
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(url="/admin/comptes", status_code=303)
    comptes_service.set_active(db, user, target, True)
    log_action(db, user, "user.reactiver", "user", target.id,
               {"username": target.username})
    db.commit()
    return RedirectResponse(url="/admin/comptes", status_code=303)


@router.post("/admin/comptes/{user_id}/reinitialiser")
async def comptes_reinitialiser(request: Request, user_id: int,
                                db: Session = Depends(get_db),
                                user: User = Depends(require_roles("admin")),
                                _: None = Depends(verify_csrf_token)):
    """Nouveau mot de passe temporaire, donné en personne par
    l'administrateur : l'utilisateur devra le changer à sa prochaine
    connexion. Aucun e-mail n'est envoyé : l'application marche sans
    internet.
    """
    target = db.get(User, user_id)
    if not target:
        return RedirectResponse(url="/admin/comptes", status_code=303)
    form_data = await request.form()
    try:
        comptes_service.reset_password(
            db, user, target, str(form_data.get("password", "")))
    except ValueError as exc:
        users = db.query(User).order_by(User.username).all()
        return render(request, db, "comptes.html", {
            "user": user, "users": users, "error": str(exc),
        })
    log_action(db, user, "user.password_reset", "user", target.id,
               {"username": target.username})
    db.commit()
    return RedirectResponse(url="/admin/comptes", status_code=303)


@router.post("/admin/praticiens")
async def admin_create_practitioner(request: Request, db: Session = Depends(get_db),
                                    user: User = Depends(require_roles("admin")),
                                    _: None = Depends(verify_csrf_token)):
    """Lie un compte medecin à un praticien (spécialité, numéro d'ordre)."""
    form_data = await request.form()
    user_id = int(form_data.get("user_id"))
    if db.query(Practitioner).filter(Practitioner.user_id == user_id).first():
        return RedirectResponse(url="/admin", status_code=303)
    practitioner = Practitioner(
        user_id=user_id,
        speciality=str(form_data.get("speciality", "")).strip(),
        order_number=str(form_data.get("order_number", "")).strip() or None,
        created_by=user.id,
    )
    db.add(practitioner)
    db.flush()
    log_action(db, user, "practitioner.create", "practitioner",
               practitioner.id,
               {"user_id": user_id,
                "specialite": practitioner.speciality})
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/parametres")
async def admin_save_settings(request: Request, db: Session = Depends(get_db),
                              user: User = Depends(require_roles("admin")),
                              _: None = Depends(verify_csrf_token)):
    """Enregistre les paramètres (nom de la clinique, couleurs du thème).

    Les couleurs doivent être hexadécimales (#RRGGBB) : toute autre valeur
    est ignorée (protection contre l'injection CSS).
    """
    form_data = await request.form()
    cles_modifiees = []
    for key in THEME_DEFAULTS:
        value = str(form_data.get(key, "")).strip()
        if not value:
            continue
        if key in COLOR_KEYS and not HEX_COLOR.match(value):
            continue
        setting = db.query(Setting).filter(Setting.key == key).first()
        if setting:
            setting.value = value
        else:
            db.add(Setting(key=key, value=value, created_by=user.id))
        cles_modifiees.append(key)
    if cles_modifiees:
        log_action(db, user, "settings.save", "setting", None,
                   {"cles": ", ".join(cles_modifiees)})
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/logo")
async def admin_upload_logo(request: Request, logo: UploadFile = File(...),
                            db: Session = Depends(get_db),
                            user: User = Depends(require_roles("admin")),
                            _: None = Depends(verify_csrf_token)):
    """Téléverse le logo de la clinique (PNG/JPG, 2 Mo max).

    Le fichier est stocké dans data/ (donc sauvegardé avec l'application)
    et son nom est enregistré en paramètre « clinic_logo » : il s'applique
    ensuite automatiquement à l'en-tête de tous les documents (ordonnance,
    facture, certificats, ticket, dossier). Le contenu est vérifié comme
    une vraie image (PIL) : un fichier piégé ou trop lourd est refusé.
    """
    try:
        filename = (logo.filename or "").strip()
        suffix = Path(filename).suffix.lower()
        if suffix not in LOGO_EXTENSIONS:
            raise ValueError("Le logo doit être un fichier PNG ou JPG.")
        if logo.content_type not in ("image/png", "image/jpeg", "image/jpg"):
            raise ValueError("Le logo doit être une image PNG ou JPG.")
        content = await logo.read()
        if not content or len(content) > LOGO_MAX_BYTES:
            raise ValueError("Le logo doit faire moins de 2 Mo.")
        from PIL import Image

        image = Image.open(io.BytesIO(content))
        image.verify()
        new_name = f"logo{suffix}"
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        old = db.query(Setting).filter(Setting.key == "clinic_logo").first()
        old_name = old.value if old else None
        if old_name and old_name != new_name:
            old_path = clinic_logo_path(old_name)
            if old_path is not None:
                old_path.unlink(missing_ok=True)
        target = config.DATA_DIR / new_name
        target.write_bytes(content)
        if old:
            old.value = new_name
        else:
            db.add(Setting(key="clinic_logo", value=new_name, created_by=user.id))
        log_action(db, user, "logo.upload", "setting", None,
                   {"fichier": new_name})
        db.commit()
    except (ValueError, OSError):
        pass
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/logo")
def clinic_logo(request: Request, db: Session = Depends(get_db),
                user: User = Depends(login_required_redirect)):
    """Sert le logo de la clinique (pour l'en-tête des pages)."""
    setting = db.query(Setting).filter(Setting.key == "clinic_logo").first()
    path = clinic_logo_path(setting.value if setting else None)
    if path is None:
        return PlainTextResponse("Aucun logo configuré.", status_code=404)
    media_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return FileResponse(path, media_type=media_type, filename=path.name)


@router.post("/admin/sauvegarder")
def admin_backup(request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_roles("admin")),
                 _: None = Depends(verify_csrf_token)):
    """Bouton « Sauvegarder maintenant » : dossier daté dans ./backups/."""
    chemin = backup_service.do_backup()
    log_action(db, user, "backup.create", "backup", None,
               {"fichier": chemin.name})
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/sauvegarde-usb")
async def admin_backup_usb(request: Request, db: Session = Depends(get_db),
                           user: User = Depends(require_roles("admin")),
                           _: None = Depends(verify_csrf_token)):
    """Bouton « Copier sur la clé USB » : copie la sauvegarde vers le dossier choisi.

    Le dossier doit exister (ex : E:\\ sous Windows, /media/usb sous Linux).
    """
    form_data = await request.form()
    destination = str(form_data.get("destination", "")).strip()
    try:
        backup_service.copy_to_usb(destination)
        log_action(db, user, "backup.usb", "backup", None,
                   {"destination": destination})
        db.commit()
    except (ValueError, OSError):
        pass
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/sauvegarde-auto")
async def admin_save_auto_backup(request: Request,
                                 db: Session = Depends(get_db),
                                 user: User = Depends(require_roles("admin")),
                                 _: None = Depends(verify_csrf_token)):
    """Active/désactive la sauvegarde automatique et le dossier clé USB.

    Le dossier de la clé USB doit être un chemin absolu ; il peut ne pas
    exister au moment du réglage (la clé n'est pas forcément branchée).
    """
    form_data = await request.form()
    enabled = "1" if str(form_data.get("auto_backup_enabled", "")) == "1" else "0"
    usb_dir = str(form_data.get("usb_backup_dir", "")).strip()
    if usb_dir:
        if "\x00" in usb_dir:
            usb_dir = ""
        else:
            candidate = Path(usb_dir).expanduser()
            usb_dir = str(candidate) if candidate.is_absolute() else ""
    _save_setting(db, "auto_backup_enabled", enabled, user.id)
    _save_setting(db, "usb_backup_dir", usb_dir, user.id)
    # Miroir dans data/ : si la base est perdue, le dossier de la clé USB
    # reste connu pour la restauration automatique au démarrage.
    try:
        backup_service.write_usb_dir_file(usb_dir)
    except OSError:
        pass
    log_action(db, user, "backup.auto", "setting", None,
               {"active": enabled == "1"})
    db.commit()
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/admin/sauvegardes/{name}/telecharger")
def admin_backup_download(request: Request, name: str,
                          db: Session = Depends(get_db),
                          user: User = Depends(require_roles("admin"))):
    """Télécharge une sauvegarde (dossier zippé à la volée, ou ancien zip).

    À enregistrer sur la clé USB depuis le navigateur.
    """
    if "/" in name or "\\" in name or ".." in name:
        return RedirectResponse(url="/admin", status_code=303)
    backups = {b.name: b for b in backup_service.list_auto_backups()}
    backups.update({b.name: b for b in backup_service.list_backups()})
    path = backups.get(name)
    if not path:
        return RedirectResponse(url="/admin", status_code=303)
    contenu, nom_fichier = backup_service.zip_backup_for_download(path)
    log_action(db, user, "backup.download", "backup", None,
               {"fichier": name})
    db.commit()
    return Response(
        content=contenu, media_type="application/zip",
        headers={"Content-Disposition":
                 f'attachment; filename="{nom_fichier}"'})


@router.post("/admin/sauvegardes/{name}/restaurer")
async def admin_restore_listed(request: Request, name: str,
                               db: Session = Depends(get_db),
                               user: User = Depends(require_roles("admin")),
                               _: None = Depends(verify_csrf_token)):
    """Restaure une sauvegarde listée dans Réglages (automatique ou manuelle).

    Une copie de sécurité de la base actuelle est faite d'abord dans
    ./Sauvegardes/ : une restauration ne fait jamais perdre les données
    actuelles. Redémarrez l'application après la restauration.

    Si le fichier demandé n'existe dans aucun des deux dossiers, la page
    est ré-affichée avec un message d'erreur clair (pas de redirection
    silencieuse : l'administrateur doit savoir que rien n'a été restauré).
    """
    if "/" in name or "\\" in name or ".." in name:
        return RedirectResponse(url="/admin", status_code=303)
    backups = {b.name: b for b in backup_service.list_auto_backups()}
    backups.update({b.name: b for b in backup_service.list_backups()})
    path = backups.get(name)
    if not path:
        return render(request, db, "admin.html", {
            "user": user,
            **_admin_page_context(
                db,
                error=f"Sauvegarde introuvable : « {name} » n'existe ni "
                      "dans les sauvegardes automatiques ni dans les "
                      "sauvegardes manuelles."),
        })
    try:
        # Journalisé AVANT la restauration : le fichier de base est
        # remplacé, la ligne reste dans la copie de sécurité (et la base
        # restaurée garde son propre journal).
        log_action(db, user, "backup.restore", "backup", None,
                   {"fichier": name})
        db.commit()
        backup_service.safety_copy_before_restore()
        backup_service.restore_backup(path)
    except (ValueError, OSError) as exc:
        return render(request, db, "admin.html", {
            "user": user,
            **_admin_page_context(
                db, error=f"Restauration impossible : {exc}"),
        })
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/restaurer")
async def admin_restore(request: Request, archive: UploadFile = File(...),
                        db: Session = Depends(get_db),
                        user: User = Depends(require_roles("admin")),
                        _: None = Depends(verify_csrf_token)):
    """Restaure une sauvegarde depuis une clé USB (fichier zip téléversé).

    L'archive est validée comme restore_backup : un seul fichier .sqlite,
    sans chemin, extrait dans ./backups/. Redémarrez l'application après
    la restauration pour que la base restaurée soit prise en compte.
    """
    try:
        suffix = Path(archive.filename or "").suffix.lower()
        if suffix != ".zip":
            raise ValueError("Le fichier doit être une archive .zip.")
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
            tmp.write(await archive.read())
            tmp_path = Path(tmp.name)
        # Journalisé AVANT la restauration (voir admin_restore_listed).
        log_action(db, user, "backup.restore", "backup", None,
                   {"fichier": archive.filename or ""})
        db.commit()
        # Copie de sécurité de la base actuelle avant de restaurer.
        backup_service.safety_copy_before_restore()
        backup_service.restore_backup(tmp_path)
        tmp_path.unlink(missing_ok=True)
    except (ValueError, OSError):
        pass
    return RedirectResponse(url="/admin", status_code=303)
