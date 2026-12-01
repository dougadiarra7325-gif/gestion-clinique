"""Tests de la refonte ordonnance comme le modèle manuscrit (Bénin).

- Titre « ORDONNANCE » centré, en gras et souligné (vue + PDF A5).
- Ligne « SERVICES : » + spécialité du praticien (pointillée si inconnue).
- Ville en entier + date en toutes lettres, jamais « bko ».
- Nom du docteur en bas à droite (« Dr <nom> ») pour signer au-dessus.
- Numéro ORD-… gardé, QR SUPPRIMÉ ; champ « Ville » dans Réglages.
- Feuille à écrire à la main : lignes vides réglées, pas de médicaments
  saisis ; le nom de la clinique est modifiable à la génération.
"""
import re
from datetime import date

from conftest import csrf_token

from app.models import Practitioner, Prescription, Setting
from app.pdf import MONTH_NAMES, doctor_display_name, format_date_fr_long
from test_ordonnance import _create_standalone, _nouvelle_form, _pdf_text


def _pdf_texte(content: bytes) -> str:
    """Texte du PDF avec les séquences octales décodées (\\351 -> é).

    Reportlab écrit les caractères non ASCII en octal dans les flux
    (ex. « N\\260 d'ordre » pour « N° d'ordre ») : il faut les décoder
    pour retrouver « Médecine générale » ou « décembre ».
    """
    texte = _pdf_text(content)

    def _octal(match):
        return chr(int(match.group(1), 8))

    texte = re.sub(r"\\([0-7]{3})", _octal, texte)
    return (texte.replace("\\(", "(").replace("\\)", ")")
            .replace("\\\\", "\\"))


def test_detail_titre_ordonnance_centre_souligne(auth_client, db_session):
    """Vue : titre ORDONNANCE centré, gras, souligné ; SERVICES ; docteur."""
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert detail.status_code == 200
    assert re.search(
        r'<h1 class="[^"]*text-center[^"]*underline[^"]*">ORDONNANCE</h1>',
        detail.text)
    assert "Ordonnance médicale" not in detail.text
    assert "SERVICES :" in detail.text
    assert "Médecine générale" in detail.text
    # Numéro petit sous le titre, pas de QR.
    assert "N° ORD-000001" in detail.text
    assert "QR de vérification" not in detail.text
    assert "data:image/png;base64" not in detail.text
    # Une seule image de logo (aucune ici : pas de logo configuré).
    assert detail.text.count('src="/logo"') == 0
    # Huit lignes vides réglées pour écrire à la main, rien d'autre.
    assert detail.text.count('class="ligne-vide"') == 8
    assert "Paracétamol" not in detail.text
    assert "Conseils" not in detail.text
    assert "Renouvellement" not in detail.text
    assert "Dispenser" not in detail.text
    # Nom du docteur en bas à droite, pour signer au-dessus.
    assert "Dr Test" in detail.text
    assert "Prescripteur" not in detail.text


def test_pdf_titre_services_ville_docteur(auth_client, db_session):
    """PDF : ORDONNANCE, SERVICES, ville en entier, date longue, docteur."""
    prescription = _create_standalone(auth_client, db_session)
    response = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert response.status_code == 200
    # Plus de QR : aucune image embarquée sans logo.
    assert b"/Subtype /Image" not in response.content
    text = _pdf_texte(response.content)
    assert "ORDONNANCE" in text
    assert "Ordonnance médicale" not in text
    assert "SERVICES" in text
    assert "Médecine générale" in text
    assert "ORD-000001" in text
    assert "Dr Test" in text
    # Ville en entier + date en toutes lettres.
    assert "Bamako" in text
    assert "bko" not in text.lower()
    mois = MONTH_NAMES[prescription.created_at.month]
    assert (f"{prescription.created_at.day} {mois} "
            f"{prescription.created_at.year}") in text
    assert "cachet" not in text.lower()
    assert "signature" not in text.lower()
    # Feuille à écrire à la main : rien de saisi sur la feuille.
    assert "Paracétamol" not in text
    assert "Posologie" not in text
    assert "Conseils" not in text
    assert "Renouvellement" not in text
    assert "Prochain rendez-vous" not in text


def test_ville_bko_devient_bamako(auth_client, db_session):
    """Une ville « bko » enregistrée s'affiche « Bamako », jamais « bko »."""
    db_session.add(Setting(key="clinic_city", value="bko", created_by=1))
    db_session.commit()
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "Bamako" in detail.text
    assert "bko" not in detail.text.lower()
    pdf = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    text = _pdf_texte(pdf.content)
    assert "Bamako" in text
    assert "bko" not in text.lower()


def test_ville_deduite_de_adresse(auth_client, db_session):
    """Sans ville configurée, elle est déduite de l'adresse."""
    db_session.add(Setting(
        key="clinic_address", value="Hamdallaye ACI 2000, Ségou",
        created_by=1))
    db_session.commit()
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "Ségou" in detail.text


