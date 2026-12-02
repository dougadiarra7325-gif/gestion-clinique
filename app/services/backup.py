"""Service Sauvegarde : dossier normal daté (plus de zip) — v1.0.5.

Deux types de sauvegardes, toutes deux des DOSSIERS datés :
- manuelle (« Sauvegarder maintenant ») : dossier « sauvegarde-… »
  dans ./backups/ ;
- automatique (à chaque fermeture de l'application) : dossier
  « sauvegarde-… » dans ./Sauvegardes/, plus une copie du même dossier
  sur la clé USB quand elle est branchée.

Contenu d'un dossier de sauvegarde : la base (clinique.db, copie faite
avec l'API de sauvegarde SQLite, sûre pendant que l'application tourne)
et le logo de la clinique quand il existe.

Compatibilité : les anciennes archives .zip restent listées et
restaurables (même validation qu'avant : un seul fichier .sqlite,
pas de Zip Slip). Le téléchargement d'un dossier zippe son contenu à
la volée pour donner un seul fichier à enregistrer.

RIEN N'EST JAMAIS EFFACÉ : aucune rotation, aucune suppression automatique
des anciennes sauvegardes. Le dossier grossit avec le temps, c'est voulu.
"""
import io
import os
import re
import shutil
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from app.config import (
    AUTO_BACKUPS_DIR,
    BACKUPS_DIR,
    DATA_DIR,
    DB_PATH,
    USB_BACKUP_FOLDER,
)

LOGO_NAMES = ("logo.png", "logo.jpg", "logo.jpeg")

# Nom du fichier de base à l'intérieur d'un dossier de sauvegarde.
DB_FILENAME = "clinique.db"


def _unique_path(path: Path) -> Path:
    """Évite d'écraser un dossier ou fichier existant (même minute).

    Ajoute -2, -3… au nom tant que le chemin existe déjà.
    """
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    index = 2
    while True:
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def _create_backup_dossier(dest_dir: Path) -> Path:
    """Crée le dossier de sauvegarde : copie SQLite + logo éventuel.

    Nom : sauvegarde-AAAA-MM-JJ_HH-MM (ex. sauvegarde-2026-12-01_23-45).
    Retourne le chemin du dossier créé.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    folder = _unique_path(dest_dir / f"sauvegarde-{stamp}")
    folder.mkdir(parents=True)

    db_target = folder / DB_FILENAME
    source = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    dest = sqlite3.connect(str(db_target))
    try:
        source.backup(dest)
    finally:
        source.close()
        dest.close()

    for logo_name in LOGO_NAMES:
        logo_path = DATA_DIR / logo_name
        if logo_path.is_file():
            shutil.copy2(logo_path, folder / logo_name)
    return folder


def do_backup() -> Path:
    """Sauvegarde manuelle : dossier daté dans ./backups/.

    Le logo de la clinique (data/logo.png ou logo.jpg) est inclus dans
    le dossier quand il existe, pour être restauré avec l'application.
    Retourne le chemin du dossier créé.
    """
    return _create_backup_dossier(BACKUPS_DIR)


def do_auto_backup() -> Path:
    """Sauvegarde automatique de fermeture : dossier daté dans ./Sauvegardes/.

    Nom : sauvegarde-AAAA-MM-JJ_HH-MM (contenu identique à la
    sauvegarde manuelle : base + logo). Rien n'est jamais effacé ici.
    Retourne le chemin du dossier créé.
    """
    return _create_backup_dossier(AUTO_BACKUPS_DIR)


def backup_size(path: Path) -> int:
    """Taille en octets d'une sauvegarde (dossier : somme des fichiers)."""
    if path.is_dir():
        return sum(
            p.stat().st_size for p in path.rglob("*") if p.is_file()
        )
    return path.stat().st_size


def _is_backup_entry(path: Path, manual: bool = False) -> bool:
    """Une entrée de sauvegarde : dossier « sauvegarde-… » ou ancien zip."""
    if path.is_dir():
        return path.name.startswith("sauvegarde-")
    if path.is_file() and path.suffix.lower() == ".zip":
        return path.name.startswith("sauvegarde-") or (
            manual and path.name.startswith("clinique-")
        )
    return False


