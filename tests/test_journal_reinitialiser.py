"""Tests Réinitialisation du journal d'activité.

- Bouton « Réinitialiser le journal » sur /admin/journal (admin seulement).
- Confirmation en deux étapes : la suppression n'a lieu qu'après le POST
  confirmé (avec jeton CSRF) ; sans confirmation ou sans jeton, rien
  n'est effacé.
- Après réinitialisation, une seule ligne survit : la ligne de
  réinitialisation (« Journal réinitialisé par … le … »).
- Pagination et filtres continuent de fonctionner.
"""
from datetime import date

from conftest import csrf_token

from app.audit import log_action
from app.models import AuditLog, User


def _compter(db_session):
    return db_session.query(AuditLog).count()


def _lignes(db_session):
    return db_session.query(AuditLog).order_by(AuditLog.id).all()


def test_bouton_reinitialiser_visible_admin(auth_client, db_session):
    """Le bouton est sur la page du journal, pour l'administrateur."""
    response = auth_client.get("/admin/journal")
    assert response.status_code == 200
    assert "Réinitialiser le journal" in response.text
    assert "/admin/journal/reinitialiser" in response.text


def test_page_confirmation_admin(auth_client, db_session):
    """La page de confirmation dit combien de lignes seront effacées."""
    log_action(db_session, None, "auth.login_failed", "user", None, {})
    db_session.commit()
    total = _compter(db_session)
    response = auth_client.get("/admin/journal/reinitialiser")
    assert response.status_code == 200
    assert "Ce journal contient" in response.text
    assert str(total) in response.text
    assert "Tout effacer" in response.text
    assert "Oui, tout effacer" in response.text
    assert "Annuler" in response.text


def test_reset_refuse_non_admin(client, db_session):
    """Un médecin ne peut ni voir la confirmation ni réinitialiser."""
    response = client.post(
        "/login", data={"username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    response = client.get("/admin/journal/reinitialiser",
                          follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    avant = _compter(db_session)
    response = client.post(
        "/admin/journal/reinitialiser",
        data={"csrf_token": csrf_token(client), "confirmer": "oui"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert _compter(db_session) == avant


def test_reset_sans_confirmation_nefface_rien(auth_client, db_session):
    """POST sans le champ de confirmation : retour à la confirmation,
    rien n'est effacé."""
    log_action(db_session, None, "auth.login_failed", "user", None, {})
    db_session.commit()
    avant = _compter(db_session)
    response = auth_client.post(
        "/admin/journal/reinitialiser",
        data={"csrf_token": csrf_token(auth_client)},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/journal/reinitialiser"
    assert _compter(db_session) == avant


def test_reset_sans_csrf_refuse(auth_client, db_session):
    """POST confirmé sans jeton CSRF : refusé (redirection vers la
    connexion avec un message « session expirée »), rien n'est effacé."""
    log_action(db_session, None, "auth.login_failed", "user", None, {})
    db_session.commit()
    avant = _compter(db_session)
    response = auth_client.post(
        "/admin/journal/reinitialiser", data={"confirmer": "oui"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?erreur=session"
    assert _compter(db_session) == avant


def test_reset_confirme_ne_garde_que_la_ligne(auth_client, db_session):
    """Après confirmation, toutes les lignes sont effacées sauf la
    ligne de réinitialisation, qui nomme l'admin et la date."""
    admin = db_session.query(User).filter(
        User.username == "admin").first()
    for i in range(3):
        log_action(db_session, admin, "patient.read", "patient", 1,
                   {"numero": i})
    log_action(db_session, None, "auth.login_failed", "user", None, {})
    db_session.commit()
    assert _compter(db_session) >= 5
    response = auth_client.post(
        "/admin/journal/reinitialiser",
        data={"csrf_token": csrf_token(auth_client), "confirmer": "oui"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/journal"
    lignes = _lignes(db_session)
    assert len(lignes) == 1
    seule = lignes[0]
    assert seule.action == "journal.reset"
    assert seule.user_id == admin.id
    assert "Journal réinitialisé par Administrateur" in (seule.details or "")
    assert date.today().strftime("%d/%m/%Y") in (seule.details or "")
    # La page du journal montre cette seule ligne.
    page = auth_client.get("/admin/journal")
    assert page.status_code == 200
    assert "Journal réinitialisé" in page.text
    assert "Journal réinitialisé par Administrateur" in page.text
    assert "1 entrée(s)" in page.text


def test_filtres_apres_reset(auth_client, db_session):
    """Filtres et pagination continuent de fonctionner après un reset."""
    auth_client.post(
        "/admin/journal/reinitialiser",
        data={"csrf_token": csrf_token(auth_client), "confirmer": "oui"},
        follow_redirects=False)
    assert _compter(db_session) == 1
    response = auth_client.get("/admin/journal",
                               params={"action": "journal.reset"})
    assert response.status_code == 200
    assert "Journal réinitialisé" in response.text
    response = auth_client.get("/admin/journal",
                               params={"action": "auth.login"})
    assert response.status_code == 200
    assert "Aucune entrée" in response.text
    response = auth_client.get(
        "/admin/journal", params={"date": date.today().isoformat()})
    assert response.status_code == 200
    assert "Journal réinitialisé" in response.text
