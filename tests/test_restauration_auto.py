"""Tests de la restauration automatique au démarrage.

- Base absente ou illisible -> dernière sauvegarde du dossier
  Sauvegardes (ou de la clé USB) restaurée toute seule.
- Base existante et lisible -> rien n'est fait, jamais écrasée.
- Aucune sauvegarde -> démarrage normal, vide.
- Journal d'activité + avis visible sur le tableau de bord.
"""
import os
import re
import shutil
import sqlite3
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from conftest import csrf_token

from app.main import app
from app.models import AuditLog, Setting, User
from app.schemas import PatientCreate
from app.services import backup as backup_service
from app.services import patients as patients_service


def _setup_restore(monkeypatch, tmp_path, db_path=None):
    """Pointe le service de sauvegarde vers des dossiers temporaires."""
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    auto_dir = tmp_path / "Sauvegardes"
    monkeypatch.setattr(backup_service, "DB_PATH",
                        db_path or (tmp_path / "clinique.db"))
    monkeypatch.setattr(backup_service, "DATA_DIR", data_dir)
    monkeypatch.setattr(backup_service, "AUTO_BACKUPS_DIR", auto_dir)
    monkeypatch.setattr(backup_service, "BACKUPS_DIR", tmp_path / "backups")
    return data_dir, auto_dir


def _fixture_db_path(db_session) -> str:
    """Chemin du fichier SQLite de la base de test (fixture)."""
    return str(db_session.get_bind().url.database)


def _patients_in(db_file):
    """Prénoms des patients d'un fichier SQLite."""
    conn = sqlite3.connect(str(db_file))
    try:
        return [row[0] for row in conn.execute(
            "SELECT first_name FROM patients").fetchall()]
    finally:
        conn.close()


# ------------------------------------------------------- 1 base absente
def test_absent_db_restored_from_latest_local_backup(tmp_path, monkeypatch,
                                                     db_session):
    """Base absente : la sauvegarde automatique la plus récente est restaurée."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    zip1 = backup_service.do_auto_backup()
    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Deuxième", last_name="Test", sex="M"),
        admin,
    )
    db_session.commit()
    zip2 = backup_service.do_auto_backup()
    # Dates explicites : zip2 est bien la plus récente.
    now = time.time()
    os.utime(zip1, (now - 100, now - 100))
    os.utime(zip2, (now, now))

    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    assert not target.exists()
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    assert result["source"] == "locale"
    assert result["zip"] == zip2.name
    assert target.exists()
    assert _patients_in(target) == ["Aïcha", "Deuxième"]


def test_missing_db_and_no_backup_starts_empty(tmp_path, monkeypatch):
    """Base absente et aucune sauvegarde : rien n'est fait, démarrage vide."""
    _setup_restore(monkeypatch, tmp_path)
    target = tmp_path / "clinique.db"
    assert not target.exists()
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is False
    assert result["reason"] == "aucune_sauvegarde"
    assert not target.exists()


# ------------------------------------------------------- 2 base corrompue
def test_corrupt_db_restored(tmp_path, monkeypatch, db_session):
    """Base corrompue (fichier illisible) : restaurée depuis la sauvegarde."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    zip_path = backup_service.do_auto_backup()
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    target.write_bytes(b"ceci n'est pas une base SQLite")
    assert backup_service.db_is_readable() is False
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    assert result["zip"] == zip_path.name
    assert backup_service.db_is_readable() is True
    assert _patients_in(target) == ["Aïcha"]


def test_empty_file_db_restored(tmp_path, monkeypatch, db_session):
    """Fichier de base vide (0 octet) : traité comme absent, restauré."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    backup_service.do_auto_backup()
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    target.write_bytes(b"")
    assert backup_service.db_is_readable() is False
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    assert _patients_in(target) == ["Aïcha"]


