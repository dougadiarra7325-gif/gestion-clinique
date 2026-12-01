"""Tests de la refonte ordonnance (partie « Ordonnance », feuille à la main).

- Création UNIQUEMENT dans la partie « Ordonnance » (liste + « Nouvelle
  ordonnance ») : choisir le patient, nom de la clinique pré-rempli et
  modifiable sur place, générer la feuille, imprimer directement.
- Plus de génération depuis la consultation ni le dossier patient.
- Numérotation séquentielle ORD-000001, ORD-000002…
- PDF au format A5 (MediaBox 419,53 × 595,28 pt), SANS QR de vérification.
- Feuille : lignes vides réglées pour écrire les médicaments à la main ;
  les anciennes ordonnances avec lignes saisies continuent de s'afficher.
- Zone vide en bas : les mots « cachet » et « signature » ne doivent
  apparaître ni dans le PDF, ni dans la vue, ni dans le formulaire.
- Logo téléversé dans Réglages, appliqué à l'en-tête des documents,
  sauf l'ordonnance (texte seulement, sans logo).
- Rôles et CSRF sur les nouveaux formulaires.
"""
import re
import uuid
import zlib

import pytest
from conftest import csrf_token

from app.models import Payment, Prescription, User
from app.security import hash_password


def _pdf_text(content: bytes) -> str:
    """Texte des flux PDF décodés (reportlab : ASCII85 + Flate, ou Flate seul)."""
    import base64

    texts = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", content, re.S):
        raw = match.group(1).strip()
        decoded = None
        for attempt in (
            lambda: zlib.decompress(raw),
            lambda: zlib.decompress(base64.a85decode(raw, adobe=True)),
        ):
            try:
                decoded = attempt()
                break
            except Exception:
                continue
        if decoded is None:
            decoded = raw
        texts.append(decoded.decode("latin-1", errors="ignore"))
    return "\n".join(texts)


def _nouvelle_form(**overrides):
    """Données de l'écran de génération (valeurs par défaut valides)."""
    data = {
        "patient_id": "1",
        "practitioner_id": "1",
        "clinic_name": "Clinique",
    }
    data.update(overrides)
    return data


def _create_standalone(auth_client, db_session, **overrides):
    """Crée une ordonnance minimale dans la partie « Ordonnance » ; retourne l'objet."""
    response = auth_client.post(
        "/ordonnances/nouvelle",
        data={"csrf_token": csrf_token(auth_client),
              **_nouvelle_form(**overrides)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/ordonnances/")
    db_session.expire_all()
    return db_session.query(Prescription).order_by(
        Prescription.id.desc()).first()


def _login(client, username, password):
    response = client.post(
        "/login", data={"username": username, "password": password})
    assert response.status_code == 200
    return client


def test_standalone_prescription_creation(auth_client, db_session):
    """Ordonnance minimale créée dans la partie « Ordonnance » (sans lignes)."""
    prescription = _create_standalone(auth_client, db_session)
    assert prescription.number == "ORD-000001"
    assert prescription.consultation_id is None
    assert prescription.patient_id == 1
    assert prescription.practitioner_id == 1
    assert prescription.clinic_name == "Clinique"
    assert prescription.lines == []
    assert prescription.advice is None
    assert prescription.renewal is None
    assert prescription.next_appointment_date is None
    # La vue de détail affiche la feuille à écrire à la main.
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert detail.status_code == 200
    assert "ORDONNANCE" in detail.text
    assert "Ordonnance médicale" not in detail.text
    assert "ORD-000001" in detail.text
    assert "SERVICES :" in detail.text
    assert "Dr Test" in detail.text
    # Huit lignes vides réglées, aucun médicament saisi, aucun QR.
    assert detail.text.count('class="ligne-vide"') == 8
    assert "Paracétamol" not in detail.text
    assert "Conseils" not in detail.text
    assert "Renouvellement" not in detail.text
    assert "Dispenser" not in detail.text
    assert "QR de vérification" not in detail.text
    assert "data:image/png;base64" not in detail.text


def test_prescription_numbering_sequential(auth_client, db_session):
    """Numérotation ORD-000001, ORD-000002… en séquence."""
    first = _create_standalone(auth_client, db_session)
    second = _create_standalone(auth_client, db_session)
    assert first.number == "ORD-000001"
    assert second.number == "ORD-000002"


def test_pas_de_generation_depuis_consultation(auth_client, db_session):
    """Plus de génération depuis la consultation ni le dossier patient."""
    from app.schemas import ConsultationCreate
    from app.services import consultations as consult_service

    admin = db_session.query(User).filter(User.username == "admin").first()
    cons = consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=1, practitioner_id=1, motif="Fièvre"),
        admin,
    )
    # Les anciennes routes de génération n'existent plus.
    for url in (f"/consultations/{cons.id}/ordonnance",
                "/patients/1/ordonnance"):
        assert auth_client.get(url).status_code == 404
        response = auth_client.post(
            url, data={"csrf_token": csrf_token(auth_client),
                       **_nouvelle_form()}, follow_redirects=False)
        assert response.status_code == 404
    # Les boutons ont disparu des deux écrans.
    detail = auth_client.get(f"/consultations/{cons.id}")
    assert detail.status_code == 200
    assert "Générer l'ordonnance" not in detail.text
    dossier = auth_client.get("/patients/1")
    assert dossier.status_code == 200
    assert "Générer l'ordonnance" not in dossier.text
    # Une ancienne ordonnance liée à la consultation reste visible.
    consult_service.create_prescription(
        db_session, cons, admin,
        [{"label": "Paracétamol 500 mg", "posology": "1 cp x 3/j",
          "duration": "5 jours"}])
    detail = auth_client.get(f"/consultations/{cons.id}")
    assert "Voir l'ordonnance" in detail.text
    assert "Dispenser" not in detail.text


