"""Tests de fidélité v1.0.4 : menu identique à la démo, ressources locales,
message clair quand la session expire (CSRF), toutes les pages en 200.
"""
import re

import pytest

# Les 24 entrées du menu de la démo web, dans l'ordre.
MENU_DEMO = [
    "Accueil", "Patients", "Rendez-vous", "Salle d’attente",
    "Consultations", "Ordonnance", "Médecins", "Planning",
    "Laboratoire", "Hospitalisation", "Actes", "Factures", "Caisse",
    "Stock", "Fournisseurs", "Gérant", "Statistiques", "Rappels",
    "Soins infirmiers", "Forfaits", "Archives", "Journal", "Aide",
    "Réglages",
]

# Entrées retirées du menu (pages toujours accessibles par lien).
PAGES_RETIREES = [
    "Calendrier mensuel", "Liste d’attente", "Certificats",
    "Consentements", "Interactions", "Qualité",
]


def _liens_menu(html: str) -> list[str]:
    """Libellés des liens du menu latéral, dans l'ordre."""
    nav = re.search(r'<nav class="sidebar-nav.*?</nav>', html, re.DOTALL)
    assert nav is not None, "menu latéral introuvable"
    return re.findall(r'<span>([^<]+)</span>', nav.group(0))


def test_menu_identique_demo(auth_client):
    """Le menu latéral a exactement les 24 entrées de la démo, en ordre."""
    reponse = auth_client.get("/")
    assert reponse.status_code == 200
    liens = _liens_menu(reponse.text)
    assert liens == MENU_DEMO


def test_pages_retirees_absentes_du_menu(auth_client):
    """Les 6 anciennes entrées ne sont plus dans le menu latéral."""
    reponse = auth_client.get("/")
    liens = _liens_menu(reponse.text)
    for page in PAGES_RETIREES:
        assert page not in liens


def test_pages_retirees_toujours_accessibles(auth_client):
    """Les pages sorties du menu restent accessibles (et liées)."""
    for url in ("/agenda/mois", "/liste-attente", "/certificats",
                "/consentements", "/interactions", "/qualite"):
        reponse = auth_client.get(url)
        assert reponse.status_code == 200, url
    # Liens depuis les pages parentes.
    agenda = auth_client.get("/agenda").text
    assert "/agenda/mois" in agenda and "/liste-attente" in agenda
    pharmacie = auth_client.get("/pharmacie").text
    assert "/interactions" in pharmacie
    rapports = auth_client.get("/rapports").text
    assert "/qualite" in rapports


def test_toutes_pages_menu_en_200(auth_client):
    """Chaque page du menu (24) répond 200."""
    urls = [
        "/", "/patients", "/agenda", "/salle-attente", "/consultations",
        "/ordonnances", "/medecins", "/planning", "/laboratoire",
        "/hospitalisation", "/actes", "/facturation", "/cloture",
        "/pharmacie", "/fournisseurs", "/gerant", "/rapports",
        "/rappels", "/soins", "/forfaits", "/archives", "/admin/journal",
        "/aide", "/admin",
    ]
    for url in urls:
        reponse = auth_client.get(url)
        assert reponse.status_code == 200, url


def test_tableau_bord_sans_titre_h1(auth_client):
    """Le tableau de bord commence par les cartes, comme dans la démo."""
    reponse = auth_client.get("/")
    assert reponse.status_code == 200
    assert "<h1" not in reponse.text
    assert "Rendez-vous aujourd'hui" in reponse.text
    assert "Consultations aujourd'hui" in reponse.text
    assert "Recettes du jour" in reponse.text
    assert "Patients enregistrés" in reponse.text


def test_ressources_servies_en_local(auth_client):
    """Tailwind, htmx et la police Sora sont servis en local, sans CDN."""
    reponse = auth_client.get("/")
    assert reponse.status_code == 200
    html = reponse.text
    assert "/static/tailwind.js" in html
    assert "/static/htmx.min.js" in html
    assert "cdn.tailwindcss.com" not in html
    assert "unpkg.com" not in html
    assert "fonts.googleapis.com" not in html
    assert "fonts.gstatic.com" not in html
    for url in ("/static/tailwind.js", "/static/htmx.min.js",
                "/static/fonts/sora.woff2", "/static/style.css"):
        assert auth_client.get(url).status_code == 200, url
    # La CSP n'autorise plus aucun domaine externe.
    csp = reponse.headers.get("content-security-policy", "")
    assert "cdn.tailwindcss.com" not in csp
    assert "unpkg.com" not in csp


def test_csrf_invalide_redirige_avec_message(auth_client):
    """Un jeton CSRF invalide renvoie vers la connexion AVEC un message."""
    reponse = auth_client.post(
        "/mot-de-passe",
        data={"csrf_token": "faux-jeton",
              "current_password": "Admin1234!",
              "new_password": "Nouveau123!",
              "confirm_password": "Nouveau123!"},
        follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/login?erreur=session"
    page = auth_client.get("/login?erreur=session")
    assert page.status_code == 200
    assert "Votre session a expiré. Reconnectez-vous." in page.text


def test_csrf_session_invalide_redirige_aussi(auth_client):
    """Sans jeton CSRF du tout : même redirection avec message."""
    reponse = auth_client.post(
        "/mot-de-passe",
        data={"current_password": "Admin1234!",
              "new_password": "Nouveau123!",
              "confirm_password": "Nouveau123!"},
        follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/login?erreur=session"
