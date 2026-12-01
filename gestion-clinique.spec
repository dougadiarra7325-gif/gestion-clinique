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
from PyInstaller.utils.hooks import collect_submodules

# Le spec est exécuté par PyInstaller depuis n'importe quel répertoire :
# ajouter le dossier du spec au path, sinon collect_submodules ne trouve
# pas le paquet applicatif et l'exécutable démarre sans app.main.
import sys

sys.path.insert(0, SPECPATH)

block_cipher = None

a = Analysis(
    ['run.py'],
    pathex=[SPECPATH],
    binaries=[],
    datas=[
        # Templates Jinja2 (65 pages) et CSS.
        ('app/templates', 'app/templates'),
        ('app/static', 'app/static'),
        # Migrations Alembic + configuration (script_location = alembic).
        ('alembic', 'alembic'),
        ('alembic.ini', '.'),
        # Documentation livrée à côté de l'exécutable.
        ('README.md', '.'),
        ('INSTALLER.md', '.'),
    ],
    hiddenimports=(
        # Tout le paquet applicatif (app.main est chargé par uvicorn via
        # une chaîne de caractères, donc invisible pour l'analyse statique,
        # ainsi que alembic/env.py qui est exécuté comme fichier de données).
        collect_submodules('app')
        + collect_submodules('uvicorn')
        + collect_submodules('alembic')
        + collect_submodules('passlib')
        + collect_submodules('jose')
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
    # Fenêtre de console gardée : l'utilisateur voit que le serveur tourne
    # et peut l'arrêter proprement avec Ctrl+C (la sauvegarde de fermeture
    # se fait alors). Ne pas passer en mode fenêtré.
    console=True,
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
