"""Ordonnance : nom de la clinique enregistré à la génération.

Colonne prescriptions.clinic_name : le nom choisi sur l'écran de
génération (pré-rempli avec celui de Réglages, modifiable sur place),
utilisé dans la vue et le PDF (et les réimpressions). Sans valeur
(anciennes ordonnances), c'est le nom de Réglages qui s'affiche.
Révision : e5f6a7b8c9d0
Révision précédente : d4e5f6a7b8c9 (tête : recherches récentes)
"""

import sqlalchemy as sa
from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("prescriptions",
                  sa.Column("clinic_name", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("prescriptions", "clinic_name")
