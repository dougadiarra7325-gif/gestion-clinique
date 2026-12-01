"""Tests : le logo de la clinique dans l'en-tête de l'appli.

Le logo téléversé dans Réglages s'affiche à gauche du nom de la clinique
dans la barre latérale (template de base : toutes les pages) et sur la
page de connexion. Sans logo, le nom s'affiche en texte seul, jamais
d'image cassée — même si le réglage existe mais que le fichier a disparu.
"""
import app.config as app_config
from app.models import Setting


def _set_logo(monkeypatch, tmp_path, db_session):
    """Crée un faux logo dans un data/ temporaire + réglage clinic_logo."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "logo.png").write_bytes(b"\x89PNG faux logo")
    monkeypatch.setattr(app_config, "DATA_DIR", data_dir)
    db_session.add(Setting(key="clinic_logo", value="logo.png"))
    db_session.commit()


def test_header_shows_logo_when_configured(tmp_path, monkeypatch,
                                           db_session, auth_client):
    """En-tête : image du logo à gauche du nom de la clinique."""
    _set_logo(monkeypatch, tmp_path, db_session)
    response = auth_client.get("/")
    assert response.status_code == 200
    assert '<img src="/logo"' in response.text
    assert "Clinique" in response.text  # le nom reste affiché
    # Le logo est servi (fichier réel).
    logo = auth_client.get("/logo")
    assert logo.status_code == 200


def test_header_no_logo_image_when_absent(db_session, auth_client):
    """Sans logo : pas d'image dans l'en-tête, le nom en texte seul."""
    response = auth_client.get("/")
    assert response.status_code == 200
    assert '<img src="/logo"' not in response.text
    assert "Clinique" in response.text


def test_header_no_logo_when_file_missing(tmp_path, monkeypatch,
                                          db_session, auth_client):
    """Réglage présent mais fichier absent : pas d'image cassée."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(app_config, "DATA_DIR", data_dir)
    db_session.add(Setting(key="clinic_logo", value="logo.png"))
    db_session.commit()
    response = auth_client.get("/")
    assert response.status_code == 200
    assert '<img src="/logo"' not in response.text
    assert "Clinique" in response.text


def test_login_page_shows_logo_when_configured(tmp_path, monkeypatch,
                                               db_session, client):
    """Page de connexion : logo affiché quand il est configuré."""
    _set_logo(monkeypatch, tmp_path, db_session)
    response = client.get("/login")
    assert response.status_code == 200
    assert '<img src="/logo"' in response.text
    assert "Clinique" in response.text


def test_login_page_no_logo_when_absent(db_session, client):
    """Page de connexion sans logo : pas d'image, nom en texte seul."""
    response = client.get("/login")
    assert response.status_code == 200
    assert '<img src="/logo"' not in response.text