def _list_entries(directory: Path, manual: bool = False) -> list[Path]:
    """Sauvegardes d'un dossier (dossiers neufs + anciens zip), récentes d'abord."""
    if not directory.exists():
        return []
    entries = [p for p in directory.iterdir() if _is_backup_entry(p, manual)]
    return sorted(
        entries, key=lambda p: (p.stat().st_mtime, p.name), reverse=True)


def list_backups() -> list[Path]:
    """Liste les sauvegardes manuelles existantes (plus récentes d'abord)."""
    return _list_entries(BACKUPS_DIR, manual=True)


def list_auto_backups() -> list[Path]:
    """Liste les sauvegardes automatiques (plus récentes d'abord)."""
    return _list_entries(AUTO_BACKUPS_DIR, manual=False)


def copy_to_usb(destination: str) -> Path:
    """Copie la sauvegarde la plus récente (ou une nouvelle) vers une clé USB.

    Le dossier de destination doit exister (ex : E:\\ sous Windows,
    /media/usb sous Linux). Une sauvegarde fraîche est créée si aucune
    n'existe. Retourne le chemin de la copie (dossier ou zip).
    """
    dest_dir = Path(destination).expanduser()
    if not dest_dir.is_dir():
        raise ValueError("Le dossier de destination n'existe pas : vérifiez la clé USB.")
    backups = list_backups()
    entry = backups[0] if backups else do_backup()
    return _copy_entry_to(entry, dest_dir)


def _copy_entry_to(entry: Path, dest_dir: Path) -> Path:
    """Copie une sauvegarde (dossier ou zip) dans un dossier de destination."""
    target = dest_dir / entry.name
    if entry.is_dir():
        target = _unique_path(target)
        shutil.copytree(entry, target)
    else:
        target = _unique_path(target)
        shutil.copy2(entry, target)
    return target


def detect_removable_drives() -> list[Path]:
    """Liste les lecteurs amovibles branchés (clés USB).

    Sous Windows : GetDriveTypeW, type DRIVE_REMOVABLE (2). Sous Linux (et
    ailleurs) : aucune détection automatique, la liste est vide — le dossier
    de la clé USB doit alors être indiqué dans Réglages.
    """
    if os.name != "nt":
        return []
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        drives = []
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = f"{letter}:\\"
            try:
                drive_type = kernel32.GetDriveTypeW(root)
            except Exception:
                continue
            if drive_type == 2:  # DRIVE_REMOVABLE
                drives.append(Path(root))
        return drives
    except Exception:
        return []


def copy_backup_to_usb(entry: Path, usb_dir: str | None = None) -> Path | None:
    """Copie une sauvegarde (dossier ou zip) dans le dossier « Sauvegardes Clinique ».

    Si usb_dir est indiqué (Réglages), il est utilisé comme dossier de la
    clé ; sinon le premier lecteur amovible détecté est utilisé. Retourne
    le chemin de la copie, ou None si aucune clé n'est branchée.
    """
    if usb_dir:
        root = Path(usb_dir).expanduser()
        if not root.is_dir():
            raise ValueError("Le dossier de la clé USB n'existe pas (clé absente ?).")
    else:
        drives = detect_removable_drives()
        if not drives:
            return None
        root = drives[0]
    target_dir = root / USB_BACKUP_FOLDER
    target_dir.mkdir(parents=True, exist_ok=True)
    return _copy_entry_to(entry, target_dir)


# Ancien nom (zip) gardé pour compatibilité : la fonction copie désormais
# un dossier ou un zip, selon la sauvegarde.
copy_zip_to_usb = copy_backup_to_usb


def zip_backup_for_download(entry: Path) -> tuple[bytes, str]:
    """Contenu à télécharger pour une sauvegarde.

    Un dossier est zippé à la volée (clinique.db + logo) ; un ancien zip
    est renvoyé tel quel. Retourne (contenu, nom du fichier à télécharger).
    """
    if entry.is_dir():
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for child in sorted(entry.iterdir()):
                if child.is_file():
                    zf.write(child, arcname=child.name)
        return buffer.getvalue(), f"{entry.name}.zip"
    return entry.read_bytes(), entry.name