def test_liste_ordonnances(auth_client, db_session):
    """La partie « Ordonnance » liste numéro, patient, date, docteur."""
    prescription = _create_standalone(auth_client, db_session)
    liste = auth_client.get("/ordonnances")
    assert liste.status_code == 200
    assert "Nouvelle ordonnance" in liste.text
    assert "ORD-000001" in liste.text
    assert "Aïcha Diarra" in liste.text
    assert "Dr Test" in liste.text
    assert f'href="/ordonnances/{prescription.id}"' in liste.text


def test_formulaire_nouvelle_ordonnance(auth_client, db_session):
    """Écran de génération : patient, praticien, nom de la clinique pré-rempli."""
    form = auth_client.get("/ordonnances/nouvelle")
    assert form.status_code == 200
    assert 'name="patient_id"' in form.text
    assert 'name="practitioner_id"' in form.text
    assert 'name="clinic_name"' in form.text
    assert 'value="Clinique"' in form.text
    # Plus de saisie de médicaments, de modèles, ni de renouvellement.
    assert "Médicament" not in form.text
    assert "Modèles d'ordonnances" not in form.text
    assert "Renouvellement" not in form.text
    assert "Prochain rendez-vous" not in form.text


def test_ancienne_ordonnance_avec_lignes(auth_client, db_session):
    """Une ancienne ordonnance avec lignes saisies continue de s'afficher."""
    from app.schemas import ConsultationCreate
    from app.services import consultations as consult_service

    admin = db_session.query(User).filter(User.username == "admin").first()
    cons = consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=1, practitioner_id=1, motif="Fièvre"),
        admin,
    )
    prescription = consult_service.create_prescription(
        db_session, cons, admin,
        [{"label": "Paracétamol 500 mg", "dosage": "500 mg",
          "form": "comprimé", "quantity_boxes": 2, "posology": "1 cp",
          "schedule": "Matin, midi et soir", "duration": "7 jours",
          "meal_timing": "apres_repas",
          "instructions": "avec un grand verre d'eau"}],
        advice="Boire beaucoup d'eau.", renewal="renouveler",
        next_appointment_date=None)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert detail.status_code == 200
    assert "Paracétamol 500 mg" in detail.text
    assert "500 mg" in detail.text
    assert "comprimé" in detail.text
    assert "Posologie : 1 cp" in detail.text
    assert 'class="ligne-vide"' not in detail.text
    # Les conseils / le renouvellement ne s'impriment plus sur la feuille.
    assert "Boire beaucoup d'eau" not in detail.text
    assert "À renouveler" not in detail.text


def test_prescription_pdf_is_a5(auth_client, db_session):
    """Le PDF de l'ordonnance est au format A5 (148 × 210 mm)."""
    prescription = _create_standalone(auth_client, db_session)
    response = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content[:4] == b"%PDF"
    # A5 = 148 × 210 mm = 419,53 × 595,28 points.
    match = re.search(rb"/MediaBox \[\s*0\s+0\s+([\d.]+)\s+([\d.]+)\s*\]",
                      response.content)
    assert match is not None
    assert abs(float(match.group(1)) - 419.53) < 0.01
    assert abs(float(match.group(2)) - 595.28) < 0.01


