# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller — Gestion de Clinique (Windows, mode onedir).

Mode onedir (dossier) : le programme vit dans dist/GestionClinique/ et les
données (data/, backups/, Sauvegardes/) sont créées À CÔTÉ de l'exécutable.
Une mise à jour remplace le dossier du programme sans jamais toucher aux
données. Ne JAMAIS passer en onefile : la base serait extraite dans un
dossier temporaire effacé à la fermeture, et les données disparaîtraient.

Build Windows (GitHub Actions) : pyinstaller gestion-clinique.spec
Test de fumée Linux (détection des fichiers manquants uniquement) :
même commande, le binaire produit est un binaire Linux.
"""
from PyInstaller.utils.hooks import collect_all, collect_submodules

# Le spec est exécuté par PyInstaller depuis n'importe quel répertoire :
# ajouter le dossier du spec au path, sinon collect_submodules ne trouve
# pas le paquet applicatif et l'exécutable démarre sans app.main.
import sys

sys.path.insert(0, SPECPATH)

# Fenêtre native Windows (pywebview / WebView2) : les modules de la
# fenêtre sont chargés dynamiquement (importlib) et pythonnet laisse
# clr.__spec__ à None — l'analyse statique ne les trouve pas. Il faut
# tout collecter explicitement (recette documentée pour pywebview :
# --collect-all webview --collect-all pythonnet --hidden-import clr).
# Les hooks fournis par pywebview (webview/__pyinstaller) et pythonnet
# (pythonnet/_pyinstaller/hook-clr.py) collectent en plus les DLL
# (WebView2Loader, Python.Runtime) et les fichiers js/lib.
# pythonnet et clr_loader n'existent que sur Windows (dépendance win32
# de pywebview) : on ne les collecte que là-bas, pour que le test de
# fumée Linux du même spec continue de fonctionner.
_webview_datas, _webview_binaries, _webview_hidden = collect_all("webview")
_extra_datas = list(_webview_datas)
_extra_binaries = list(_webview_binaries)
_extra_hidden = list(_webview_hidden)
if sys.platform == "win32":
    for _pkg in ("pythonnet", "clr_loader"):
        _d, _b, _h = collect_all(_pkg)
        _extra_datas += _d
        _extra_binaries += _b
        _extra_hidden += _h
    _extra_hidden.append("clr")

block_cipher = None

a = Analysis(
    ['run.py'],
    pathex=[SPECPATH],
    binaries=_extra_binaries,
    datas=[
        # Templates Jinja2 (65 pages) et CSS.
        ('app/templates', 'app/templates'),
        ('app/static', 'app/static'),
        # Logo de la démo (app/data/demo-logo.jpg) : le bouton « Charger
        # les données de démo » le copie dans data/ comme logo de la
        # clinique. La base de données n'est PAS empaquetée (data/ est
        # créé par l'application au premier lancement).
        ('app/data', 'app/data'),
        # Migrations Alembic + configuration (script_location = alembic).
        ('alembic', 'alembic'),
        ('alembic.ini', '.'),
        # Documentation livrée à côté de l'exécutable.
        ('README.md', '.'),
        ('INSTALLER.md', '.'),
    ] + _extra_datas,
    hiddenimports=(
        # Tout le paquet applicatif (app.main est chargé par uvicorn via
        # une chaîne de caractères, donc invisible pour l'analyse statique,
        # ainsi que alembic/env.py qui est exécuté comme fichier de données).
        collect_submodules('app')
        + collect_submodules('uvicorn')
        + collect_submodules('alembic')
        + collect_submodules('passlib')
        + collect_submodules('jose')
        + _extra_hidden
    ),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GestionClinique',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # Pas de compression UPX : elle déclenche parfois des faux positifs
    # d'antivirus sur Windows.
    upx=False,
    # Mode fenêtré : AUCUNE fenêtre de console noire derrière l'appli.
    # (v1.0.2 gardait la console : l'utilisateur voyait des fenêtres de
    # terminal noires avec les journaux du serveur. La sauvegarde de
    # fermeture se fait quand même : fermer la fenêtre native arrête le
    # serveur proprement, et le repli navigateur s'arrête depuis le
    # Gestionnaire des tâches — voir INSTALLER.md.)
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='GestionClinique',
)