# ------------------------------------------------------- 3 base lisible
def test_readable_db_never_overwritten(tmp_path, monkeypatch, db_session):
    """Base existante et lisible : aucune restauration, données gardées."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    # Sauvegarde d'une AUTRE base (patient « Autre ») : ne doit pas écraser.
    other = tmp_path / "autre.db"
    conn = sqlite3.connect(str(other))
    conn.execute("CREATE TABLE patients (id INTEGER PRIMARY KEY, "
                 "first_name TEXT, last_name TEXT)")
    conn.execute("INSERT INTO patients VALUES (1, 'Autre', 'Test')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(backup_service, "DB_PATH", other)
    backup_service.do_auto_backup()
    # Cible : copie de la base de test + une patiente ajoutée (via le
    # service : code auto, dates et défauts gérés).
    target = tmp_path / "clinique.db"
    shutil.copyfile(fixture_path, target)
    target_engine = create_engine(
        f"sqlite:///{target}", connect_args={"check_same_thread": False})
    target_session = sessionmaker(bind=target_engine)()
    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        target_session,
        PatientCreate(first_name="Gardée", last_name="Test", sex="F"),
        admin,
    )
    target_session.commit()
    target_session.close()
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    assert backup_service.db_is_readable() is True
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is False
    assert result["reason"] == "base_ok"
    assert _patients_in(target) == ["Aïcha", "Gardée"]


# ------------------------------------------------------- 4 clé USB
def test_usb_backup_used_when_no_local(tmp_path, monkeypatch, db_session):
    """Pas de copie locale : la sauvegarde de la clé USB est restaurée."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    dossier = backup_service.do_auto_backup()
    usb = tmp_path / "usb"
    usb_folder = usb / "Sauvegardes Clinique"
    usb_folder.mkdir(parents=True)
    shutil.copytree(dossier, usb_folder / dossier.name)
    shutil.rmtree(dossier)  # plus aucune copie locale
    monkeypatch.setattr(backup_service, "detect_removable_drives",
                        lambda: [usb])
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    assert result["source"] == "usb"
    assert result["zip"] == dossier.name
    assert _patients_in(target) == ["Aïcha"]


def test_usb_configured_dir_used_via_mirror(tmp_path, monkeypatch, db_session):
    """Dossier clé USB configuré (fichier miroir) : utilisé sans détection."""
    fixture_path = _fixture_db_path(db_session)
    data_dir, _ = _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    dossier = backup_service.do_auto_backup()
    usb = tmp_path / "ma-cle"
    usb_folder = usb / "Sauvegardes Clinique"
    usb_folder.mkdir(parents=True)
    shutil.copytree(dossier, usb_folder / dossier.name)
    shutil.rmtree(dossier)  # plus aucune copie locale
    monkeypatch.setattr(backup_service, "detect_removable_drives",
                        lambda: [])
    backup_service.write_usb_dir_file(str(usb))
    assert backup_service.read_usb_dir_file() == str(usb)
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    assert result["source"] == "usb"
    assert _patients_in(target) == ["Aïcha"]


