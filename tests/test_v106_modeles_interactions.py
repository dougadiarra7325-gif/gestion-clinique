"""v1.0.6, règle finale : les boutons « Supprimer » des modèles
d'ordonnance et des interactions médicamenteuses suppriment
DÉFINITIVEMENT (en v1.0.5, ils ne faisaient qu'archiver).

- Modèle : admin via la confirmation en deux étapes
  /supprimer/modele/{id} ; médecin via le formulaire direct pour ses
  propres modèles (son seul parcours, l'admin seul passe par la
  confirmation). Dans les deux cas la ligne disparaît de la base et
  une ligne « template.supprimer » est journalisée.
- Interaction : admin via /supprimer/interaction/{id} ; la ligne
  disparaît de la base, journal « interaction.delete ».
"""
from tests.conftest import csrf_token

from app.models import (
    AuditLog, DrugInteraction, Practitioner, PrescriptionTemplate, User,
)


def _journal(db_session, action):
    entree = db_session.query(AuditLog).filter(
        AuditLog.action == action).order_by(AuditLog.id.desc()).first()
    assert entree is not None, f"aucune ligne de journal {action}"
    return entree


def _modele(db_session, nom="Paludisme simple"):
    praticien = db_session.query(Practitioner).first()
    modele = PrescriptionTemplate(
        practitioner_id=praticien.id, name=nom,
        lines_json='[{"label": "Paracétamol", "posology": "1 cp x 3/j"}]',
        created_by=1,
    )
    db_session.add(modele)
    db_session.commit()
    return modele


def _interaction(db_session):
    interaction = DrugInteraction(
        medication_a="Aspirine", medication_b="Warfarine",
        message="Risque hémorragique majoré.", created_by=1,
    )
    db_session.add(interaction)
    db_session.commit()
    return interaction


def _medecin_client(client):
    response = client.post("/login", data={
        "username": "dr.test", "password": "Medecin123!"})
    assert response.status_code == 200
    return client


# ------------------------------------------------------------------ Modèles
def test_modele_supprime_definitivement_par_admin(db_session, auth_client):
    """Admin : confirmation en deux étapes, puis la ligne n'existe plus."""
    modele = _modele(db_session)
    page = auth_client.get(f"/supprimer/modele/{modele.id}")
    assert page.status_code == 200
    assert "Paludisme simple" in page.text
    assert "Supprimer" in page.text
    assert "ordonnance" in page.text.lower()
    reponse = auth_client.post(
        f"/supprimer/modele/{modele.id}",
        data={"csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert reponse.status_code == 303
    db_session.expire_all()
    assert db_session.get(PrescriptionTemplate, modele.id) is None
    assert db_session.query(PrescriptionTemplate).filter(
        PrescriptionTemplate.name == "Paludisme simple").count() == 0
    _journal(db_session, "template.supprimer")


def test_modele_supprime_definitivement_par_medecin_propre(
        db_session, client):
    """Médecin : son propre modèle disparaît vraiment (pas d'archivage)."""
    modele = _modele(db_session)
    medecin = _medecin_client(client)
    reponse = medecin.post(
        f"/ordonnances/modeles/{modele.id}/supprimer",
        data={"csrf_token": csrf_token(medecin)}, follow_redirects=False)
    assert reponse.status_code == 303
    db_session.expire_all()
    assert db_session.get(PrescriptionTemplate, modele.id) is None
    _journal(db_session, "template.supprimer")


def test_modele_medecin_ne_supprime_pas_celui_d_un_autre(
        db_session, auth_client, client):
    """Un médecin ne peut pas supprimer le modèle d'un autre médecin."""
    autre = auth_client.post(
        "/medecins/nouveau",
        data={"csrf_token": csrf_token(auth_client),
              "full_name": "Mariam Traoré", "username": "dr.traore",
              "email": "", "phone": "", "speciality": "Pédiatrie",
              "order_number": "", "temp_password": "Temporaire1!"},
        follow_redirects=False)
    assert autre.status_code == 200
    db_session.expire_all()
    praticien = db_session.query(Practitioner).filter(
        Practitioner.user.has(User.username == "dr.traore")).first()
    modele = PrescriptionTemplate(
        practitioner_id=praticien.id, name="Modèle de Mariam",
        lines_json='[{"label": "Amoxicilline"}]', created_by=1)
    db_session.add(modele)
    db_session.commit()
    medecin = _medecin_client(client)  # dr.test, pas dr.traore
    reponse = medecin.post(
        f"/ordonnances/modeles/{modele.id}/supprimer",
        data={"csrf_token": csrf_token(medecin)}, follow_redirects=False)
    assert reponse.status_code == 303
    db_session.expire_all()
    assert db_session.get(PrescriptionTemplate, modele.id) is not None


def test_modele_bouton_supprimer_confirmation_admin(db_session, auth_client):
    """La page Modèles propose le lien de confirmation à l'admin."""
    _modele(db_session)
    page = auth_client.get("/ordonnances/modeles")
    assert page.status_code == 200
    assert "/supprimer/modele/" in page.text


# ------------------------------------------------------------------ Interactions
def test_interaction_supprimee_definitivement_par_admin(
        db_session, auth_client):
    """Admin : confirmation en deux étapes, puis la ligne n'existe plus."""
    interaction = _interaction(db_session)
    page = auth_client.get(f"/supprimer/interaction/{interaction.id}")
    assert page.status_code == 200
    assert "Aspirine" in page.text
    assert "Warfarine" in page.text
    reponse = auth_client.post(
        f"/supprimer/interaction/{interaction.id}",
        data={"csrf_token": csrf_token(auth_client)}, follow_redirects=False)
    assert reponse.status_code == 303
    db_session.expire_all()
    assert db_session.get(DrugInteraction, interaction.id) is None
    assert db_session.query(DrugInteraction).filter(
        DrugInteraction.medication_a == "Aspirine").count() == 0
    _journal(db_session, "interaction.delete")


def test_interaction_bouton_supprimer_confirmation_admin(
        db_session, auth_client):
    """La page Interactions propose le lien de confirmation à l'admin."""
    _interaction(db_session)
    page = auth_client.get("/interactions")
    assert page.status_code == 200
    assert "/supprimer/interaction/" in page.text


def test_interaction_suppression_non_admin_refusee(db_session, client):
    """Un médecin ne peut pas supprimer une interaction : redirigé vers
    « / » (le gestionnaire d'erreurs convertit le 403 en redirection),
    rien n'est supprimé."""
    interaction = _interaction(db_session)
    medecin = _medecin_client(client)
    reponse = medecin.post(
        f"/supprimer/interaction/{interaction.id}",
        data={"csrf_token": csrf_token(medecin)}, follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/"
    db_session.expire_all()
    assert db_session.get(DrugInteraction, interaction.id) is not None
