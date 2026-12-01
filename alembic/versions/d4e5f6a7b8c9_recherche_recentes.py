"""Recherches récentes de la barre de recherche globale (amélioration n°3).

Table recherches_recentes : une ligne par (utilisateur, requête).
Révision : d4e5f6a7b8c9
Révision précédente : c5d6e7f8a9b0 (tête : refonte ordonnance Mali A5)
"""

import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c5d6e7f8a9b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recherches_recentes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(),
                  sa.ForeignKey("users.id"), nullable=False),
        sa.Column("requete", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_index("ix_recherches_recentes_user",
                    "recherches_recentes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_recherches_recentes_user",
                  table_name="recherches_recentes")
    op.drop_table("recherches_recentes")