def test_usb_dir_mirror_saved_from_settings(tmp_path, monkeypatch,
                                            db_session, auth_client):
    """Réglages : le dossier clé USB est aussi écrit dans le fichier miroir."""
    data_dir, _ = _setup_restore(monkeypatch, tmp_path)
    mirror = data_dir / "usb_backup_dir.txt"
    response = auth_client.post(
        "/admin/sauvegarde-auto",
        data={"csrf_token": csrf_token(auth_client),
              "auto_backup_enabled": "1",
              "usb_backup_dir": "/tmp/ma-cle"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert mirror.read_text(encoding="utf-8") == "/tmp/ma-cle"
    response = auth_client.post(
        "/admin/sauvegarde-auto",
        data={"csrf_token": csrf_token(auth_client),
              "auto_backup_enabled": "1", "usb_backup_dir": ""},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert not mirror.exists()


# ------------------------------------------------------- 5 archives piégées
def test_invalid_zip_rejected(tmp_path, monkeypatch, db_session):
    """Archive non-zip ou invalide : refusée, base toujours absente."""
    _setup_restore(monkeypatch, tmp_path)
    auto_dir = tmp_path / "Sauvegardes"
    auto_dir.mkdir(exist_ok=True)
    (auto_dir / "sauvegarde-20261201-010000.zip").write_bytes(b"pas un zip")
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is False
    assert result["reason"] == "restauration_echouee"
    assert not target.exists()


def test_zip_with_two_sqlite_rejected(tmp_path, monkeypatch, db_session):
    """Archive avec deux fichiers .sqlite : refusée (validation manuelle)."""
    _setup_restore(monkeypatch, tmp_path)
    auto_dir = tmp_path / "Sauvegardes"
    auto_dir.mkdir(exist_ok=True)
    bad = auto_dir / "sauvegarde-20261201-010000.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("a.sqlite", b"")
        zf.writestr("b.sqlite", b"")
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is False
    assert result["reason"] == "restauration_echouee"
    assert not target.exists()


# ------------------------------------------------------- 6 journal + avis
def test_record_auto_restore_writes_audit_and_notice(tmp_path, monkeypatch,
                                                     db_session):
    """Après restauration : ligne de journal + réglages de l'avis."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    zip_path = backup_service.do_auto_backup()
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    result = backup_service.maybe_auto_restore()
    assert result["restored"] is True
    engine = create_engine(f"sqlite:///{target}",
                           connect_args={"check_same_thread": False})
    session = sessionmaker(bind=engine)()
    backup_service.record_auto_restore(result, db=session)
    audit = session.query(AuditLog).filter(
        AuditLog.action == "backup.auto_restore").first()
    assert audit is not None
    assert audit.user_id is None  # système, pas un utilisateur
    notice = backup_service.get_auto_restore_notice(session)
    assert notice is not None
    assert notice["fichier"] == zip_path.name
    assert re.match(r"\d{2}/\d{2}/\d{4} à \d{2}:\d{2}", notice["date"])
    session.close()


def test_dashboard_shows_restore_notice_and_dismiss(db_session, auth_client):
    """Tableau de bord : avis affiché, puis fermé par le bouton Fermer."""
    db_session.add(Setting(key="last_auto_restore_at",
                           value="2026-12-01T08:15:00"))
    db_session.add(Setting(key="last_auto_restore_file",
                           value="sauvegarde-20261201-081500.zip"))
    db_session.commit()
    response = auth_client.get("/")
    assert response.status_code == 200
    assert "Données restaurées automatiquement" in response.text
    assert "depuis la sauvegarde du 01/12/2026 à 08:15" in response.text
    assert "sauvegarde-20261201-081500.zip" in response.text
    response = auth_client.post(
        "/fermer-avis-restauration",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    response = auth_client.get("/")
    assert "Données restaurées automatiquement" not in response.text


# ------------------------------------------------------- 7 lifespan
def test_lifespan_restores_missing_db(tmp_path, monkeypatch, db_session):
    """Démarrage de l'appli (lifespan) : base absente -> restaurée."""
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    zip_path = backup_service.do_auto_backup()
    target = tmp_path / "clinique.db"
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    assert not target.exists()
    engine = create_engine(f"sqlite:///{target}",
                           connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine)
    monkeypatch.setattr("app.database.SessionLocal", TestingSession)
    monkeypatch.setenv("CLINIQUE_AUTO_BACKUP", "1")
    with TestClient(app):
        assert target.exists()
        assert _patients_in(target) == ["Aïcha"]
        session = TestingSession()
        audit = session.query(AuditLog).filter(
            AuditLog.action == "backup.auto_restore").first()
        assert audit is not None
        notice = backup_service.get_auto_restore_notice(session)
        assert notice is not None
        assert notice["fichier"] == zip_path.name
        session.close()
