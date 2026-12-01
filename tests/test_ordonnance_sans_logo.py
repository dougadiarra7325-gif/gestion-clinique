"""Tests : pas de logo sur l'ordonnance (page, PDF, écran de génération).

L'ordonnance a un en-tête en texte seulement : nom de la clinique et
coordonnées en texte, sans image de logo — même quand un logo est
configuré dans Réglages. Le logo reste partout ailleurs : en-tête de
l'appli (toutes les pages), facture, certificats, dossier patient.
"""
from conftest import csrf_token

from test_billing import _create_invoice
from test_ordonnance import _create_standalone, _pdf_text


def _upload_logo(auth_client, tmp_path, monkeypatch):
    """Téléverse un vrai petit logo PNG rouge 40×40 via /admin/logo."""
    import app.config as app_config
    from PIL import Image

    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    logo_file = tmp_path / "source.png"
    Image.new("RGB", (40, 40), (200, 30, 30)).save(logo_file)
    with open(logo_file, "rb") as handle:
        response = auth_client.post(
            "/admin/logo",
            data={"csrf_token": csrf_token(auth_client)},
            files={"logo": ("logo.png", handle, "image/png")},
            follow_redirects=False,
        )
    assert response.status_code == 303
    served = auth_client.get("/logo")
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"


def test_page_ordonnance_sans_logo_avec_logo_configure(
        auth_client, db_session, tmp_path, monkeypatch):
    """Page ordonnance : aucune image de logo sur la feuille.

    L'en-tête de l'appli garde le logo (une seule occurrence de /logo,
    celle de la barre latérale) ; la feuille elle-même n'en a aucune.
    """
    _upload_logo(auth_client, tmp_path, monkeypatch)
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert detail.status_code == 200
    # La feuille n'a aucune image de logo.
    assert 'alt="Logo de la clinique"' not in detail.text
    # Une seule image /logo sur la page : celle de l'en-tête de l'appli.
    assert detail.text.count('src="/logo"') == 1
    # Le nom de la clinique reste en texte sur la feuille.
    assert "Clinique" in detail.text
    assert "ORDONNANCE" in detail.text


def test_pdf_ordonnance_sans_logo_avec_logo_configure(
        auth_client, db_session, tmp_path, monkeypatch):
    """PDF ordonnance : aucune image embarquée, même avec un logo configuré."""
    _upload_logo(auth_client, tmp_path, monkeypatch)
    prescription = _create_standalone(auth_client, db_session)
    response = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert b"/Subtype /Image" not in response.content
    texte = _pdf_text(response.content)
    assert "ORDONNANCE" in texte
    assert "Clinique" in texte
    assert "SERVICES" in texte


def test_formulaire_generation_sans_apercu_logo(
        auth_client, db_session, tmp_path, monkeypatch):
    """Écran de génération : aucun aperçu de logo, même avec un logo configuré."""
    _upload_logo(auth_client, tmp_path, monkeypatch)
    form = auth_client.get("/ordonnances/nouvelle")
    assert form.status_code == 200
    # Une seule image /logo sur la page : celle de l'en-tête de l'appli.
    assert form.text.count('src="/logo"') == 1
    assert 'alt="Logo de la clinique"' not in form.text


def test_facture_et_dossier_gardent_le_logo(
        auth_client, db_session, tmp_path, monkeypatch):
    """Facture et dossier patient : le logo est toujours dans le PDF."""
    _upload_logo(auth_client, tmp_path, monkeypatch)
    invoice = _create_invoice(auth_client, db_session)
    invoice_pdf = auth_client.get(f"/factures/{invoice.id}/pdf")
    assert invoice_pdf.status_code == 200
    assert b"/Subtype /Image" in invoice_pdf.content
    dossier = auth_client.get("/patients/1/dossier.pdf")
    assert dossier.status_code == 200
    assert b"/Subtype /Image" in dossier.content
