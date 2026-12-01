"""Tests des 8 exemples d'interactions médicamenteuses (v1.0.3).

La démo web montre 8 exemples d'interactions (Warfarine + Aspirine…).
Ils sont insérés à la première ouverture du module quand la table est
vide — sinon la page Interactions démarre vide alors que la démo les
montre. Un deuxième appel ne crée pas de doublons, et si la table
contient déjà des interactions (saisies par l'admin), rien n'est ajouté.
"""
from app.models import DrugInteraction
from app.services import interactions as interactions_service


def test_exemples_insere_sur_table_vide(db_session):
    """Table vide : les 8 exemples de la démo sont insérés."""
    assert db_session.query(DrugInteraction).count() == 0
    interactions = interactions_service.list_interactions(db_session)
    assert len(interactions) == 8
    paires = {(i.medication_a, i.medication_b) for i in interactions}
    assert ("Warfarine", "Aspirine") in paires
    assert ("Warfarine", "Ibuprofène") in paires
    assert ("Méthotrexate", "Ibuprofène") in paires
    assert ("Metformine", "Produit de contraste iodé") in paires
    assert ("Ciprofloxacine", "Théophylline") in paires
    assert ("Simvastatine", "Clarithromycine") in paires
    assert ("Tramadol", "Sertraline") in paires
    assert ("Sildénafil", "Dérivés nitrés") in paires


def test_exemples_pas_de_doublon(db_session):
    """Deux ouvertures du module : toujours 8 exemples, pas de doublons."""
    interactions_service.list_interactions(db_session)
    interactions = interactions_service.list_interactions(db_session)
    assert len(interactions) == 8
    assert db_session.query(DrugInteraction).count() == 8


def test_exemples_pas_si_table_non_vide(db_session):
    """Si l'admin a déjà saisi une interaction, on n'ajoute rien."""
    db_session.add(DrugInteraction(
        medication_a="Amoxicilline", medication_b="Allopurinol",
        message="Risque d'éruption cutanée."))
    db_session.commit()
    interactions = interactions_service.list_interactions(db_session)
    assert len(interactions) == 1
    assert interactions[0].medication_a == "Amoxicilline"