def test_champ_ville_dans_reglages(auth_client, db_session):
    """Le champ « Ville » existe dans Réglages et s'enregistre."""
    page = auth_client.get("/admin")
    assert page.status_code == 200
    assert 'name="clinic_city"' in page.text
    response = auth_client.post(
        "/admin/parametres",
        data={"csrf_token": csrf_token(auth_client),
              "clinic_name": "Clinique Test", "clinic_phone": "",
              "clinic_address": "", "clinic_city": "Kati"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    db_session.expire_all()
    ville = db_session.query(Setting).filter(
        Setting.key == "clinic_city").first()
    assert ville is not None and ville.value == "Kati"
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "Kati" in detail.text


def test_services_pointilles_sans_specialite(auth_client, db_session):
    """Sans spécialité, la ligne SERVICES reste pointillée et vide."""
    praticien = db_session.query(Practitioner).first()
    praticien.speciality = ""
    db_session.commit()
    prescription = _create_standalone(auth_client, db_session)
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "SERVICES :" in detail.text
    assert ".............................." in detail.text


def test_doctor_display_name():
    """« Dr » ajouté une seule fois, jamais doublé."""
    assert doctor_display_name("Aminata Diallo") == "Dr Aminata Diallo"
    assert doctor_display_name("Dr Test") == "Dr Test"
    assert doctor_display_name("dr. Test") == "dr. Test"
    assert doctor_display_name("Docteur Diallo") == "Dr Diallo"
    assert doctor_display_name(None) is None
    assert doctor_display_name("  ") is None


def test_format_date_fr_long():
    """Date en toutes lettres, jour sans zéro devant."""
    assert format_date_fr_long(date(2026, 12, 1)) == "1 décembre 2026"
    assert format_date_fr_long(date(2026, 1, 9)) == "9 janvier 2026"
    assert format_date_fr_long(None) == ""


def test_nom_clinique_prefill(auth_client, db_session):
    """Le nom de la clinique est pré-rempli avec celui de Réglages."""
    db_session.add(Setting(key="clinic_name",
                           value="Clinique Sainte-Marie", created_by=1))
    db_session.commit()
    form = auth_client.get("/ordonnances/nouvelle")
    assert form.status_code == 200
    assert 'value="Clinique Sainte-Marie"' in form.text


def test_nom_clinique_modifie_a_la_generation(auth_client, db_session):
    """Le nom modifié à la génération est utilisé sur la feuille (vue + PDF)."""
    db_session.add(Setting(key="clinic_name",
                           value="Clinique Sainte-Marie", created_by=1))
    db_session.commit()
    prescription = _create_standalone(
        auth_client, db_session, clinic_name="Clinique Espoir")
    assert prescription.clinic_name == "Clinique Espoir"
    detail = auth_client.get(f"/ordonnances/{prescription.id}")
    assert "Clinique Espoir" in detail.text
    # Dans la feuille elle-même, pas le nom de Réglages (la barre latérale
    # de l'appli, elle, garde le nom de Réglages).
    feuille = detail.text.split('id="ordonnance"', 1)[1]
    assert "Clinique Espoir" in feuille
    assert "Clinique Sainte-Marie" not in feuille
    pdf = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    text = _pdf_texte(pdf.content)
    assert "Clinique Espoir" in text
    assert "Clinique Sainte-Marie" not in text


def test_nom_clinique_modifie_ne_change_pas_reglages(auth_client, db_session):
    """Changer le nom à la génération ne touche pas à Réglages."""
    db_session.add(Setting(key="clinic_name",
                           value="Clinique Sainte-Marie", created_by=1))
    db_session.commit()
    _create_standalone(auth_client, db_session, clinic_name="Clinique Espoir")
    db_session.expire_all()
    reglage = db_session.query(Setting).filter(
        Setting.key == "clinic_name").first()
    assert reglage is not None and reglage.value == "Clinique Sainte-Marie"
    # La génération suivante est de nouveau pré-remplie avec Réglages.
    form = auth_client.get("/ordonnances/nouvelle")
    assert 'value="Clinique Sainte-Marie"' in form.text


def test_menu_ordonnance_sans_modeles(auth_client, db_session):
    """Le menu a « Ordonnance » (premier niveau) et plus « Modèles »."""
    page = auth_client.get("/ordonnances")
    assert page.status_code == 200
    assert 'href="/ordonnances"' in page.text
    assert "Modèles d'ordonnances" not in page.text
    assert 'href="/ordonnances/modeles"' not in page.text


def test_ancienne_ordonnance_pdf_lignes(auth_client, db_session):
    """Le PDF d'une ancienne ordonnance montre toujours ses lignes saisies."""
    from app.schemas import ConsultationCreate
    from app.services import consultations as consult_service
    from app.models import User

    admin = db_session.query(User).filter(User.username == "admin").first()
    cons = consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=1, practitioner_id=1, motif="Fièvre"),
        admin,
    )
    prescription = consult_service.create_prescription(
        db_session, cons, admin,
        [{"label": "Amoxicilline 500 mg", "dosage": "500 mg",
          "form": "gélule", "posology": "1 gélule x 3/j",
          "duration": "7 jours"}])
    response = auth_client.get(f"/ordonnances/{prescription.id}/pdf")
    assert response.status_code == 200
    text = _pdf_texte(response.content)
    assert "Amoxicilline 500 mg" in text
    assert "1 gélule x 3/j" in text
    assert "ORD-000001" in text
    assert "Dr Test" in text
