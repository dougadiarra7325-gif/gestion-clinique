#!/usr/bin/env python3
"""Point d'entrée de l'exécutable Windows (PyInstaller).

Lance le serveur FastAPI/Uvicorn dans un thread en arrière-plan, puis
ouvre l'application dans SA PROPRE fenêtre Windows (pywebview, WebView2
d'Edge — intégré à Windows 10/11). Plus jamais dans le navigateur.

Si la fenêtre native ne peut pas s'ouvrir (pywebview absent, WebView2
manquant sur le poste), on retombe sur le navigateur par défaut :
l'application s'ouvre toujours, jamais d'échec au démarrage.

À la fermeture de la fenêtre, le serveur est arrêté proprement pour que
la sauvegarde automatique de fermeture se fasse (lifespan FastAPI).

En développement, on continue d'utiliser `python -m app` (ce fichier ne
sert qu'au .exe).
"""
import os
import sys
import threading
import time
import urllib.request

# Sur Windows, pywebview (WebView2) passe par pythonnet : forcer le
# moteur .NET Framework (« netfx ») AVANT d'importer webview. Sous
# CoreCLR, la référence à System.Windows.Forms échoue dans l'exécutable
# figé (« Could not load file or assembly 'System.Windows.Forms,
# PublicKeyToken=null' »). .NET Framework est présent sur tous les
# Windows, WebView2 l'utilise sans problème.
if sys.platform == "win32":
    os.environ.setdefault("PYTHONNET_RUNTIME", "netfx")

try:
    import webview
except Exception:
    webview = None

import uvicorn

from app.__main__ import prepare

URL = "http://127.0.0.1:8000"
WINDOW_TITLE = "Gestion de Clinique"


def _wait_for_server(timeout: float = 30.0) -> bool:
    """Attend que le serveur réponde sur /login (il démarre en ~2 s)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(URL + "/login", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def _server_already_running() -> bool:
    """Un autre exemplaire tourne-t-il déjà ? (Un seul double-clic = une
    seule fenêtre : sans ce garde, chaque double-clic sur l'icône
    ouvrait une nouvelle fenêtre par-dessus la première, avec des
    fenêtres de console noires derrière.)"""
    try:
        with urllib.request.urlopen(URL + "/login", timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


def _open_in_browser() -> None:
    """Repli : ouvrir l'application dans le navigateur par défaut."""
    import webbrowser

    try:
        webbrowser.open(URL)
    except Exception:
        pass


def _open_native_window() -> bool:
    """Ouvre la fenêtre native. Renvoie True si elle s'est ouverte (et
    refermée normalement), False si la fenêtre n'a pas pu s'ouvrir."""
    if webview is None:
        print("[Gestion de Clinique] pywebview absent — ouverture dans le navigateur.")
        return False
    try:
        webview.create_window(WINDOW_TITLE, URL, width=1280, height=800)
        webview.start(gui="edgechromium")
        return True
    except Exception as exc:
        print(f"[Gestion de Clinique] Fenêtre native indisponible ({exc}) — ouverture dans le navigateur.")
        return False


def main() -> None:
    # Une seule instance à la fois : si le serveur répond déjà, une
    # fenêtre est déjà ouverte — on quitte sans rien faire.
    if _server_already_running():
        return
    prepare()
    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=8000, log_level="info")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        if not _wait_for_server():
            print("[Gestion de Clinique] Le serveur local ne répond pas.")
            _open_in_browser()
            return
        if not _open_native_window():
            _open_in_browser()
            # Repli navigateur : le serveur continue de tourner tant que
            # le processus vit. Sans fenêtre de console (mode fenêtré),
            # on l'arrête depuis le Gestionnaire des tâches
            # (GestionClinique.exe) — voir INSTALLER.md.
            try:
                while thread.is_alive():
                    thread.join(timeout=1)
            except KeyboardInterrupt:
                pass
    finally:
        # Fermeture de la fenêtre (ou Ctrl+C) : arrêter le serveur
        # proprement pour que la sauvegarde de fermeture se fasse.
        server.should_exit = True
        thread.join(timeout=15)


if __name__ == "__main__":
    main()