def _remove_wal_files() -> None:
    """Supprime le journal WAL (-wal / -shm) de la base actuelle.

    Sans ceci, un journal orphelin de l'ancienne base est rejoué par
    SQLite au redémarrage et ramène les transactions post-sauvegarde
    par-dessus le fichier restauré : la restauration ne restaure rien.
    """
    for suffix in ("-wal", "-shm"):
        Path(str(DB_PATH) + suffix).unlink(missing_ok=True)


def _checkpoint_db() -> None:
    """Vide le journal WAL dans le fichier de base (s'il existe).

    Supprimer les fichiers -wal/-shm ne suffit pas à elle seule : une
    connexion encore ouverte sur l'ancienne base rejouerait le journal
    dans la base restaurée à sa fermeture (checkpoint de fermeture).
    On vide donc le journal AVANT de remplacer le fichier : il est
    alors vide, rien ne peut revenir. Ne lève jamais d'exception : si
    le checkpoint échoue (base absente, verrouillée…), la suppression
    du journal reste le filet de sécurité.
    """
    if not Path(DB_PATH).is_file():
        return
    try:
        conn = sqlite3.connect(str(DB_PATH), timeout=5.0)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    except sqlite3.Error:
        pass


def _restore_backup_dossier(folder: Path) -> None:
    """Restaure un dossier de sauvegarde : copie clinique.db (+ logo).

    Le dossier doit contenir clinique.db (et éventuellement le logo).
    Aucun autre fichier n'est lu : un dossier piégé ne peut pas écrire
    ailleurs sur le disque.
    """
    db_file = folder / DB_FILENAME
    if not db_file.is_file():
        raise ValueError(
            "Dossier de sauvegarde invalide (clinique.db introuvable).")
    # Vérifie que c'est bien une base SQLite lisible avant de remplacer.
    probe = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
    try:
        row = probe.execute("PRAGMA integrity_check").fetchone()
        if not row or row[0] != "ok":
            raise ValueError("Base de sauvegarde illisible (intégrité en échec).")
    finally:
        probe.close()
    _checkpoint_db()
    _remove_wal_files()
    shutil.copyfile(db_file, DB_PATH)
    _remove_wal_files()
    for logo_name in LOGO_NAMES:
        logo_file = folder / logo_name
        if logo_file.is_file():
            shutil.copy2(logo_file, DATA_DIR / logo_name)


def _restore_backup_zip(zip_path: Path) -> None:
    """Restaure une ancienne archive .zip (compatibilité).

    Durcissement : l'archive doit contenir exactement un fichier .sqlite,
    sans chemin, extrait dans ./backups/ (vérification du chemin résolu).
    Un logo (logo.png / logo.jpg / logo.jpeg) peut aussi être présent : il
    est restauré dans data/. Sans ces contrôles, une archive piégée pouvait
    écrire un fichier n'importe où sur le disque (Zip Slip).
    """
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        sqlite_names = [n for n in names if n.endswith(".sqlite")]
        logo_names = [n for n in names if n in LOGO_NAMES]
        if len(sqlite_names) != 1 or len(names) != len(sqlite_names) + len(logo_names):
            raise ValueError("Archive de sauvegarde invalide (un seul fichier .sqlite attendu, plus éventuellement le logo).")
        name = sqlite_names[0]
        if "/" in name or "\\" in name or name.startswith(".") or ".." in name:
            raise ValueError("Nom de fichier invalide dans l'archive de sauvegarde.")
        target = (BACKUPS_DIR / name).resolve()
        if target.parent != BACKUPS_DIR.resolve():
            raise ValueError("Chemin de restauration hors du dossier de sauvegardes.")
        zf.extract(name, BACKUPS_DIR)
        extracted = target
        for logo_name in logo_names:
            logo_target = (DATA_DIR / logo_name).resolve()
            if logo_target.parent != DATA_DIR.resolve():
                raise ValueError("Chemin de restauration hors du dossier de données.")
            zf.extract(logo_name, DATA_DIR)
    _checkpoint_db()
    _remove_wal_files()
    shutil.copyfile(extracted, DB_PATH)
    _remove_wal_files()
    extracted.unlink(missing_ok=True)


