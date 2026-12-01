"""Lancement local : `python -m app` — migrations, sauvegarde auto, serveur.

- Applique les migrations Alembic (alembic upgrade head).
- Démarre une sauvegarde automatique quotidienne (02:00, thread local).
- Lance Uvicorn sur http://127.0.0.1:8000
"""
import os
import threading
import time
from datetime import datetime

import uvicorn
from alembic import command
from alembic.config import Config

from app.config import ASSETS_DIR


def _run_migrations() -> None:
    """Applique les migrations Alembic (crée la base si elle n'existe pas)."""
    cfg = Config(str(ASSETS_DIR / "alembic.ini"))
    # Chemin absolu : Alembic résout « script_location » par rapport au
    # répertoire courant, pas par rapport au fichier .ini. Sans ça,
    # l'exécutable ne trouverait les migrations que si on le lance depuis
    # son propre dossier.
    cfg.set_main_option("script_location", str(ASSETS_DIR / "alembic"))
    command.upgrade(cfg, "head")


def _daily_backup_loop() -> None:
    """Tâche locale : une sauvegarde par jour à 02:00 (thread démon)."""
    from app.services.backup import do_backup

    last_day = None
    while True:
        now = datetime.now()
        if now.hour == 2 and now.day != last_day:
            try:
                do_backup()
                last_day = now.day
            except Exception:
                pass
        time.sleep(60)


def _ensure_admin() -> None:
    """Crée le compte admin par défaut si aucun compte admin n'existe.

    Une installation neuve démarre vide : seul le compte admin existe
    (admin / Admin1234!, à changer à la première connexion) — aucun
    patient de test. Sans ça, une base vide n'aurait aucun compte et
    personne ne pourrait se connecter. Si la base vient d'une sauvegarde
    qui contient déjà des comptes, rien n'est créé.
    """
    from app.database import SessionLocal
    from app.models import User
    from app.security import hash_password

    db = SessionLocal()
    try:
        if db.query(User).filter(User.username == "admin").first() is None:
            db.add(User(
                username="admin",
                full_name="Administrateur",
                email="admin@clinique.local",
                hashed_password=hash_password("Admin1234!"),
                role="admin",
                must_change_password=True,
            ))
            db.commit()
    finally:
        db.close()


def prepare() -> None:
    """Prépare l'application SANS lancer le serveur : restauration
    automatique si la base est absente ou illisible, migrations,
    compte admin si base vide, sauvegarde quotidienne (02:00).

    Utilisé par `python -m app` (via main()) et par l'exécutable
    Windows (run.py), qui lance le serveur dans un thread pour pouvoir
    ouvrir la fenêtre native sur le thread principal.
    """
    # Avant les migrations : si la base est absente ou illisible, restaurer
    # la dernière sauvegarde toute seule — sinon Alembic créerait une base
    # vide et les données sauvegardées seraient perdues. La journalisation
    # (journal + avis) se fait après les migrations, quand les tables
    # existent dans la base restaurée.
    restored = None
    if os.environ.get("CLINIQUE_AUTO_BACKUP", "1") != "0":
        try:
            from app.services import backup as backup_service

            restored = backup_service.maybe_auto_restore()
        except Exception:
            restored = None
    _run_migrations()
    _ensure_admin()
    # v1.0.4 : premier lancement, base vide → les données de démo se
    # chargent toutes seules (l'appli s'ouvre AVEC les données dedans,
    # comme la démo). Ne bloque jamais le démarrage en cas d'échec.
    try:
        from app.database import SessionLocal
        from app.models import User
        from app.services import demo_data as demo_data_service

        _db = SessionLocal()
        try:
            _admin = _db.query(User).filter(
                User.username == "admin").first()
            if _admin is not None:
                demo_data_service.charger_auto_si_vide(_db, _admin)
        finally:
            _db.close()
    except Exception:
        pass
    if restored and restored.get("restored"):
        try:
            from app.services import backup as backup_service

            backup_service.record_auto_restore(restored)
        except Exception:
            pass
    thread = threading.Thread(target=_daily_backup_loop, daemon=True)
    thread.start()


def main() -> None:
    """Point d'entrée `python -m app`."""
    prepare()
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
