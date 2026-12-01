"""Tests Aide intégrée (n°9) : mode d'emploi en français, page par page."""


def test_aide_page(auth_client):
    """La page d'aide explique chaque tâche courante en français clair."""
    response = auth_client.get("/aide")
    assert response.status_code == 200
    for rubrique in (
            "Enregistrer un patient",
            "Faire une consultation",
            "ordonnance",
            "Enregistrer un paiement",
            "Imprimer un ticket de caisse",
            "Gérer le stock de la pharmacie",
            "Faire une sauvegarde",
            "clôture de caisse",
            "Mon compte et mon mot de passe",
            "En cas de problème",
    ):
        assert rubrique in response.text


def test_aide_exige_connexion(client):
    """L'aide exige la connexion."""
    response = client.get("/aide", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_aide_accessible_medecin_et_lien_menu(client):
    """Un médecin peut lire l'aide ; le lien est dans le menu."""
    response = client.post(
        "/login", data={"username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    assert 'href="/aide"' in response.text
    response = client.get("/aide")
    assert response.status_code == 200
    assert "Mode d'emploi" in response.text