def restore_backup(entry: Path) -> None:
    """Restaure une sauvegarde : dossier daté ou ancien zip.

    Journal WAL : avant de remplacer le fichier, le journal est vidé
    dans la base (checkpoint) puis ses fichiers sont supprimés, et ils
    le sont à nouveau après la copie — sinon un journal orphelin
    rejouerait les transactions post-sauvegarde au redémarrage.
    """
    if entry.is_dir():
        _restore_backup_dossier(entry)
    elif entry.is_file() and entry.suffix.lower() == ".zip":
        _restore_backup_zip(entry)
    else:
        raise ValueError("Sauvegarde invalide (dossier daté ou archive .zip attendu).")


# ------------------------------------------- Restauration automatique (démarrage)
# À chaque fermeture, un dossier de sauvegarde daté va dans ./Sauvegardes/
# (et sur la clé USB). Au démarrage, si la base est absente ou illisible, la
# dernière sauvegarde est restaurée toute seule — sans choisir de fichier.
# Une base existante et lisible n'est JAMAIS écrasée, même si elle est vide.

SETTING_LAST_RESTORE_AT = "last_auto_restore_at"    # ISO de la restauration
SETTING_LAST_RESTORE_FILE = "last_auto_restore_file"  # nom du dossier/zip restauré


def read_usb_dir_file() -> str:
    """Dossier de la clé USB (miroir du réglage), ou "" si aucun.

    Le miroir est un petit fichier dans data/ : quand la base est absente
    ou illisible, les réglages sont perdus avec elle — ce fichier permet
    quand même de retrouver la clé USB pour la restauration automatique.
    """
    try:
        return (DATA_DIR / "usb_backup_dir.txt").read_text(
            encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def write_usb_dir_file(value: str) -> None:
    """Met à jour le miroir du dossier de la clé USB ("" = le supprimer)."""
    value = (value or "").strip()
    target = DATA_DIR / "usb_backup_dir.txt"
    if not value:
        target.unlink(missing_ok=True)
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    target.write_text(value, encoding="utf-8")


def db_is_readable() -> bool:
    """La base existe, s'ouvre en lecture et contient au moins une table.

    Absente, non-SQLite, corrompue (integrity_check en échec) ou vide
    (0 table, comme un fichier de 0 octet) : illisible, la restauration
    automatique peut alors se déclencher. Lecture seule : ne crée jamais
    le fichier et ne touche pas à la base.
    """
    if not DB_PATH.is_file():
        return False
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            if not row or row[0] != "ok":
                return False
            count = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
            ).fetchone()[0]
            return count > 0
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def find_latest_auto_backup(usb_dir: str | None = None) -> tuple[Path, str] | None:
    """Dernière sauvegarde automatique : dossier local, sinon clé USB.

    D'abord ./Sauvegardes/ (la plus récente, dossier ou ancien zip).
    Sinon, la clé USB : dossier configuré (paramètre, puis fichier miroir
    dans data/) ou lecteurs amovibles détectés, dans le dossier
    « Sauvegardes Clinique ».
    Retourne (chemin, « locale » | « usb ») ou None.
    """
    local = list_auto_backups()
    if local:
        return local[0], "locale"
    roots: list[Path] = []
    if usb_dir:
        roots.append(Path(usb_dir).expanduser())
    else:
        mirror = read_usb_dir_file()
        if mirror:
            roots.append(Path(mirror))
    for drive in detect_removable_drives():
        if drive not in roots:
            roots.append(drive)
    for root in roots:
        folder = root / USB_BACKUP_FOLDER
        if not folder.is_dir():
            continue
        entries = _list_entries(folder, manual=False)
        if entries:
            return entries[0], "usb"
    return None


