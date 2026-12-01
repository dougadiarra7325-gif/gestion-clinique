"""Tests d'authentification : login, échec, verrouillage après 5 tentatives."""
from app.models import User


def test_login_ok(auth_client):
    """Connexion réussie : le tableau de bord s'affiche."""
    response = auth_client.get("/")
    assert response.status_code == 200
    assert "Tableau de bord" in response.text


def test_login_wrong_password(client):
    """Mot de passe incorrect : la page de login affiche une erreur."""
    response = client.post(
        "/login", data={"username": "admin", "password": "mauvais"}
    )
    assert response.status_code == 200
    assert "Identifiants incorrects" in response.text


def test_unauthenticated_redirects_to_login(client):
    """Sans session, la page d'accueil redirige vers /login."""
    response = client.get("/", follow_redirects=False)
    assert response.status_code in (303, 307)
    assert "/login" in response.headers["location"]


def test_lockout_after_five_failures(client, db_session):
    """Après 5 échecs, le compte est verrouillé (même avec le bon mot de passe)."""
    for _ in range(5):
        client.post("/login", data={"username": "admin", "password": "mauvais"})
    response = client.post(
        "/login", data={"username": "admin", "password": "Admin1234!"}
    )
    assert "verrouillé" in response.text
    user = db_session.query(User).filter(User.username == "admin").first()
    assert user.locked_until is not None
