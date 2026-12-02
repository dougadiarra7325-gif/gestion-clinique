"""Service Interactions médicamenteuses : table locale, modifiable par l'admin.

La détection est locale (aucun service externe) : les noms sont comparés
en minuscules, par inclusion (le nom du médicament contient le nom de
la table, ou l'inverse).
"""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import DrugInteraction, User
from app.schemas import DrugInteractionCreate

# Les 8 exemples d'interactions de la démo web : ils sont insérés à la
# première ouverture du module quand la table est vide (l'admin peut les
# modifier ou les archiver ensuite). Sans eux, la page Interactions
# démarre vide alors que la démo les montre.
EXEMPLES_INTERACTIONS = [
    ("Warfarine", "Aspirine",
     "Risque hémorragique majoré : éviter l'association sans avis médical."),
    ("Warfarine", "Ibuprofène",
     "Anti-inflammatoire + anticoagulant : risque de saignement digestif."),
    ("Méthotrexate", "Ibuprofène",
     "L'ibuprofène augmente la toxicité du méthotrexate."),
    ("Metformine", "Produit de contraste iodé",
     "Risque d'acidose lactique : arrêter la metformine avant l'examen."),
    ("Ciprofloxacine", "Théophylline",
     "La ciprofloxacine augmente les taux de théophylline (toxicité)."),
    ("Simvastatine", "Clarithromycine",
     "Risque de rhabdomyolyse : association déconseillée."),
    ("Tramadol", "Sertraline",
     "Risque de syndrome sérotoninergique."),
    ("Sildénafil", "Dérivés nitrés",
     "Hypotension sévère possible : association contre-indiquée."),
]


def ensure_exemples_interactions(db: Session) -> int:
    """Insère les 8 exemples si la table est vide. Retourne le nombre ajouté."""
    if db.query(DrugInteraction).filter(
            DrugInteraction.archived.is_(False)).count() > 0:
        return 0
    for med_a, med_b, message in EXEMPLES_INTERACTIONS:
        db.add(DrugInteraction(
            medication_a=med_a, medication_b=med_b, message=message))
    db.commit()
    return len(EXEMPLES_INTERACTIONS)


def list_interactions(db: Session) -> list[DrugInteraction]:
    """Interactions enregistrées (non archivées).

    À la première ouverture, les 8 exemples de la démo sont insérés.
    """
    ensure_exemples_interactions(db)
    return (
        db.query(DrugInteraction)
        .filter(DrugInteraction.archived.is_(False))
        .order_by(DrugInteraction.medication_a, DrugInteraction.medication_b)
        .all()
    )


def create_interaction(db: Session, data: DrugInteractionCreate,
                       user: User) -> DrugInteraction:
    """Ajoute une interaction (paire de médicaments + message d'alerte)."""
    if data.medication_a.strip().lower() == data.medication_b.strip().lower():
        raise ValueError("Les deux médicaments doivent être différents.")
    interaction = DrugInteraction(
        medication_a=data.medication_a.strip(),
        medication_b=data.medication_b.strip(),
        message=data.message.strip(),
        created_by=user.id,
    )
    db.add(interaction)
    db.flush()
    log_action(db, user, "interaction.create", "drug_interaction",
               interaction.id, {})
    db.commit()
    db.refresh(interaction)
    return interaction


def delete_interaction(db: Session, interaction: DrugInteraction, user: User) -> None:
    """Supprime DÉFINITIVEMENT une interaction (v1.0.6, règle finale).

    « Supprimer » ne désactive jamais : la ligne est effacée de la
    base, pas seulement marquée archivée (elle n'alerte donc plus).
    """
    log_action(db, user, "interaction.delete", "drug_interaction",
               interaction.id, {"medicaments":
                                f"{interaction.medication_a} + "
                                f"{interaction.medication_b}"})
    db.delete(interaction)
    db.commit()


def _matches(table_name: str, prescribed_name: str) -> bool:
    """Un nom de la table correspond-il au médicament prescrit ?"""
    a = table_name.strip().lower()
    b = prescribed_name.strip().lower()
    return bool(a) and bool(b) and (a in b or b in a)


def check_interactions(db: Session, medication_names: list[str]) -> list[dict]:
    """Alertes d'interaction pour une liste de médicaments prescrits.

    Retourne une alerte par paire de la table dont les deux médicaments
    figurent dans la liste prescrite.
    """
    interactions = list_interactions(db)
    names = [n.strip() for n in medication_names if n and n.strip()]
    alerts = []
    for interaction in interactions:
        hit_a = next((n for n in names if _matches(interaction.medication_a, n)), None)
        hit_b = next((n for n in names if _matches(interaction.medication_b, n)), None)
        if hit_a and hit_b and hit_a != hit_b:
            alerts.append({
                "medication_a": hit_a,
                "medication_b": hit_b,
                "message": interaction.message,
            })
    return alerts


def interactions_json(db: Session) -> list[dict]:
    """Paires d'interactions au format JSON (pour l'alerte dans le formulaire)."""
    return [{
        "a": i.medication_a, "b": i.medication_b, "message": i.message,
    } for i in list_interactions(db)]