def maybe_auto_restore(usb_dir: str | None = None) -> dict:
    """Restauration automatique au démarrage si la base est absente ou illisible.

    - Base existante et lisible : ne rien faire (jamais écraser les données,
      même si la base est vide).
    - Base absente ou illisible : restaurer la sauvegarde automatique la
      plus récente (dossier ./Sauvegardes/, sinon clé USB). Le dossier est
      validé comme pour la restauration manuelle ; les anciens zip restent
      restaurables.
    - Aucune sauvegarde : rien à restaurer, démarrage normal, vide.
    Ne lève jamais d'exception : un échec ne doit pas empêcher le démarrage.
    """
    if db_is_readable():
        return {"restored": False, "zip": None, "dossier": None,
                "source": None, "reason": "base_ok"}
    found = find_latest_auto_backup(usb_dir=usb_dir)
    if found is None:
        return {"restored": False, "zip": None, "dossier": None,
                "source": None, "reason": "aucune_sauvegarde"}
    entry, source = found
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        # Un journal WAL orphelin de l'ancienne base corrompue ne doit pas
        # survivre à la restauration.
        for suffix in ("-wal", "-shm"):
            Path(str(DB_PATH) + suffix).unlink(missing_ok=True)
        restore_backup(entry)
    except Exception:
        return {"restored": False, "zip": entry.name, "dossier": entry.name,
                "source": source, "reason": "restauration_echouee"}
    return {"restored": True, "zip": entry.name, "dossier": entry.name,
            "source": source, "reason": "ok"}


def record_auto_restore(result: dict, db=None) -> None:
    """Journalise la restauration automatique et enregistre l'avis à afficher.

    Une ligne dans le journal d'activité (action « backup.auto_restore »,
    sans utilisateur : c'est le système) et deux réglages
    (last_auto_restore_at / last_auto_restore_file) pour que le tableau
    de bord affiche le message. Ne lève jamais d'exception.
    """
    own_session = False
    if db is None:
        from app.database import SessionLocal

        db = SessionLocal()
        own_session = True
    try:
        from app.audit import log_action

        log_action(db, None, "backup.auto_restore", "backup", None,
                   {"fichier": result.get("dossier") or result.get("zip") or "",
                    "source": result.get("source") or ""})
        _set_setting(db, SETTING_LAST_RESTORE_AT,
                     datetime.now().isoformat(timespec="seconds"))
        _set_setting(db, SETTING_LAST_RESTORE_FILE,
                     result.get("dossier") or result.get("zip") or "")
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        if own_session:
            db.close()


def run_startup_auto_restore(db=None) -> dict:
    """Vérifie la base au démarrage et restaure si besoin, puis journalise.

    Appelée au démarrage de l'application (avant les migrations dans
    `python -m app`, et dans le lifespan FastAPI). Ne lève jamais
    d'exception.
    """
    result = maybe_auto_restore()
    if result["restored"]:
        record_auto_restore(result, db=db)
    return result


def _format_backup_date(filename: str, fallback_iso: str) -> str:
    """Date lisible d'une sauvegarde : « 01/12/2026 à 08:15 ».

    Lue dans le nom du dossier (sauvegarde-AAAA-MM-JJ_HH-MM) ou de
    l'ancien zip (sauvegarde-AAAAMMJJ-HHMMSS), sinon dans l'horodatage
    ISO enregistré au moment de la restauration.
    """
    match = re.match(
        r"(?:sauvegarde|clinique)-(\\d{4})-(\\d{2})-(\\d{2})_(\\d{2})-(\\d{2})",
        filename)
    if match:
        year, month, day, hour, minute = match.groups()
        return f"{day}/{month}/{year} à {hour}:{minute}"
    match = re.match(
        r"(?:sauvegarde|clinique)-(\\d{4})(\\d{2})(\\d{2})-(\\d{2})(\\d{2})(\\d{2})",
        filename)
    if match:
        year, month, day, hour, minute, _second = match.groups()
        return f"{day}/{month}/{year} à {hour}:{minute}"
    try:
        parsed = datetime.fromisoformat(fallback_iso)
        return parsed.strftime("%d/%m/%Y à %H:%M")
    except ValueError:
        return fallback_iso


def get_auto_restore_notice(db) -> dict | None:
    """Avis de restauration automatique à afficher sur le tableau de bord.

    Retourne {"date": "01/12/2026 à 08:15", "fichier": "sauvegarde-…"} ou
    None quand aucune restauration automatique n'a eu lieu (ou avis fermé).
    """
    at = _get_setting(db, SETTING_LAST_RESTORE_AT, "")
    filename = _get_setting(db, SETTING_LAST_RESTORE_FILE, "")
    if not at or not filename:
        return None
    return {"date": _format_backup_date(filename, at), "fichier": filename}