def test_prescription_pdf_sans_qr(auth_client, db_session):
    """Le PDF ne contient plus de QR (aucune image sans logo)."""
    prescription = _create_standalone(auth_client, db_session)
    response = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert response.status_code == 200
    assert b"/Subtype /Image" not in response.content
    assert prescription.number in _pdf_text(response.content)
    assert "ORDONNANCE" in _pdf_text(response.content)


def test_prescription_no_cachet_signature_words(auth_client, db_session):
    """Ni « cachet » ni « signature » sur l'ordonnance (PDF, vue, formulaire)."""
    prescription = _create_standalone(auth_client, db_session)
    pdf = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    text = _pdf_text(pdf.content).lower()
    assert "cachet" not in text
    assert "signature" not in text
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "cachet" not in detail.text.lower()
    assert "signature" not in detail.text.lower()
    form = auth_client.get("/ordonnances/nouvelle")
    assert form.status_code == 200
    assert "cachet" not in form.text.lower()
    assert "signature" not in form.text.lower()


def test_logo_upload_and_header(auth_client, db_session, tmp_path, monkeypatch):
    """Logo téléversé dans Réglages : présent dans les documents PDF,
    sauf sur l'ordonnance (texte seulement, sans logo)."""
    import app.config as app_config
    from app.pdf import clinic_logo_path

    monkeypatch.setattr(app_config, "DATA_DIR", tmp_path)
    prescription = _create_standalone(auth_client, db_session)
    pdf_without_logo = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert pdf_without_logo.status_code == 200
    # Un petit logo PNG rouge 40×40.
    from PIL import Image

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
    assert response.headers["location"] == "/admin"
    assert clinic_logo_path("logo.png") is not None
    served = auth_client.get("/logo")
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"

    # Ordonnance : PAS de logo — le PDF est identique, sans image.
    pdf_with_logo = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert pdf_with_logo.status_code == 200
    assert b"/Subtype /Image" not in pdf_with_logo.content
    assert len(pdf_with_logo.content) == len(pdf_without_logo.content)
    # Facture, certificat, ticket et dossier : aucune autre image sans logo.
    from test_billing import _create_invoice

    invoice = _create_invoice(auth_client, db_session)
    invoice_pdf = auth_client.get(f"/factures/{invoice.id}/pdf")
    assert invoice_pdf.status_code == 200
    assert b"/Subtype /Image" in invoice_pdf.content
    auth_client.post("/certificats", data={
        "csrf_token": csrf_token(auth_client), "patient_id": 1,
        "cert_type": "medical", "content": "Test",
    }, follow_redirects=False)
    cert_pdf = auth_client.get("/certificats/1/pdf")
    assert cert_pdf.status_code == 200
    assert b"/Subtype /Image" in cert_pdf.content
    auth_client.post(f"/factures/{invoice.id}/payer", data={
        "csrf_token": csrf_token(auth_client), "amount": 10000,
        "method": "espece", "idempotency_key": str(uuid.uuid4()),
    })
    db_session.expire_all()
    payment = db_session.query(Payment).first()
    ticket = auth_client.get(
        f"/factures/{invoice.id}/ticket?paiement={payment.id}")
    assert ticket.status_code == 200
    assert b"/Subtype /Image" in ticket.content
    dossier = auth_client.get("/patients/1/dossier.pdf")
    assert dossier.status_code == 200
    assert b"/Subtype /Image" in dossier.content


def test_caissier_cannot_create_prescription(client, db_session):
    """Un caissier ne peut pas créer d'ordonnance."""
    caissier = User(username="caisse", full_name="Caisse",
                    hashed_password=hash_password("Caisse123!"), role="caissier")
    db_session.add(caissier)
    db_session.commit()
    _login(client, "caisse", "Caisse123!")
    response = client.post(
        "/ordonnances/nouvelle",
        data={"csrf_token": csrf_token(client), **_nouvelle_form()},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert db_session.query(Prescription).count() == 0


def test_csrf_on_prescription_form(auth_client, db_session):
    """POST d'ordonnance sans jeton CSRF : refusé (connexion avec
    message « session expirée »), rien n'est créé."""
    response = auth_client.post(
        "/ordonnances/nouvelle", data=_nouvelle_form(),
        follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?erreur=session"
    assert db_session.query(Prescription).count() == 0


def test_patient_obligatoire(auth_client, db_session):
    """La génération sans patient est refusée, rien n'est créé."""
    response = auth_client.post(
        "/ordonnances/nouvelle",
        data={"csrf_token": csrf_token(auth_client),
              "practitioner_id": "1", "clinic_name": "Clinique"},
    )
    assert response.status_code == 200
    assert "patient" in response.text.lower()
    assert db_session.query(Prescription).count() == 0
