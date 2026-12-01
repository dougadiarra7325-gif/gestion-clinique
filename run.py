#!/usr/bin/env python3
"""Point d'entrée de l'exécutable Windows (PyInstaller).

Lance l'application (migrations + compte admin si base vide + serveur)
puis ouvre le navigateur sur http://127.0.0.1:8000.

En développement, on continue d'utiliser `python -m app` (ce fichier ne
sert qu'au .exe).
"""
import threading
import time
import webbrowser

from app.__main__ import main

URL = "http://127.0.0.1:8000"


def _open_browser() -> None:
    """Ouvre le navigateur une fois le serveur démarré."""
    time.sleep(2.5)
    try:
        webbrowser.open(URL)
    except Exception:
        pass


if __name__ == "__main__":
    threading.Thread(target=_open_browser, daemon=True).start()
    main()