def clear_auto_restore_notice(db) -> None:
    """Efface l'avis de restauration automatique (bouton « Fermer »)."""
    _set_setting(db, SETTING_LAST_RESTORE_AT, "")
    _set_setting(db, SETTING_LAST_RESTORE_FILE, "")
    db.flush()


# ------------------------------------------------------------------ Réglages
# Clés de la table Setting pour la sauvegarde automatique.
SETTING_AUTO_ENABLED = "auto_backup_enabled"      # "1" (défaut) ou "0"
SETTING_USB_DIR = "usb_backup_dir"                # "" = détection automatique
SETTING_LAST_AT = "last_auto_backup_at"           # ISO, ex 2026-11-30T21:40:00
SETTING_LAST_FILE = "last_auto_backup_file"       # nom du dossier/zip
SETTING_LAST_USB = "last_auto_backup_usb"         # "ok" / "absente" / "erreur"
SETTING_LAST_USB_PATH = "last_auto_backup_usb_path"


def _get_setting(db, key: str, default: str = "") -> str:
    """Lit un réglage (table Setting), ou la valeur par défaut."""
    from app.models import Setting

    row = db.query(Setting).filter(Setting.key == key).first()
    if row is None or row.value is None:
        return default
    return row.value


def _set_setting(db, key: str, value: str) -> None:
    """Écrit un réglage (créé s'il n'existe pas)."""
    from app.models import Setting

    row = db.query(Setting).filter(Setting.key == key).first()
    if row is not None:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.flush()


def get_auto_backup_status(db) -> dict:
    """Statut de la sauvegarde automatique (pour Réglages)."""
    return {
        "enabled": _get_setting(db, SETTING_AUTO_ENABLED, "1") != "0",
        "usb_dir": _get_setting(db, SETTING_USB_DIR, ""),
        "last_at": _get_setting(db, SETTING_LAST_AT, ""),
        "last_file": _get_setting(db, SETTING_LAST_FILE, ""),
        "last_usb": _get_setting(db, SETTING_LAST_USB, ""),
        "last_usb_path": _get_setting(db, SETTING_LAST_USB_PATH, ""),
    }


def safety_copy_before_restore() -> Path:
    """Copie de sécurité de la base actuelle, avant une restauration.

    Crée un dossier daté dans ./Sauvegardes/ : les données actuelles ne
    sont jamais perdues par une restauration.
    """
    return do_auto_backup()


def run_auto_backup(db=None) -> dict:
    """Sauvegarde automatique de fermeture : dossier + copie USB + statut.

    - dossier daté dans ./Sauvegardes/ (rien n'est jamais effacé) ;
    - copie du même dossier dans « Sauvegardes Clinique » sur la clé USB si
      elle est branchée (dossier choisi dans Réglages, sinon détection
      automatique du lecteur amovible) ;
    - statut enregistré dans les réglages (date, dossier, clé USB).
    Ne lève jamais d'exception : un échec de sauvegarde ne doit pas
    empêcher l'arrêt du serveur.
    """
    own_session = False
    if db is None:
        from app.database import SessionLocal

        db = SessionLocal()
        own_session = True
    try:
        if _get_setting(db, SETTING_AUTO_ENABLED, "1") == "0":
            return {"enabled": False, "zip": None, "dossier": None,
                    "usb": "desactivee", "usb_target": None}
        folder = do_auto_backup()
        usb_status = "absente"
        usb_target = None
        configured = _get_setting(db, SETTING_USB_DIR, "")
        try:
            target = copy_backup_to_usb(folder, usb_dir=configured or None)
            if target is not None:
                usb_status = "ok"
                usb_target = str(target)
        except (ValueError, OSError):
            usb_status = "erreur"
        _set_setting(db, SETTING_LAST_AT,
                     datetime.now().isoformat(timespec="seconds"))
        _set_setting(db, SETTING_LAST_FILE, folder.name)
        _set_setting(db, SETTING_LAST_USB, usb_status)
        _set_setting(db, SETTING_LAST_USB_PATH, usb_target or "")
        db.commit()
        return {"enabled": True, "zip": folder, "dossier": folder,
                "usb": usb_status, "usb_target": usb_target}
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return {"enabled": True, "zip": None, "dossier": None,
                "usb": "erreur", "usb_target": None}
    finally:
        if own_session:
            db.close()
