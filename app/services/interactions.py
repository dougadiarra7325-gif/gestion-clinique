"""Service Interactions médicamenteuses : table locale, modifiable par l'admin.

La détection est locale (aucun service externe) : les noms sont comparés
en minuscules, par inclusion (le nom du médicament contient le nom de
la table, ou l'inverse).
"""
from sqlalchemy.orm import Session

from app.audit import log_action
from app.models import DrugInteraction, User
from app.schemas import DrugInteractionCreate


def list_interactions(db: Session) -> list[DrugInteraction]:
    """Interactions enregistrées (non archivées)."""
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
    """Archive une interaction (elle n'alerte plus)."""
    interaction.archived = True
    log_action(db, user, "interaction.delete", "drug_interaction",
               interaction.id, {})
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
