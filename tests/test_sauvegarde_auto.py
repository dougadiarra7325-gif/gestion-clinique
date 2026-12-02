"""Tests de la sauvegarde automatique (fermeture + clé USB) — v1.0.5.

- Dossier daté dans ./Sauvegardes/ (base clinique.db + logo), rien n'est
  jamais effacé ; les anciens zip restent listés et restaurables.
- Copie sur clé USB quand un lecteur amovible est branché, rien sinon.
- Restauration depuis Réglages (copie de sécurité préalable), rôles, CSRF.
- Interrupteur d'activation et dossier clé USB dans Réglages.
"""
import io
import sqlite3
import zipfile

import pytest
from conftest import csrf_token

from app.models import Setting, User
from app.schemas import PatientCreate
from app.security import hash_password
from app.services import backup as backup_service
from app.services import patients as patients_service


def _fake_db(tmp_path, name="clinique.db"):
    """Petite base SQLite de test (une table, une ligne)."""
    db = tmp_path / name
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE patients (id INTEGER PRIMARY KEY, nom TEXT)")
    conn.execute("INSERT INTO patients VALUES (1, 'Aïcha')")
    conn.commit()
    conn.close()
    return db


def _setup_backup(monkeypatch, tmp_path, db_path=None):
    """Pointe le service de sauvegarde vers des dossiers temporaires."""
    fake_db = db_path or _fake_db(tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    auto_dir = tmp_path / "Sauvegardes"
    monkeypatch.setattr(backup_service, "DB_PATH", fake_db)
    monkeypatch.setattr(backup_service, "DATA_DIR", data_dir)
    monkeypatch.setattr(backup_service, "AUTO_BACKUPS_DIR", auto_dir)
    monkeypatch.setattr(backup_service, "BACKUPS_DIR", tmp_path / "backups")
    return fake_db, data_dir, auto_dir


def _fixture_db_path(db_session) -> str:
    """Chemin du fichier SQLite de la base de test (fixture)."""
    return str(db_session.get_bind().url.database)


def _login(client, username, password):
    response = client.post(
        "/login", data={"username": username, "password": password})
    assert response.status_code == 200
    return client


# ------------------------------------------------------------------ 1 dossier auto
def test_do_auto_backup_creates_dated_folder(tmp_path, monkeypatch):
    """Dossier sauvegarde-AAAA-MM-JJ_HH-MM dans ./Sauvegardes/."""
    _, data_dir, auto_dir = _setup_backup(monkeypatch, tmp_path)
    (data_dir / "logo.png").write_bytes(b"\x89PNG faux logo")
    dossier = backup_service.do_auto_backup()
    assert dossier.is_dir()
    assert dossier.parent == auto_dir
    assert dossier.name.startswith("sauvegarde-")
    assert (dossier / "clinique.db").is_file()
    assert (dossier / "logo.png").is_file()
    # La base dans le dossier est valide, avec les données.
    conn = sqlite3.connect(str(dossier / "clinique.db"))
    rows = conn.execute("SELECT nom FROM patients").fetchall()
    conn.close()
    assert rows == [("Aïcha",)]


def test_old_zip_still_listed(tmp_path, monkeypatch):
    """Un ancien zip reste listé à côté des nouveaux dossiers."""
    import os
    import time

    _, _, auto_dir = _setup_backup(monkeypatch, tmp_path)
    auto_dir.mkdir(parents=True, exist_ok=True)
    vieux = auto_dir / "sauvegarde-20261130-210000.zip"
    vieux.write_bytes(b"PK")
    vieux_mtime = time.time() - 3600
    os.utime(vieux, (vieux_mtime, vieux_mtime))
    dossier = backup_service.do_auto_backup()
    listed = backup_service.list_auto_backups()
    assert [p.name for p in listed] == [dossier.name, vieux.name]


def test_three_backups_all_kept_nothing_deleted(tmp_path, monkeypatch):
    """3 sauvegardes créées (même seconde possible) → 3 fichiers gardés.

    Rien n'est jamais effacé : aucune rotation, aucune suppression.
    """
    _setup_backup(monkeypatch, tmp_path)
    created = [backup_service.do_auto_backup() for _ in range(3)]
    assert len({p.name for p in created}) == 3
    listed = backup_service.list_auto_backups()
    assert len(listed) == 3
    assert all(p.exists() for p in listed)


# ------------------------------------------------------------------ 2 USB
def test_run_auto_backup_without_usb(tmp_path, monkeypatch, db_session):
    """Sans clé branchée : zip créé, statut « absente », pas d'erreur."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    monkeypatch.setattr(backup_service, "detect_removable_drives", lambda: [])
    result = backup_service.run_auto_backup(db=db_session)
    assert result["enabled"] is True
    assert result["zip"] is not None
    assert result["zip"].exists()
    assert result["usb"] == "absente"
    assert result["usb_target"] is None
    status = backup_service.get_auto_backup_status(db_session)
    assert status["last_file"] == result["zip"].name
    assert status["last_usb"] == "absente"
    assert status["last_at"]
    assert status["enabled"] is True


def test_run_auto_backup_with_usb(tmp_path, monkeypatch, db_session):
    """Clé branchée (simulée) : même zip copié dans « Sauvegardes Clinique »."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    usb = tmp_path / "usb"
    usb.mkdir()
    monkeypatch.setattr(
        backup_service, "detect_removable_drives", lambda: [usb])
    result = backup_service.run_auto_backup(db=db_session)
    assert result["usb"] == "ok"
    target = usb / "Sauvegardes Clinique" / result["zip"].name
    assert target.exists()
    assert result["usb_target"] == str(target)
    status = backup_service.get_auto_backup_status(db_session)
    assert status["last_usb"] == "ok"
    assert status["last_usb_path"] == str(target)


def test_run_auto_backup_configured_usb_dir(tmp_path, monkeypatch, db_session):
    """Dossier clé USB choisi dans Réglages : la copie y va."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    usb = tmp_path / "ma-cle"
    usb.mkdir()
    db_session.add(Setting(key="usb_backup_dir", value=str(usb)))
    db_session.commit()
    # Même si une détection existait, le dossier choisi prime.
    monkeypatch.setattr(backup_service, "detect_removable_drives", lambda: [])
    result = backup_service.run_auto_backup(db=db_session)
    assert result["usb"] == "ok"
    assert (usb / "Sauvegardes Clinique" / result["zip"].name).exists()


def test_copy_zip_to_usb_missing_dir_raises(tmp_path, monkeypatch):
    """Dossier clé USB inexistant : erreur claire, pas de copie silencieuse."""
    zip_path = tmp_path / "sauvegarde-20261130-210000.zip"
    zip_path.write_bytes(b"PK")
    with pytest.raises(ValueError):
        backup_service.copy_zip_to_usb(zip_path, usb_dir=str(tmp_path / "absente"))


def test_detect_removable_drives_linux(tmp_path, monkeypatch):
    """Sous Linux : pas de détection automatique (liste vide, sans erreur)."""
    import os

    if os.name != "nt":
        assert backup_service.detect_removable_drives() == []


# ------------------------------------------------------------------ 3 interrupteur
def test_run_auto_backup_disabled(tmp_path, monkeypatch, db_session):
    """Sauvegarde automatique désactivée : rien n'est créé."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    db_session.add(Setting(key="auto_backup_enabled", value="0"))
    db_session.commit()
    result = backup_service.run_auto_backup(db=db_session)
    assert result["enabled"] is False
    assert result["zip"] is None
    assert backup_service.list_auto_backups() == []


# ------------------------------------------------------------------ 4 Réglages
def test_admin_page_shows_auto_backups(tmp_path, monkeypatch,
                                       db_session, auth_client):
    """Page Réglages : section, liste des sauvegardes, chemins affichés."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    zip_path = backup_service.do_auto_backup()
    response = auth_client.get("/admin")
    assert response.status_code == 200
    assert "Sauvegardes automatiques" in response.text
    assert zip_path.name in response.text
    assert "Sauvegardes" in response.text
    assert "clé USB" in response.text
    assert "Restaurer" in response.text


def test_toggle_auto_backup_setting(db_session, auth_client):
    """Interrupteur + dossier clé USB enregistrés dans Réglages."""
    response = auth_client.post(
        "/admin/sauvegarde-auto",
        data={"csrf_token": csrf_token(auth_client),
              "usb_backup_dir": "/tmp/ma-cle"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    db_session.expire_all()
    enabled = db_session.query(Setting).filter(
        Setting.key == "auto_backup_enabled").first()
    assert enabled.value == "0"  # case non cochée = non envoyée
    usb = db_session.query(Setting).filter(
        Setting.key == "usb_backup_dir").first()
    assert usb.value == "/tmp/ma-cle"
    response = auth_client.post(
        "/admin/sauvegarde-auto",
        data={"csrf_token": csrf_token(auth_client),
              "auto_backup_enabled": "1", "usb_backup_dir": ""},
        follow_redirects=False,
    )
    assert response.status_code == 303
    db_session.expire_all()
    enabled = db_session.query(Setting).filter(
        Setting.key == "auto_backup_enabled").first()
    assert enabled.value == "1"
    # Chemin relatif refusé (chemin absolu uniquement).
    auth_client.post(
        "/admin/sauvegarde-auto",
        data={"csrf_token": csrf_token(auth_client),
              "auto_backup_enabled": "1", "usb_backup_dir": "relatif/chemin"},
        follow_redirects=False,
    )
    db_session.expire_all()
    usb = db_session.query(Setting).filter(
        Setting.key == "usb_backup_dir").first()
    assert usb.value == ""


def test_download_auto_backup(tmp_path, monkeypatch,
                              db_session, auth_client):
    """Téléchargement d'une sauvegarde automatique listée (dossier zippé)."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    dossier = backup_service.do_auto_backup()
    response = auth_client.get(
        f"/admin/sauvegardes/{dossier.name}/telecharger")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.content[:2] == b"PK"
    assert zipfile.ZipFile(io.BytesIO(response.content)).namelist() == [
        "clinique.db"]


# ------------------------------------------------------------------ 5 restauration
def test_restore_from_list_makes_safety_copy(tmp_path, monkeypatch,
                                             db_session, auth_client):
    """Restaurer depuis la liste : copie de sécurité d'abord, puis restauration."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    zip_path = backup_service.do_auto_backup()  # base avec 1 patient
    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Test", last_name="Restauration", sex="M"),
        admin,
    )
    db_session.commit()
    before = len(backup_service.list_auto_backups())
    response = auth_client.post(
        f"/admin/sauvegardes/{zip_path.name}/restaurer",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    # Une copie de sécurité de la base actuelle a été créée avant de restaurer.
    assert len(backup_service.list_auto_backups()) == before + 1
    # La base restaurée est celle de la sauvegarde (1 patient, pas 2).
    conn = sqlite3.connect(_fixture_db_path(db_session))
    count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    conn.close()
    assert count == 1


def test_cashier_cannot_restore(tmp_path, monkeypatch,
                                db_session, client):
    """Un caissier ne peut pas restaurer (ni déclencher la copie de sécurité)."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    zip_path = backup_service.do_auto_backup()
    caissier = User(username="caisse", full_name="Caisse",
                    hashed_password=hash_password("Caisse123!"),
                    role="caissier")
    db_session.add(caissier)
    db_session.commit()
    _login(client, "caisse", "Caisse123!")
    response = client.post(
        f"/admin/sauvegardes/{zip_path.name}/restaurer",
        data={"csrf_token": csrf_token(client)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert len(backup_service.list_auto_backups()) == 1  # pas de copie


def test_csrf_on_restore(tmp_path, monkeypatch, db_session, auth_client):
    """POST de restauration sans jeton CSRF : refusé (connexion avec
    message « session expirée »), rien n'est fait."""
    _, _, auto_dir = _setup_backup(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    zip_path = backup_service.do_auto_backup()
    response = auth_client.post(
        f"/admin/sauvegardes/{zip_path.name}/restaurer",
        data={}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?erreur=session"
    assert len(backup_service.list_auto_backups()) == 1  # pas de copie


def test_restore_rejects_traversal_name(tmp_path, monkeypatch,
                                        db_session, auth_client):
    """Nom de sauvegarde piégé (../) : refusé sans rien toucher."""
    _setup_backup(monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    response = auth_client.post(
        "/admin/sauvegardes/../secret/restaurer",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False,
    )
    assert response.status_code in (303, 404)
    assert backup_service.list_auto_backups() == []
