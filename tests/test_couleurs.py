"""Tests page de connexion recadrée + couleurs (v1.0.5).

- Connexion : ressources locales uniquement (plus de CDN Tailwind, qui
  laissait les champs sans cadre ni alignement hors ligne), deux champs
  de même classe et même largeur, bouton œil gardé, texte d'aide gardé.
- Couleurs : 4 palettes prêtes dans Réglages + 6 sélecteurs, couleurs
  enregistrées, appliquées à toute l'application (variables CSS) et
  éclaircies automatiquement en mode sombre.
"""
from conftest import csrf_token

from app.models import Setting
from app.services.themes import PALETTES, eclaircir, melanger


# ------------------------------------------------------------------ Connexion
def test_login_page_locale_et_cadree(client):
    """Page de connexion : Tailwind local, champs identiques, œil, aide."""
    response = client.get("/login")
    assert response.status_code == 200
    assert "cdn.tailwindcss.com" not in response.text
    assert "/static/tailwind.js" in response.text
    # Les deux champs ont la même classe (même largeur, même bordure).
    assert response.text.count('class="login-field"') == 2
    assert 'id="toggle-password"' in response.text
    assert "Première connexion" in response.text
    # Les couleurs du thème s'appliquent aussi à cette page, en clair
    # comme en sombre.
    assert "--primary:" in response.text
    assert "html.dark" in response.text
    # La carte est centrée.
    assert "login-card" in response.text


def test_ecran_salle_attente_local(auth_client):
    """L'écran salle d'attente n'utilise plus le CDN Tailwind non plus."""
    response = auth_client.get("/salle-attente/ecran")
    assert response.status_code == 200
    assert "cdn.tailwindcss.com" not in response.text
    assert "/static/tailwind.js" in response.text


def test_aucun_cdn_dans_les_gabarits():
    """Aucun gabarit ne doit plus appeler de CDN (appli hors ligne)."""
    from pathlib import Path

    templates = Path("app/templates")
    fautifs = []
    for fichier in templates.glob("*.html"):
        contenu = fichier.read_text(encoding="utf-8")
        for marqueur in ("cdn.tailwindcss.com", "fonts.googleapis.com",
                         "cdn.jsdelivr.net", "unpkg.com"):
            if marqueur in contenu:
                fautifs.append(f"{fichier.name} : {marqueur}")
    assert fautifs == []


# ------------------------------------------------------------------ Palettes
def test_admin_affiche_palettes_et_6_couleurs(auth_client):
    """Réglages : 4 palettes prêtes + les 6 sélecteurs de couleur."""
    response = auth_client.get("/admin")
    assert response.status_code == 200
    assert "Palettes prêtes" in response.text
    for palette in PALETTES:
        assert palette["nom"] in response.text
    for cle in ("theme_primary", "theme_secondary", "theme_background",
                "theme_card", "theme_text", "theme_border"):
        assert f'name="{cle}"' in response.text


def test_appliquer_palette_vert_sante(db_session, auth_client):
    """Choisir la palette « Vert santé » : couleurs enregistrées et
    appliquées (variables CSS en clair et éclaircies en sombre)."""
    vert = next(p for p in PALETTES if p["id"] == "vert-sante")
    donnees = {"csrf_token": csrf_token(auth_client)}
    donnees.update(vert["couleurs"])
    response = auth_client.post("/admin/parametres", data=donnees,
                                follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    for cle, valeur in vert["couleurs"].items():
        reglage = db_session.query(Setting).filter(
            Setting.key == cle).first()
        assert reglage is not None
        assert reglage.value == valeur
    reponse = auth_client.get("/")
    assert "--primary: #15803D" in reponse.text
    # Mode sombre : la couleur est éclaircie, pas reprise telle quelle.
    assert f"--primary: {eclaircir('#15803D')}" in reponse.text
    assert eclaircir("#15803D") != "#15803D"


def test_couleur_invalide_rejetee(db_session, auth_client):
    """Une couleur non hexadécimale est ignorée (pas d'injection CSS)."""
    response = auth_client.post(
        "/admin/parametres",
        data={"csrf_token": csrf_token(auth_client),
              "theme_primary": "red; background: url(evil)"},
        follow_redirects=False)
    assert response.status_code == 303
    db_session.expire_all()
    reglage = db_session.query(Setting).filter(
        Setting.key == "theme_primary").first()
    assert reglage is None or reglage.value == "#087F8C"


def test_aide_section_couleurs(auth_client):
    """L'aide explique le changement de couleurs (16e rubrique)."""
    response = auth_client.get("/aide")
    assert response.status_code == 200
    assert "Changer les couleurs de l'application" in response.text
    assert "Vert santé" in response.text


# ------------------------------------------------------------------ Mélanges
def test_melanger_couleurs():
    """Mélange de couleurs : bornes et cas d'erreur."""
    assert melanger("#000000", "#FFFFFF", 0.5) == "#808080"
    assert melanger("#087F8C", "#FFFFFF", 0) == "#087F8C"
    assert melanger("#087F8C", "#FFFFFF", 1) == "#FFFFFF"
    assert melanger("#FFF", "#000000", 0.5) == "#808080"
    assert melanger("pas-une-couleur", "#FFFFFF", 0.5) == "pas-une-couleur"
    assert eclaircir("#15803D").startswith("#")
    assert eclaircir("#15803D") != "#15803D"
