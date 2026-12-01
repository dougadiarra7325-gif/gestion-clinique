"""Sexe du patient : « Enfant (garçon) » et « Enfant (fille) ».

La colonne patients.sex passe de String(1) à String(2) pour accueillir
les deux nouvelles valeurs « EG » (Enfant garçon) et « EF » (Enfant fille),
à côté de « M » (Homme) et « F » (Femme). Élargissement non destructif :
aucune donnée existante n'est modifiée ni supprimée.

Révision : f6a7b8c9d0e1
Révision précédente : e5f6a7b8c9d0
"""

import sqlalchemy as sa
from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("patients", recreate="always") as batch_op:
        batch_op.alter_column("sex", type_=sa.String(2),
                              existing_type=sa.String(1))


def downgrade() -> None:
    with op.batch_alter_table("patients", recreate="always") as batch_op:
        batch_op.alter_column("sex", type_=sa.String(1),
                              existing_type=sa.String(2))
