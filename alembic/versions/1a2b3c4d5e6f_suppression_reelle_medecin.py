"""Suppression réelle d'un médecin + téléphone du praticien (v1.0.6).

Avant, supprimer un médecin ne faisait que le désactiver (praticien +
compte gardés). Désormais la suppression est réelle, comme pour un
patient : le praticien et son compte sont effacés.

Ce qui est GARDÉ (l'historique médical du patient ne se détruit pas) :
- consultations, ordonnances, avis de satisfaction et rendez-vous
  passés : ils restent dans les dossiers des patients, avec le nom du
  médecin gardé en texte (colonne `practitioner_name`) et
  `practitioner_id` mis à NULL ;
- consentements : gardés aussi, nom du médecin gardé en texte.

Ce qui est SUPPRIMÉ avec le médecin : ses rendez-vous à venir
(annulés), ses modèles d'ordonnance, ses congés, ses suivis
récurrents, ses inscriptions en liste d'attente, ses horaires, ses
tâches et ses congés d'employé, ses recherches récentes, et son
compte utilisateur (les lignes de journal qu'il a écrites perdent
leur auteur, comme pour le vidage des données de démo, au lieu de
bloquer la suppression).

La colonne `practitioners.phone` (téléphone du médecin) est ajoutée :
le gabarit Médecins l'affichait déjà (`pr.phone`), toujours vide.

La colonne `actes.archived` est ajoutée (v1.0.6, bouton « Archiver »
des actes + Archives) : un acte archivé quitte la page Actes et va
dans les Archives, d'où on peut le restaurer. La suppression d'un
acte, elle, est DÉFINITIVE (règle finale : « Supprimer » ne désactive
jamais) — la ligne est effacée avec ses tarifs.

Révision : 1a2b3c4d5e6f
Révision précédente : 09b1c2d3e4f5
"""

import sqlalchemy as sa
from alembic import op

revision = "1a2b3c4d5e6f"
down_revision = "09b1c2d3e4f5"
branch_labels = None
depends_on = None

# Tables dont les lignes survivent à la suppression du médecin : le nom
# du médecin y est gardé en texte et practitioner_id devient nullable.
_TABLES_NOM_GARDE = (
    "consultations",
    "prescriptions",
    "appointments",
    "satisfaction_surveys",
    "consents",
)


def upgrade() -> None:
    op.add_column("practitioners",
                  sa.Column("phone", sa.String(30), nullable=True))
    # Téléphone d'un compte (infirmier, admin, réception…) : affiché
    # dans Réglages (Personnel) et modifiable sur « Mon compte » et
    # dans « Comptes ».
    op.add_column("users", sa.Column("phone", sa.String(30), nullable=True))
    for table in _TABLES_NOM_GARDE:
        op.add_column(table, sa.Column("practitioner_name", sa.String(120),
                                       nullable=True))
        with op.batch_alter_table(table, recreate="always") as batch_op:
            batch_op.alter_column(
                "practitioner_id", type_=sa.Integer(),
                existing_type=sa.Integer(), nullable=True)
    # Acte archivé : il quitte la page Actes et va dans les Archives.
    op.add_column("actes", sa.Column(
        "archived", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    # La descente exige qu'aucune ligne n'ait practitioner_id à NULL
    # (aucun médecin supprimé avec de l'historique gardé) : sinon la
    # remise en NOT NULL échoue et la descente doit être faite à la main.
    for table in _TABLES_NOM_GARDE:
        with op.batch_alter_table(table, recreate="always") as batch_op:
            batch_op.alter_column(
                "practitioner_id", type_=sa.Integer(),
                existing_type=sa.Integer(), nullable=False)
        op.drop_column(table, "practitioner_name")
    op.drop_column("actes", "archived")
    op.drop_column("practitioners", "phone")
    op.drop_column("users", "phone")
