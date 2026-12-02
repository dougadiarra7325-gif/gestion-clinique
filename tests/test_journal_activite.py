"""Tests Journal d'activité (n°6) : qui a fait quoi et quand.

- Connexion, déconnexion, création de compte, paramètres, sauvegarde
  sont journalisés (lacunes comblées : déconnexion + actions admin).
- Page /admin/journal : tout l'historique, pagination 50/page, filtres
  par utilisateur / action / date ; admin seulement.
- Rien ne s'efface jamais dans ce journal, sauf par la réinitialisation
  explicite de l'administrateur (avec confirmation), elle-même
  journalisée (voir test_journal_reinitialiser.py).
"""
import shutil
import uuid
from datetime import date

from conftest import csrf_token

from app.audit import log_action
from app.models import AuditLog, User
from app.services import backup as backup_service


def _compter(action, db_session):
    return db_session.query(AuditLog).filter(
        AuditLog.action == action).count()


def test_connexion_journalisee(auth_client, db_session):
    """La connexion (faite par la fixture) est dans le journal."""
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == "auth.login",
        AuditLog.user_id == 1).first()
    assert entree is not None
    assert entree.details and "admin" in entree.details


def test_deconnexion_journalisee(auth_client, db_session):
    """Se déconnecter crée une ligne auth.logout."""
    response = auth_client.post(
        "/logout", data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert _compter("auth.logout", db_session) == 1


def test_creation_compte_journalisee(auth_client, db_session):
    """Créer un compte utilisateur est journalisé (user.create)."""
    response = auth_client.post(
        "/admin/utilisateurs",
        data={"csrf_token": csrf_token(auth_client),
              "username": "secretaire", "full_name": "Secrétaire Test",
              "password": "Secret123!", "role": "reception"},
        follow_redirects=False)
    assert response.status_code == 303
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == "user.create").first()
    assert entree is not None
    assert "secretaire" in (entree.details or "")


def test_modification_parametres_journalisee(auth_client, db_session):
    """Modifier les paramètres est journalisé (settings.save)."""
    response = auth_client.post(
        "/admin/parametres",
        data={"csrf_token": csrf_token(auth_client),
              "theme_primary": "#123456"},
        follow_redirects=False)
    assert response.status_code == 303
    assert _compter("settings.save", db_session) == 1


def test_sauvegarde_manuelle_journalisee(auth_client, db_session):
    """Le bouton « Sauvegarder maintenant » est journalisé (backup.create)."""
    avant = set(p.name for p in backup_service.BACKUPS_DIR.glob("sauvegarde-*")) \
        if backup_service.BACKUPS_DIR.exists() else set()
    try:
        response = auth_client.post(
            "/admin/sauvegarder",
            data={"csrf_token": csrf_token(auth_client)},
            follow_redirects=False)
        assert response.status_code == 303
        assert _compter("backup.create", db_session) == 1
    finally:
        # Nettoyage : la sauvegarde de test ne reste pas dans le projet.
        if backup_service.BACKUPS_DIR.exists():
            for chemin in backup_service.BACKUPS_DIR.glob("sauvegarde-*"):
                if chemin.name not in avant:
                    if chemin.is_dir():
                        shutil.rmtree(chemin, ignore_errors=True)
                    else:
                        chemin.unlink(missing_ok=True)


def test_journal_page_admin(auth_client, db_session):
    """La page du journal affiche l'historique avec des libellés clairs."""
    auth_client.get("/patients/1")
    response = auth_client.get("/admin/journal")
    assert response.status_code == 200
    assert "Journal d'activité" in response.text
    assert "Connexion" in response.text
    assert "Lecture du dossier patient" in response.text
    assert "Réinitialiser le journal" in response.text


def test_journal_page_refusee_aux_non_admin(client, db_session):
    """Un médecin ne peut pas voir le journal (redirigé, pas d'accès)."""
    response = client.post(
        "/login", data={"username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    response = client.get("/admin/journal", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"


def test_journal_filtres(auth_client, db_session):
    """Filtres par utilisateur, par action et par date."""
    medecin = db_session.query(User).filter(
        User.username == "dr.test").first()
    log_action(db_session, medecin, "patient.read", "patient", 1, {})
    db_session.commit()
    response = auth_client.get("/admin/journal",
                               params={"utilisateur": medecin.id})
    assert response.status_code == 200
    assert "Dr Test" in response.text
    response = auth_client.get("/admin/journal",
                               params={"action": "auth.login"})
    assert response.status_code == 200
    assert "Connexion" in response.text
    # « Lecture du dossier patient » ne reste que dans le menu du filtre,
    # pas dans le tableau des entrées.
    assert response.text.count("Lecture du dossier patient") == 1
    response = auth_client.get(
        "/admin/journal", params={"date": date.today().isoformat()})
    assert response.status_code == 200
    assert "Connexion" in response.text
    response = auth_client.get("/admin/journal",
                               params={"date": "2000-01-01"})
    assert response.status_code == 200
    assert "Aucune entrée" in response.text


def test_journal_pagination(auth_client, db_session):
    """50 lignes par page : la 51e entrée est sur la page 2."""
    admin = db_session.query(User).filter(User.username == "admin").first()
    for i in range(55):
        log_action(db_session, admin, "patient.read", "patient", 1,
                   {"numero": i})
    db_session.commit()
    page1 = auth_client.get("/admin/journal", params={"page": 1})
    assert page1.status_code == 200
    assert "Page 1 / 2" in page1.text
    assert page1.text.count("<tr><td>") == 50
    page2 = auth_client.get("/admin/journal", params={"page": 2})
    assert page2.status_code == 200
    assert "Page 2 / 2" in page2.text
    assert "Connexion" in page2.text


def test_journal_lignes_persistent_sauf_reinitialisation(auth_client, db_session):
    """Les lignes restent après d'autres opérations ; seul le bouton
    « Réinitialiser le journal » (admin, avec confirmation) peut vider
    le journal (voir test_journal_reinitialiser.py)."""
    log_action(db_session, None, "auth.login_failed", "user", None, {})
    db_session.commit()
    avant = _compter("auth.login_failed", db_session)
    auth_client.get("/patients/1")
    auth_client.get("/recherche", params={"q": "Aïcha"})
    assert _compter("auth.login_failed", db_session) == avant
    response = auth_client.get("/admin/journal")
    assert response.status_code == 200
    assert "Réinitialiser le journal" in response.text
