"""Tests des améliorations de la recherche globale (n°1, 3, 4, 5, 6, 7, 8,
9, 10, 11, 12, 15).

1 mot du module, 3 recherches récentes, 4 accents/fautes, 5 date,
6 filtres ?type=, 7 raccourcis action, 8 tri par récent, 9 dossier
patient, 10 médecin, 11 rupture de stock, 12 montant, 15 multi-mots.
"""
import uuid
from datetime import date

from conftest import csrf_token
from test_appointments import _payload
from test_billing import _create_invoice
from test_ordonnance import _create_standalone
from test_recherche_globale import _creer_consultation

from app.models import Medication, Patient
from app.schemas import PatientCreate
from app.services import patients as patients_service


# ---------------------------------------------------------------------------
# n°1 — mot du module
# ---------------------------------------------------------------------------

def test_mot_module_consultation(auth_client, db_session):
    """« consultation » (et « consul ») affiche les consultations seules."""
    consultation = _creer_consultation(auth_client, db_session)
    for terme in ("consultation", "consul", "CONSULTATION"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "Consultations (" in response.text
        assert "Patients (" not in response.text
        assert f'href="/consultations/{consultation.id}"' in response.text


def test_mot_module_patient_et_rdv(auth_client, db_session):
    """« patient » affiche les patients ; « rdv » les rendez-vous."""
    response = auth_client.get("/recherche", params={"q": "patient"})
    assert response.status_code == 200
    assert "Patients (" in response.text
    assert "Consultations (" not in response.text
    response = auth_client.post("/rendez-vous", data=_payload(auth_client))
    assert response.status_code == 200
    response = auth_client.get("/recherche", params={"q": "rdv"})
    assert response.status_code == 200
    assert "Rendez-vous (" in response.text


def test_mot_module_ordonnance(auth_client, db_session):
    """« ordonnance » affiche les ordonnances seules."""
    prescription = _create_standalone(auth_client, db_session)
    response = auth_client.get("/recherche", params={"q": "ordonnance"})
    assert response.status_code == 200
    assert "Ordonnances (" in response.text
    assert f'href="/ordonnances/{prescription.id}"' in response.text


def test_mot_module_avec_contenu(auth_client, db_session):
    """« consultation paludisme » limite aux consultations qui parlent
    de paludisme ; « patient aicha » à la patiente Aïcha."""
    _creer_consultation(auth_client, db_session)
    response = auth_client.get(
        "/recherche", params={"q": "consultation paludisme"})
    assert response.status_code == 200
    assert "Consultations (" in response.text
    assert "Fièvre" in response.text
    response = auth_client.get("/recherche", params={"q": "patient aicha"})
    assert response.status_code == 200
    assert "Patients (" in response.text
    assert "Aïcha Diarra" in response.text


def test_mot_module_lien_voir_tout(auth_client, db_session):
    """Le lien « Voir tout » d'un module pointe vers sa liste."""
    _creer_consultation(auth_client, db_session)
    response = auth_client.get("/recherche", params={"q": "consultation"})
    assert response.status_code == 200
    assert 'href="/consultations"' in response.text


# ---------------------------------------------------------------------------
# n°3 — recherches récentes
# ---------------------------------------------------------------------------

def test_recherches_recentes_enregistrees_et_affichees(auth_client):
    """Les recherches faites sur la page de résultats réapparaissent
    sous la barre (plus récente d'abord), un clic les relance."""
    auth_client.get("/recherche", params={"q": "Aïcha"})
    auth_client.get("/recherche", params={"q": "Paracétamol"})
    response = auth_client.get("/recherche/recentes")
    assert response.status_code == 200
    assert "Recherches récentes" in response.text
    assert "Aïcha" in response.text
    assert "Paracétamol" in response.text
    assert response.text.index("Paracétamol") < response.text.index("Aïcha")
    assert 'href="/recherche?q=Parac%C3%A9tamol"' in response.text


def test_recherches_recentes_vide_pas_enregistree_et_dedoublonnee(auth_client):
    """Requête vide jamais enregistrée ; une requête refaite remonte en
    tête sans se dupliquer."""
    auth_client.get("/recherche", params={"q": ""})
    response = auth_client.get("/recherche/recentes")
    assert response.status_code == 200
    assert response.text.strip() == ""
    auth_client.get("/recherche", params={"q": "Aïcha"})
    auth_client.get("/recherche", params={"q": "Paracétamol"})
    auth_client.get("/recherche", params={"q": "Aïcha"})
    response = auth_client.get("/recherche/recentes")
    assert response.text.count("Aïcha") == 1
    assert response.text.index("Aïcha") < response.text.index("Paracétamol")


def test_recherches_recentes_plafond_huit(auth_client):
    """Au-delà de 8 recherches, seules les 8 plus récentes sont gardées."""
    for i in range(10):
        auth_client.get("/recherche", params={"q": f"Recherche{i}"})
    response = auth_client.get("/recherche/recentes")
    assert response.status_code == 200
    for i in range(2, 10):
        assert f"Recherche{i}" in response.text
    assert "Recherche0" not in response.text
    assert "Recherche1" not in response.text
    assert response.text.index("Recherche9") < response.text.index("Recherche2")


def test_recherches_recentes_exigent_connexion(client):
    """Les recherches récentes exigent la connexion."""
    response = client.get("/recherche/recentes", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


# ---------------------------------------------------------------------------
# n°4 — accents et petites fautes
# ---------------------------------------------------------------------------

def test_tolerance_accents(auth_client):
    """« Aicha » trouve « Aïcha », « paracetamol » trouve « Paracétamol »."""
    response = auth_client.get("/recherche", params={"q": "Aicha"})
    assert response.status_code == 200
    assert "Aïcha Diarra" in response.text
    response = auth_client.get("/recherche", params={"q": "paracetamol"})
    assert response.status_code == 200
    assert "Paracétamol 500 mg" in response.text


def test_tolerance_petites_fautes(auth_client):
    """Une petite faute de frappe sur un nom trouve quand même."""
    response = auth_client.get("/recherche", params={"q": "Aichaa"})
    assert response.status_code == 200
    assert "Aïcha Diarra" in response.text
    response = auth_client.get("/recherche", params={"q": "Paracetamole"})
    assert response.status_code == 200
    assert "Paracétamol 500 mg" in response.text


# ---------------------------------------------------------------------------
# n°5 — recherche par date
# ---------------------------------------------------------------------------

def test_recherche_par_date_aujourd_hui(auth_client, db_session):
    """« aujourd'hui » et « jj/mm » montrent la consultation du jour."""
    consultation = _creer_consultation(auth_client, db_session)
    auj = date.today()
    for terme in ("aujourd'hui", auj.strftime("%d/%m"),
                  auj.strftime("%d/%m/%Y"), auj.isoformat()):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "Fièvre" in response.text
        assert f'href="/consultations/{consultation.id}"' in response.text


def test_recherche_par_date_demain_rien_et_date_invalide(auth_client):
    """« demain » ne montre rien (aucune consultation demain) ; une date
    impossible retombe sur la recherche normale (aucun résultat)."""
    response = auth_client.get("/recherche", params={"q": "demain"})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text
    response = auth_client.get("/recherche", params={"q": "32/13"})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text


# ---------------------------------------------------------------------------
# n°6 — filtres de la page de résultats
# ---------------------------------------------------------------------------

def test_filtres_page_resultats(auth_client, db_session):
    """?type=patients ne montre que les patients, ?type=consultations
    que les consultations ; un type inconnu revient à « Tous »."""
    _creer_consultation(auth_client, db_session)
    response = auth_client.get("/recherche",
                               params={"q": "Aïcha", "type": "patients"})
    assert response.status_code == 200
    assert "Patients (" in response.text
    assert "Consultations (" not in response.text
    response = auth_client.get("/recherche",
                               params={"q": "Aïcha", "type": "consultations"})
    assert response.status_code == 200
    assert "Consultations (" in response.text
    assert "Patients (" not in response.text
    response = auth_client.get("/recherche",
                               params={"q": "Aïcha", "type": "nimporte quoi"})
    assert response.status_code == 200
    assert "Patients (" in response.text
    assert "Consultations (" in response.text


# ---------------------------------------------------------------------------
# n°7 — raccourcis action
# ---------------------------------------------------------------------------

def test_raccourcis_action(auth_client):
    """« nouveau patient », « nouvelle consultation »… proposent
    d'ouvrir directement le formulaire de création."""
    cas = [
        ("nouveau patient", "/patients/nouveau", "Nouveau patient"),
        ("nouvelle consultation", "/consultations/nouveau",
         "Nouvelle consultation"),
        ("nouveau rendez-vous", "/rendez-vous/nouveau",
         "Nouveau rendez-vous"),
        ("nouvelle facture", "/factures/nouvelle", "Nouvelle facture"),
        ("nouvelle ordonnance", "/patients", "Nouvelle ordonnance"),
    ]
    for requete, url, label in cas:
        response = auth_client.get("/recherche/suggestions",
                                   params={"q": requete})
        assert response.status_code == 200
        assert f'href="{url}"' in response.text
        assert label in response.text
    response = auth_client.get("/recherche",
                               params={"q": "nouveau patient"})
    assert response.status_code == 200
    assert "/patients/nouveau" in response.text


# ---------------------------------------------------------------------------
# n°8 — tri par plus récent d'abord
# ---------------------------------------------------------------------------

def test_tri_plus_recent_dabord(auth_client, db_session):
    """Dans chaque groupe, les plus récents apparaissent d'abord."""
    from app.models import User

    admin = db_session.query(User).filter(User.username == "admin").first()
    patients_service.create_patient(
        db_session,
        PatientCreate(first_name="Binta", last_name="Diallo", sex="F"),
        admin,
    )
    db_session.commit()
    response = auth_client.get("/recherche", params={"q": "a"})
    assert response.status_code == 200
    assert response.text.index("Binta Diallo") < response.text.index(
        "Aïcha Diarra")
    _creer_consultation(auth_client, db_session, motif="Fièvre A")
    _creer_consultation(auth_client, db_session, motif="Fièvre B")
    response = auth_client.get("/recherche", params={"q": "Fièvre"})
    assert response.status_code == 200
    assert response.text.index("Fièvre B") < response.text.index("Fièvre A")


# ---------------------------------------------------------------------------
# n°9 — dossier patient (allergies, antécédents)
# ---------------------------------------------------------------------------

def test_recherche_dossier_patient(auth_client, db_session):
    """La recherche trouve dans les allergies et les antécédents du
    dossier patient, même sans accent."""
    patient = db_session.query(Patient).first()
    patient.allergies = "Pénicilline"
    patient.medical_history = "Diabète de type 2"
    db_session.commit()
    for terme in ("pénicilline", "penicilline", "diabète", "Diabete"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "Aïcha Diarra" in response.text
    response = auth_client.get("/recherche", params={"q": "pénicilline"})
    assert "Allergies" in response.text


# ---------------------------------------------------------------------------
# n°10 — recherche par médecin
# ---------------------------------------------------------------------------

def test_recherche_par_medecin(auth_client, db_session):
    """Le nom du docteur montre le médecin et ses consultations."""
    response = auth_client.get("/recherche", params={"q": "Test"})
    assert response.status_code == 200
    assert "Médecins (" in response.text
    assert "Dr Test" in response.text
    assert 'href="/medecins"' in response.text
    consultation = _creer_consultation(auth_client, db_session)
    response = auth_client.get("/recherche", params={"q": "Test"})
    assert response.status_code == 200
    assert "Consultations (" in response.text
    assert f'href="/consultations/{consultation.id}"' in response.text


# ---------------------------------------------------------------------------
# n°11 — rupture de stock
# ---------------------------------------------------------------------------

def _creer_medicament(db_session, nom, quantite, seuil=5):
    med = Medication(name=nom, form="comprimé", dosage="500 mg", price=200,
                     quantity=quantite, alert_threshold=seuil, created_by=1)
    db_session.add(med)
    db_session.commit()
    return med


def test_recherche_rupture(auth_client, db_session):
    """« rupture » et « stock faible » montrent les médicaments à 0 ou
    sous le seuil ; « en rupture » ne montre que ceux à 0."""
    _creer_medicament(db_session, "Amoxicilline 500 mg", 0)
    _creer_medicament(db_session, "Vitamine C 1000 mg", 3)
    for terme in ("rupture", "stock faible"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "Amoxicilline 500 mg" in response.text
        assert "Vitamine C 1000 mg" in response.text
        assert "Paracétamol 500 mg" not in response.text
    response = auth_client.get("/recherche", params={"q": "en rupture"})
    assert response.status_code == 200
    assert "Amoxicilline 500 mg" in response.text
    assert "Vitamine C 1000 mg" in response.text
    assert "Paracétamol 500 mg" not in response.text
    assert "RUPTURE" in response.text


# ---------------------------------------------------------------------------
# n°12 — recherche par montant
# ---------------------------------------------------------------------------

def test_recherche_par_montant(auth_client, db_session):
    """« 10000 » (ou « 10 000 ») montre la facture de 10 000 FCFA ;
    un paiement de 4 000 FCFA est trouvé par « 4000 »."""
    invoice = _create_invoice(auth_client, db_session)
    for terme in ("10000", "10 000", "10000 FCFA"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert "FAC-000001" in response.text
        assert f'href="/factures/{invoice.id}"' in response.text
    auth_client.post(
        f"/factures/{invoice.id}/payer",
        data={"csrf_token": csrf_token(auth_client), "amount": 4000,
              "method": "espece", "idempotency_key": str(uuid.uuid4())},
    )
    response = auth_client.get("/recherche", params={"q": "4000"})
    assert response.status_code == 200
    assert "Paiement de 4 000 FCFA" in response.text
    assert "FAC-000001" in response.text


# ---------------------------------------------------------------------------
# n°15 — recherche multi-mots
# ---------------------------------------------------------------------------

def test_recherche_multi_mots(auth_client, db_session):
    """« Aïcha paludisme » trouve la consultation d'Aïcha pour paludisme
    (chaque mot doit correspondre quelque part, l'ordre n'a pas
    d'importance) ; « Aïcha toux » ne trouve rien."""
    consultation = _creer_consultation(auth_client, db_session)
    for terme in ("Aïcha paludisme", "paludisme aicha", "aicha fievre"):
        response = auth_client.get("/recherche", params={"q": terme})
        assert response.status_code == 200
        assert f'href="/consultations/{consultation.id}"' in response.text
    response = auth_client.get("/recherche", params={"q": "Aïcha toux"})
    assert response.status_code == 200
    assert "Aucun résultat" in response.text
