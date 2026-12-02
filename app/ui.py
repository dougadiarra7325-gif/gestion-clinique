"""Rendu HTML : templates Jinja2 + thème (couleurs modifiables en Admin)."""
from datetime import date
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.config import THEME_DEFAULTS
from app.models import Setting
from app.security import COOKIE_NAME, decode_access_token
from app.services.themes import variantes_sombres

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Date française courte, comme dans la démo (« mar. 1 déc. 2026 »).
# Sans dépendance à la locale du système (les locales fr_FR ne sont pas
# toujours installées sur Windows).
_JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
_MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
         "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def today_fr(day: date | None = None) -> str:
    """Date du jour en français court : « mar. 1 déc. 2026 »."""
    day = day or date.today()
    return f"{_JOURS[day.weekday()]} {day.day} {_MOIS[day.month - 1]} {day.year}"


def get_theme(db: Session) -> dict:
    """Lit les couleurs du thème (paramètres) avec les valeurs par défaut.

    Ajoute « clinic_logo » : le nom du fichier logo quand il existe vraiment
    dans data/ (None sinon) — l'en-tête de l'appli l'affiche alors à gauche
    du nom de la clinique, sans jamais produire d'image cassée.
    """
    theme = dict(THEME_DEFAULTS)
    for setting in db.query(Setting).all():
        if setting.key in theme:
            theme[setting.key] = setting.value or theme[setting.key]
    # Variantes sombres : accents éclaircis pour rester lisibles et beaux
    # en mode sombre (calculées côté serveur, voir app/services/themes.py).
    theme.update(variantes_sombres(theme))
    theme["clinic_logo"] = None
    logo_setting = db.query(Setting).filter(
        Setting.key == "clinic_logo").first()
    if logo_setting is not None and logo_setting.value:
        from app.pdf import clinic_logo_path

        if clinic_logo_path(logo_setting.value) is not None:
            theme["clinic_logo"] = logo_setting.value
    return theme


def get_csrf_token(request: Request) -> str:
    """Jeton CSRF de la session courante (claim « csrf » du JWT), ou ''."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return ""
    payload = decode_access_token(token)
    if not payload:
        return ""
    return str(payload.get("csrf", ""))


def render(request: Request, db: Session, name: str, context: dict | None = None):
    """Rend un template avec le thème, l'utilisateur courant et le jeton CSRF."""
    ctx = {
        "request": request,
        "theme": get_theme(db),
        "csrf_token": get_csrf_token(request),
        "today_fr": today_fr(),
    }
    if context:
        ctx.update(context)
    return templates.TemplateResponse(request, name, ctx)


def format_fcfa(amount: int) -> str:
    """Formate un montant en FCFA : 5000 -> '5 000 FCFA'."""
    return f"{amount:,} FCFA".replace(",", " ")


templates.env.filters["fcfa"] = format_fcfa
