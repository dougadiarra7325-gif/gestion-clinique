"""Tests de régression de la restauration manuelle.

Bug 1 (grave) : la restauration ne restaurait rien — le journal WAL
orphelin rejouait les transactions post-sauvegarde au redémarrage.
Bug 2 : restaurer une sauvegarde manuelle depuis la liste était
silencieusement ignoré ; un fichier inexistant ne montrait aucune erreur.
"""
import shutil
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from conftest import csrf_token

from app.models import User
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


def _wal_engine(target):
    """Moteur SQLite en mode WAL, comme en production."""
    engine = create_engine(
        f"sqlite:///{target}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _set_wal(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


# ------------------------------------------------------- Bug 1 : journal WAL
def test_restore_removes_wal_post_backup_data_is_gone(
        tmp_path, monkeypatch, db_session):
    """Restauration manuelle : les données post-sauvegarde disparaissent.

    La connexion WAL du « serveur » reste ouverte pendant la restauration,
    puis se ferme gracieusement (redémarrage) : sans le correctif, le
    checkpoint de fermeture rejouait le journal orphelin et les données
    post-sauvegarde revenaient.
    """
    fixture_path = _fixture_db_path(db_session)
    _setup_restore(monkeypatch, tmp_path, db_path=fixture_path)
    target = tmp_path / "clinique.db"
    shutil.copyfile(fixture_path, target)
    engine = _wal_engine(target)
    session = sessionmaker(bind=engine)()
    admin = session.query(User).filter(User.username == "admin").first()
    # Sauvegarde manuelle de l'état actuel (1 patiente : Aïcha).
    monkeypatch.setattr(backup_service, "DB_PATH", target)
    dossier = backup_service.do_backup()
    assert dossier.is_dir()
    assert dossier.name.startswith("sauvegarde-")
    # Données post-sauvegarde, dans le journal WAL (connexion ouverte).
    patients_service.create_patient(
        session,
        PatientCreate(first_name="Après", last_name="Test", sex="M"),
        admin)
    session.commit()
    assert Path(str(target) + "-wal").exists()
    # Restauration manuelle, connexion du « serveur » toujours ouverte.
    backup_service.restore_backup(dossier)
    assert not Path(str(target) + "-wal").exists()
    assert not Path(str(target) + "-shm").exists()
    # Redémarrage : fermeture gracieuse puis moteur frais.
    session.close()
    engine.dispose()
    assert _patients_in(target) == ["Aïcha"]


# ------------------------------------------------------- Bug 2 : liste
def test_restore_manual_backup_from_list(tmp_path, monkeypatch,
                                         db_session, auth_client):
    """Restaurer une sauvegarde MANUELLE (dossier daté) depuis la liste."""
    _setup_restore(monkeypatch, tmp_path,
                   db_path=_fixture_db_path(db_session))
    dossier = backup_service.do_backup()
    assert dossier.is_dir()
    assert dossier.name.startswith("sauvegarde-")
    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Test", last_name="Restauration", sex="M"),
        admin)
    db_session.commit()
    response = auth_client.post(
        f"/admin/sauvegardes/{dossier.name}/restaurer",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    conn = sqlite3.connect(_fixture_db_path(db_session))
    count = conn.execute("SELECT COUNT(*) FROM patients").fetchone()[0]
    conn.close()
    assert count == 1


def test_restore_old_zip_still_works(tmp_path, monkeypatch, db_session):
    """Compatibilité : un ancien zip (clinique-*.zip) se restaure toujours."""
    import zipfile

    data_dir, _ = _setup_restore(
        monkeypatch, tmp_path, db_path=_fixture_db_path(db_session))
    # Fabrique un ancien zip : un .sqlite (copie de la base) + rien d'autre.
    fixture = _fixture_db_path(db_session)
    vieux = tmp_path / "backups" / "clinique-20261130-210000.zip"
    vieux.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(vieux, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(fixture, arcname="clinique-20261130-210000.sqlite")
    assert vieux in backup_service.list_backups()
    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Après", last_name="Test", sex="M"),
        admin)
    db_session.commit()
    backup_service.restore_backup(vieux)
    assert _patients_in(fixture) == ["Aïcha"]


def test_restore_missing_backup_shows_error(tmp_path, monkeypatch,
                                            db_session, auth_client):
    """Restaurer un fichier inexistant : message d'erreur clair, rien n'est fait."""
    _setup_restore(monkeypatch, tmp_path,
                   db_path=_fixture_db_path(db_session))
    missing = "sauvegarde-20261201-000000.zip"
    response = auth_client.post(
        f"/admin/sauvegardes/{missing}/restaurer",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 200
    assert "introuvable" in response.text
    assert missing in response.text
    assert backup_service.list_auto_backups() == []
    assert backup_service.list_backups() == []
