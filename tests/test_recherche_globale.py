"""Tests de la barre de recherche globale (en haut, sur toutes les pages).

- La barre est présente dans l'en-tête sur plusieurs pages.
- Une recherche trouve un patient par son nom, son code, son téléphone ;
  une ordonnance par son numéro ; un médicament par son nom ; une facture
  par son numéro ; une consultation par son motif ; un rendez-vous par le
  nom du patient.
- Requête vide : rien. Terme inconnu : « Aucun résultat ».
- Les liens des résultats pointent vers les bonnes pages de détail.
- La page de résultats (Entrée) est en 200 ; la recherche exige la connexion.
"""
from app.models import Patient, User
from test_appointments import _payload
from test_billing import _create_invoice
from test_ordonnance import _create_standalone


def _creer_consultation(auth_client, db_session, motif="Fièvre",
                        diagnosis="Paludisme suspecté"):
    """Crée une consultation pour la patiente de démo ; retourne l'objet."""
    from app.schemas import ConsultationCreate
    from app.services import consultations as consult_service

    admin = db_session.query(User).filter(User.username == "admin").first()
    return consult_service.create_consultation(
        db_session,
        ConsultationCreate(patient_id=1, practitioner_id=1, motif=motif,
                           diagnosis=diagnosis),
        admin,
    )


def test_barre_presente_sur_les_pages(auth_client):
    """La barre de recherche globale est dans l'en-tête de chaque page."""
    for page in ("/", "/patients", "/consultations"):
        response = auth_client.get(page)
        assert response.status_code == 200
        assert 'id="recherche-globale"' in response.text
        assert 'action="/recherche"' in response.text
        assert "Rechercher partout" in response.text


def test_recherche_patient_par_nom(auth_client):
    """La recherche trouve un patient par son nom."""
    response = auth_client.get("/recherche", params={"q": "Aïcha"})
    assert response.status_code == 200
    assert "Aïcha Diarra" in response.text
    assert 'href="/patients/1"' in response.text


def test_recherche_patient_par_code(auth_client, db_session):
    """La recherche trouve un patient par son code."""
    patient = db_session.query(Patient).first()
    response = auth_client.get("/recherche", params={"q": patient.code})
    assert response.status_code == 200
    assert "Aïcha Diarra" in response.text
    assert 'href="/patients/1"' in response.text


def test_recherche_patient_par_telephone(auth_client):
    """La recherche trouve un patient par son téléphone."""
    response = auth_client.get("/recherche", params={"q": "70 11 22 33"})
    assert response.status_code == 200
    assert "Aïcha Diarra" in response.text


def test_recherche_ordonnance_par_numero(auth_client, db_session):
    """La recherche trouve une ordonnance par son numéro ORD-…."""
    prescription = _create_standalone(auth_client, db_session)
    assert prescription.number == "ORD-000001"
    response = auth_client.get("/recherche", params={"q": "ORD-000001"})
    assert response.status_code == 200
    assert "ORD-000001" in response.text
    assert f'href="/ordonnances/{prescription.id}"' in response.text


def test_recherche_medicament_par_nom(auth_client):
    """La recherche trouve un médicament par son nom (DCI)."""
    response = auth_client.get("/recherche", params={"q": "Paracétamol"})
    assert response.status_code == 200
    assert "Paracétamol 500 mg" in response.text
    assert "/pharmacie?q=" in response.text


def test_recherche_facture_par_numero(auth_client, db_session):
    """La recherche trouve une facture par son numéro FAC-…."""
    invoice = _create_invoice(auth_client, db_session)
    assert invoice.number == "FAC-000001"
    response = auth_client.get("/recherche", params={"q": "FAC-000001"})
    assert response.status_code == 200
    assert "FAC-000001" in response.text
    assert f'href="/factures/{invoice.id}"' in response.text


def test_recherche_consultation_par_motif_et_diagnostic(auth_client, db_session):
    """La recherche trouve une consultation par son motif et son diagnostic."""
    consultation = _creer_consultation(auth_client, db_session)
    for terme in ("Fièvre", "Paludisme"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "Fièvre" in response.text
        assert f'href="/consultations/{consultation.id}"' in response.text


def test_recherche_rendez_vous_par_patient(auth_client, db_session):
    """La recherche trouve un rendez-vous par le nom du patient."""
    response = auth_client.post("/rendez-vous", data=_payload(auth_client))
    assert response.status_code == 200
    response = auth_client.get("/recherche", params={"q": "Aïcha"})
    assert response.status_code == 200
    assert "Rendez-vous" in response.text
    assert "/agenda?jour=" in response.text


def test_requete_vide_ne_renvoie_rien(auth_client):
    """Requête vide : aucun résultat, suggestions vides."""
    response = auth_client.get("/recherche", params={"q": ""})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text
    response = auth_client.get("/recherche/suggestions", params={"q": ""})
    assert response.status_code == 200
    assert response.text.strip() == ""


def test_terme_inconnu_aucun_resultat(auth_client):
    """Terme inconnu : message clair « Aucun résultat »."""
    response = auth_client.get("/recherche", params={"q": "zzzintrouvable"})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text
    response = auth_client.get("/recherche/suggestions",
                               params={"q": "zzzintrouvable"})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text


def test_suggestions_en_direct(auth_client):
    """Les suggestions pendant la frappe renvoient les groupes et les liens."""
    response = auth_client.get("/recherche/suggestions", params={"q": "Aïcha"})
    assert response.status_code == 200
    assert "Patients" in response.text
    assert 'href="/patients/1"' in response.text
    assert "Voir tous les résultats" in response.text


def test_recherche_sans_connexion(client):
    """La recherche exige la connexion (redirection vers /login)."""
    response = client.get("/recherche", params={"q": "Aïcha"},
                          follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
