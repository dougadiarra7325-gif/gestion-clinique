"""Tests Comptes avec e-mail : connexion par e-mail ou nom d'utilisateur,
création par l'admin, page « Mon compte », désactivation / réactivation,
réinitialisation du mot de passe, unicité de l'e-mail (sans tenir compte
de la casse), et rôles (un non-admin ne voit ni ne gère les comptes).

Principe : un compte désactivé ne peut plus se connecter, mais il n'est
jamais supprimé — son historique reste dans le journal. Aucun envoi
d'e-mail : l'application marche sans internet.
"""
import pytest
from sqlalchemy.exc import IntegrityError

from conftest import csrf_token

from app.models import AuditLog, User
from app.security import hash_password


def _login(client, username, password):
    """Connecte un utilisateur ; la réponse 200 suit la redirection."""
    response = client.post(
        "/login", data={"username": username, "password": password})
    assert response.status_code == 200
    return client


def _user_with_email(db_session, username, email,
                     password="Motdepasse123!", role="reception"):
    """Crée un utilisateur avec e-mail (sans changement forcé)."""
    user = User(username=username, full_name="Test " + username, email=email,
                hashed_password=hash_password(password), role=role,
                must_change_password=False)
    db_session.add(user)
    db_session.commit()
    return user


def _creer_compte(client, username, full_name="Employé Test",
                  email="", password="Temporaire123!", role="reception"):
    """Crée un compte via la page Comptes (admin)."""
    return client.post(
        "/admin/comptes",
        data={"csrf_token": csrf_token(client), "username": username,
              "full_name": full_name, "email": email,
              "password": password, "role": role},
        follow_redirects=False)


# 1) Connexion avec l'e-mail OU le nom d'utilisateur -----------------------


def test_login_par_email_ok(client, db_session):
    """On se connecte avec son e-mail, avec le même mot de passe."""
    _user_with_email(db_session, "marie", "marie@clinique.ml")
    response = client.post(
        "/login", data={"username": "marie@clinique.ml",
                        "password": "Motdepasse123!"})
    assert response.status_code == 200
    assert "Tableau de bord" in response.text


def test_login_par_email_insensible_casse(client, db_session):
    """L'e-mail est reconnu quelle que soit la casse (stocké ou tapé)."""
    _user_with_email(db_session, "marie", "Marie@Clinique.ml")
    response = client.post(
        "/login", data={"username": "MARIE@CLINIQUE.ML",
                        "password": "Motdepasse123!"})
    assert response.status_code == 200
    assert "Tableau de bord" in response.text


def test_login_par_nom_utilisateur_toujours_ok(client):
    """La connexion par nom d'utilisateur continue de marcher."""
    response = client.post(
        "/login", data={"username": "admin", "password": "Admin1234!"})
    assert response.status_code == 200
    assert "Tableau de bord" in response.text


