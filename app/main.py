"""Point d'entrée FastAPI : application, routes, fichiers statiques.

Durcissement :
- En-têtes de sécurité sur chaque réponse (nosniff, anti-clicjacking, CSP).
- Contrôle d'origine sur les requêtes qui modifient des données : une
  requête POST/PUT/PATCH/DELETE dont l'en-tête Origin ne correspond pas
  à l'hôte de l'application est refusée (protection CSRF, y compris pour
  la connexion, qui n'a pas encore de jeton CSRF).
"""
import os
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import ASSETS_DIR
from app.routers import (
    actes, admin, aide, appointments, archives, auth, certificats, cloture,
    consentements, consultations, dashboard, forfaits, fournisseurs, gerant,
    hospitalisation, interactions, invoices, laboratoire, liste_attente,
    medecins, modeles, patients, pharmacy, planning, prescriptions, rappels,
    recherche, recurrents, reports, salle_attente, satisfaction, soins,
    suppression,
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Démarrage : restauration automatique si la base est absente ou
    illisible (dernière sauvegarde du dossier Sauvegardes, sinon clé USB).
    Arrêt : sauvegarde automatique.

    Quand le serveur s'arrête (Ctrl+C, SIGINT, SIGTERM, fermeture de la
    fenêtre), une sauvegarde datée est créée dans ./Sauvegardes/ et copiée
    sur la clé USB si elle est branchée. L'arrêt n'est jamais bloqué par
    un échec de sauvegarde. Désactivable pour les tests avec la variable
    d'environnement CLINIQUE_AUTO_BACKUP=0.
    """
    if os.environ.get("CLINIQUE_AUTO_BACKUP", "1") != "0":
        try:
            from app.services import backup as backup_service

            backup_service.run_startup_auto_restore()
        except Exception:
            pass
    yield
    if os.environ.get("CLINIQUE_AUTO_BACKUP", "1") != "0":
        try:
            from app.services import backup as backup_service

            backup_service.run_auto_backup()
        except Exception:
            pass


app = FastAPI(title="Gestion de Clinique", version="1.0.0", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=str(ASSETS_DIR / "app" / "static")), name="static")

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(patients.router)
app.include_router(appointments.router)
app.include_router(planning.router)
app.include_router(consultations.router)
app.include_router(prescriptions.router)
app.include_router(recherche.router)
app.include_router(pharmacy.router)
app.include_router(invoices.router)
app.include_router(reports.router)
app.include_router(admin.router)
app.include_router(actes.router)
app.include_router(hospitalisation.router)
app.include_router(laboratoire.router)
app.include_router(medecins.router)
app.include_router(salle_attente.router)
app.include_router(modeles.router)
app.include_router(recurrents.router)
app.include_router(fournisseurs.router)
app.include_router(gerant.router)
app.include_router(certificats.router)
app.include_router(rappels.router)
app.include_router(cloture.router)
app.include_router(soins.router)
app.include_router(aide.router)
app.include_router(consentements.router)
app.include_router(liste_attente.router)
app.include_router(forfaits.router)
app.include_router(archives.router)
app.include_router(interactions.router)
app.include_router(satisfaction.router)
app.include_router(suppression.router)

# CSP de base. Les scripts/fonctions en ligne restent autorisés
# ('unsafe-inline') car l'interface utilise de petits scripts en ligne :
# la CSP ne remplace donc pas l'échappement Jinja2, elle ajoute une
# seconde barrière (notamment contre le détournement de cadres et le
# chargement de scripts depuis d'autres domaines). Depuis la v1.0.4,
# Tailwind, htmx et la police Sora sont servis en local (/static) :
# l'application marche sans internet et aucun domaine externe n'est
# autorisé ici.
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
    "frame-ancestors 'none'; form-action 'self'; base-uri 'self'"
)

STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    """En-têtes de sécurité + contrôle d'origine sur les écritures."""
    if request.method in STATE_CHANGING_METHODS:
        origin = request.headers.get("origin")
        if origin:
            host = request.headers.get("host", "")
            if urlparse(origin).netloc != host:
                return PlainTextResponse(
                    "Origine non autorisée.", status_code=403
                )
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = CSP
    return response


@app.exception_handler(StarletteHTTPException)
async def _http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Une 401 (non authentifié) redirige vers /login au lieu d'une erreur JSON."""
    if exc.status_code == 401:
        return RedirectResponse(url="/login", status_code=303)
    if exc.status_code == 403:
        # Jeton CSRF invalide ou session expirée : renvoyer vers la
        # connexion AVEC un message clair, au lieu d'un retour silencieux
        # vers « / » qui ramenait sur la page de mot de passe sans
        # explication (l'utilisateur restait bloqué sans savoir pourquoi).
        detail = str(exc.detail or "")
        if detail in ("Jeton CSRF invalide", "Session invalide"):
            return RedirectResponse(url="/login?erreur=session",
                                    status_code=303)
        return RedirectResponse(url="/", status_code=303)
    return PlainTextResponse(
        content=str(exc.detail), status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )
