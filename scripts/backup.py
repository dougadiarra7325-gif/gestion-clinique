#!/usr/bin/env python3
"""Sauvegarde manuelle : python scripts/backup.py — crée un zip horodaté dans ./backups/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.backup import do_backup

if __name__ == "__main__":
    path = do_backup()
    print(f"Sauvegarde créée : {path}")