def test_login_compte_desactive_refuse(auth_client, client, db_session):
    """Un compte désactivé ne peut plus se connecter."""
    user = _user_with_email(db_session, "marie", "marie@clinique.ml")
    response = auth_client.post(
        f"/admin/comptes/{user.id}/desactiver",
        data={"csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert response.status_code == 303
    response = client.post(
        "/login", data={"username": "marie@clinique.ml",
                        "password": "Motdepasse123!"})
    assert response.status_code == 200
    assert "Compte désactivé" in response.text
    assert "Tableau de bord" not in response.text


# 2) L'admin crée les comptes ----------------------------------------------


def test_admin_cree_compte(auth_client, db_session):
    """Création par l'admin : compte enregistré, mot de passe à changer
    à la 1re connexion."""
    response = _creer_compte(auth_client, "marie", "Marie Diallo",
                             "marie@clinique.ml")
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/comptes"
    user = db_session.query(User).filter(
        User.username == "marie").first()
    assert user is not None
    assert user.email == "marie@clinique.ml"
    assert user.role == "reception"
    assert user.must_change_password is True
    # Le nouveau compte doit changer son mot de passe à la connexion.
    response = auth_client.post(
        "/login", data={"username": "marie", "password": "Temporaire123!"})
    assert "Changer le mot de passe" in response.text


def test_admin_cree_compte_sans_email_ok(auth_client, db_session):
    """L'e-mail est facultatif : un compte sans e-mail se crée."""
    response = _creer_compte(auth_client, "sansmail", "Sans Mail", "")
    assert response.status_code == 303
    user = db_session.query(User).filter(
        User.username == "sansmail").first()
    assert user is not None
    assert user.email is None


def test_admin_cree_compte_email_double_refuse(auth_client, db_session):
    """Deux comptes ne peuvent pas avoir le même e-mail, même avec une
    casse différente."""
    _creer_compte(auth_client, "marie", "Marie Diallo", "marie@clinique.ml")
    response = _creer_compte(auth_client, "marie2", "Marie Deux",
                             "MARIE@clinique.ml")
    assert response.status_code == 200
    assert "déjà utilisé" in response.text
    assert db_session.query(User).filter(
        User.username == "marie2").first() is None


def test_admin_cree_compte_email_invalide_refuse(auth_client, db_session):
    """Un e-mail mal formé est refusé à la création."""
    response = _creer_compte(auth_client, "mauvais", "Mauvais Mail",
                             "pasunemail")
    assert response.status_code == 200
    # « n'est pas valide » est échappé en HTML (n&#39;est…) : on teste
    # la partie sans apostrophe.
    assert "pas valide" in response.text
    assert db_session.query(User).filter(
        User.username == "mauvais").first() is None


def test_non_admin_ne_cree_pas_compte(client, db_session):
    """Un médecin ne peut ni voir la page Comptes ni créer de compte."""
    _login(client, "dr.test", "Medecin123!")
    response = client.get("/admin/comptes", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    response = client.post(
        "/admin/comptes",
        data={"csrf_token": csrf_token(client), "username": "pirate",
              "full_name": "Pirate", "email": "", "password": "Pirate123!",
              "role": "admin"},
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert db_session.query(User).filter(
        User.username == "pirate").first() is None


# 3) Page « Mon compte » ----------------------------------------------------


def test_mon_compte_changer_email(client, db_session):
    """Changer son e-mail (mot de passe actuel obligatoire) : enregistré
    tout de suite, et la connexion avec le nouvel e-mail marche."""
    user = _user_with_email(db_session, "marie", "marie@clinique.ml")
    _login(client, "marie", "Motdepasse123!")
    response = client.get("/mon-compte")
    assert response.status_code == 200
    assert "Marie" in response.text or "marie@clinique.ml" in response.text
    response = client.post(
        "/mon-compte/email",
        data={"csrf_token": csrf_token(client),
              "new_email": "marie.diallo@clinique.ml",
              "current_password": "Motdepasse123!"})
    assert response.status_code == 200
    assert "E-mail modifié" in response.text
    db_session.refresh(user)
    assert user.email == "marie.diallo@clinique.ml"
    response = client.post(
        "/login", data={"username": "marie.diallo@clinique.ml",
                        "password": "Motdepasse123!"})
    assert "Tableau de bord" in response.text


def test_mon_compte_changer_email_sans_mot_de_passe_refuse(client, db_session):
    """Changer son e-mail sans le bon mot de passe actuel est refusé."""
    user = _user_with_email(db_session, "marie", "marie@clinique.ml")
    _login(client, "marie", "Motdepasse123!")
    response = client.post(
        "/mon-compte/email",
        data={"csrf_token": csrf_token(client),
              "new_email": "autre@clinique.ml",
              "current_password": "mauvais"})
    assert response.status_code == 200
    assert "Mot de passe actuel incorrect" in response.text
    db_session.refresh(user)
    assert user.email == "marie@clinique.ml"


def test_mon_compte_changer_email_double_refuse(client, db_session):
    """On ne peut pas prendre l'e-mail d'un autre compte."""
    _user_with_email(db_session, "marie", "marie@clinique.ml")
    user = _user_with_email(db_session, "awa", "awa@clinique.ml")
    _login(client, "awa", "Motdepasse123!")
    response = client.post(
        "/mon-compte/email",
        data={"csrf_token": csrf_token(client),
              "new_email": "MARIE@clinique.ml",
              "current_password": "Motdepasse123!"})
    assert response.status_code == 200
    assert "déjà utilisé" in response.text
    db_session.refresh(user)
    assert user.email == "awa@clinique.ml"


def test_mon_compte_changer_mot_de_passe(client, db_session):
    """Changer son mot de passe depuis « Mon compte » marche, et le
    nouveau mot de passe permet de se connecter."""
    _user_with_email(db_session, "marie", "marie@clinique.ml")
    _login(client, "marie", "Motdepasse123!")
    response = client.post(
        "/mon-compte/mot-de-passe",
        data={"csrf_token": csrf_token(client),
              "current_password": "Motdepasse123!",
              "new_password": "Nouveau1234!",
              "confirm_password": "Nouveau1234!"})
    assert response.status_code == 200
    assert "Mot de passe modifié" in response.text
    response = client.post(
        "/login", data={"username": "marie", "password": "Nouveau1234!"})
    assert "Tableau de bord" in response.text


# 4) Désactivation / réactivation / réinitialisation ------------------------


def test_admin_desactive_puis_reactive(auth_client, client, db_session):
    """Désactiver bloque la connexion ; réactiver la rétablit. Le compte
    n'est jamais supprimé."""
    user = _user_with_email(db_session, "marie", "marie@clinique.ml")
    response = auth_client.post(
        f"/admin/comptes/{user.id}/desactiver",
        data={"csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert response.status_code == 303
    db_session.refresh(user)
    assert user.is_active is False
    response = client.post(
        "/login", data={"username": "marie", "password": "Motdepasse123!"})
    assert "Compte désactivé" in response.text
    _login(auth_client, "admin", "Admin1234!")
    response = auth_client.post(
        f"/admin/comptes/{user.id}/reactiver",
        data={"csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert response.status_code == 303
    db_session.refresh(user)
    assert user.is_active is True
    response = client.post(
        "/login", data={"username": "marie", "password": "Motdepasse123!"})
    assert "Tableau de bord" in response.text


def test_admin_ne_desactive_pas_son_propre_compte(auth_client, db_session):
    """L'admin ne peut pas se désactiver lui-même (il se bloquerait)."""
    response = auth_client.post(
        "/admin/comptes/1/desactiver",
        data={"csrf_token": csrf_token(auth_client)})
    assert response.status_code == 200
    assert "votre propre compte" in response.text
    admin = db_session.query(User).filter(User.username == "admin").first()
    assert admin.is_active is True


def test_admin_reinitialise_mot_de_passe(auth_client, client, db_session):
    """Réinitialisation par l'admin : nouveau mot de passe temporaire,
    à changer à la prochaine connexion (donné en personne, sans e-mail)."""
    user = _user_with_email(db_session, "marie", "marie@clinique.ml")
    response = auth_client.post(
        f"/admin/comptes/{user.id}/reinitialiser",
        data={"csrf_token": csrf_token(auth_client),
              "password": "Temporaire123!"},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.refresh(user)
    assert user.must_change_password is True
    response = client.post(
        "/login", data={"username": "marie", "password": "Temporaire123!"})
    assert "Changer le mot de passe" in response.text


def test_non_admin_ne_desactive_pas(client, db_session):
    """Un médecin ne peut pas désactiver un compte."""
    _user_with_email(db_session, "marie", "marie@clinique.ml")
    _login(client, "dr.test", "Medecin123!")
    marie = db_session.query(User).filter(
        User.username == "marie").first()
    response = client.post(
        f"/admin/comptes/{marie.id}/desactiver",
        data={"csrf_token": csrf_token(client)}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    db_session.refresh(marie)
    assert marie.is_active is True


# 5) Journal, unicité en base, aide, menu ----------------------------------


def test_comptes_journalises(auth_client, client, db_session):
    """Création, changement d'e-mail et désactivation sont journalisés."""
    _creer_compte(auth_client, "marie", "Marie Diallo", "marie@clinique.ml")
    _login(client, "marie", "Temporaire123!")
    client.post("/mot-de-passe",
                data={"csrf_token": csrf_token(client),
                      "current_password": "Temporaire123!",
                      "new_password": "Motdepasse123!",
                      "confirm_password": "Motdepasse123!"})
    client.post("/mon-compte/email",
                data={"csrf_token": csrf_token(client),
                      "new_email": "marie.d@clinique.ml",
                      "current_password": "Motdepasse123!"})
    _login(auth_client, "admin", "Admin1234!")
    marie = db_session.query(User).filter(
        User.username == "marie").first()
    auth_client.post(f"/admin/comptes/{marie.id}/desactiver",
                     data={"csrf_token": csrf_token(auth_client)})
    actions = [a.action for a in db_session.query(AuditLog).all()]
    assert "user.create" in actions
    assert "user.email_change" in actions
    assert "user.desactiver" in actions


def test_email_unique_insensible_casse_en_base(db_session):
    """La base elle-même refuse deux e-mails identiques à la casse près
    (index unique sur lower(email))."""
    db_session.add(User(
        username="a1", full_name="A Un", email="Marie@Clinique.ml",
        hashed_password=hash_password("Motdepasse123!"), role="reception"))
    db_session.commit()
    db_session.add(User(
        username="a2", full_name="A Deux", email="marie@clinique.ml",
        hashed_password=hash_password("Motdepasse123!"), role="reception"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_aide_comptes_email(auth_client):
    """La rubrique « Comptes et e-mail » est dans l'aide."""
    response = auth_client.get("/aide")
    assert response.status_code == 200
    assert "Comptes et e-mail" in response.text
    assert "désactive" in response.text


def test_menu_comptes_admin_seulement(auth_client, client):
    """« Comptes » n'apparaît que pour l'admin ; « Mon compte » pour
    tout le monde connecté."""
    response = auth_client.get("/")
    assert 'href="/admin/comptes"' in response.text
    assert 'href="/mon-compte"' in response.text
    _login(client, "dr.test", "Medecin123!")
    response = client.get("/")
    assert 'href="/admin/comptes"' not in response.text
    assert 'href="/mon-compte"' in response.text
