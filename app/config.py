"""Configuration de l'application (chemins, sécurité, JWT)."""
import os
import secrets
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    # Exécutable PyInstaller (.exe) : le code est empaqueté (dossier
    # temporaire _MEIPASS en onefile, dossier _internal en onedir) mais les
    # DONNÉES restent toujours à côté de l'exécutable. Sans ça, la base
    # serait créée dans un dossier temporaire effacé à la fermeture — les
    # données de la clinique disparaîtraient. En mode onedir, c'est le
    # dossier qui contient GestionClinique.exe ; une mise à jour remplace
    # le programme sans jamais toucher à ce dossier (data/, backups/,
    # Sauvegardes/).
    BASE_DIR = Path(sys.executable).resolve().parent
    # Ressources empaquetées (alembic.ini, fichiers statiques) : dans
    # _MEIPASS, pas forcément à côté de l'exécutable.
    ASSETS_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    ASSETS_DIR = BASE_DIR
DATA_DIR = BASE_DIR / "data"
DOCUMENTS_DIR = DATA_DIR / "documents"
BACKUPS_DIR = BASE_DIR / "backups"
# Sauvegardes automatiques (à chaque fermeture de l'application) : dossier
# « Sauvegardes » à côté du programme. Rien n'y est jamais effacé.
AUTO_BACKUPS_DIR = BASE_DIR / "Sauvegardes"
# Nom du dossier créé sur la clé USB pour les copies automatiques.
USB_BACKUP_FOLDER = "Sauvegardes Clinique"
DB_PATH = DATA_DIR / "clinique.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Clé secrète JWT : variable d'environnement en priorité, sinon un secret
# fort généré une seule fois et conservé dans data/.jwt_secret (permissions
# 0600, jamais versionné). Il n'y a PLUS de valeur par défaut codée en dur :
# avec un secret connu de tous, n'importe qui pouvait forger un JWT admin.
SECRET_FILE = DATA_DIR / ".jwt_secret"


def _load_secret_key() -> str:
    """Charge ou génère la clé secrète JWT (forte, persistante, privée)."""
    env_key = os.environ.get("CLINIQUE_SECRET_KEY")
    if env_key:
        return env_key
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    secret = secrets.token_hex(32)
    SECRET_FILE.write_text(secret, encoding="utf-8")
    try:
        os.chmod(SECRET_FILE, 0o600)
    except OSError:
        pass
    return secret


SECRET_KEY = _load_secret_key()
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 8

MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

ROLES = ("admin", "medecin", "infirmier", "reception", "caissier")

# Identité visuelle (modifiable dans Admin > Paramètres )
THEME_DEFAULTS = {
    "theme_primary": "#087F8C",    # bleu médical
    "theme_secondary": "#0D9488",  # vert santé
    "theme_background": "#F8FAFC", # fond clair
    "theme_card": "#FFFFFF",
    "theme_text": "#1E293B",
    "theme_border": "#E2E8F0",
    "clinic_name": "Clinique",
    "clinic_phone": "",
    "clinic_address": "",
    "clinic_city": "Bamako",
}
