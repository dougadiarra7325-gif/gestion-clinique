"""Refonte ordonnance modèle Mali (A5) : numéro ORD-…, conseils, renouvellement,
prochain RDV, nouvelles lignes détaillées (dosage, forme, boîtes, horaire,
avant/après repas) ; l'ordonnance peut désormais exister sans consultation
(création à part depuis le dossier patient).

Toutes les modifications de la table prescriptions passent par le batch mode
SQLite (recréation de la table) : SQLite refuse l'ajout d'une contrainte
UNIQUE par ALTER, et la contrainte ne peut donc pas être ajoutée après coup.

Révision : c5d6e7f8a9b0
Révision précédente : b2c3d4e5f6a7
"""

import sqlalchemy as sa
from alembic import op

revision = "c5d6e7f8a9b0"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nouveaux champs de l'ordonnance + consultation nullable + numéro unique,
    # en une seule recréation de table (batch mode SQLite).
    with op.batch_alter_table("prescriptions", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("number", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("advice", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("renewal", sa.String(20), nullable=True))
        batch_op.add_column(
            sa.Column("next_appointment_date", sa.Date(), nullable=True)
        )
        # L'ordonnance à part n'a pas de consultation : la colonne devient nullable.
        batch_op.alter_column("consultation_id", nullable=True)
        batch_op.create_unique_constraint(
            "uq_prescriptions_number", ["number"]
        )
    # Nouveaux champs des lignes d'ordonnance (structure modèle Mali).
    op.add_column("prescription_lines", sa.Column("dosage", sa.String(50), nullable=True))
    op.add_column("prescription_lines", sa.Column("form", sa.String(50), nullable=True))
    op.add_column(
        "prescription_lines", sa.Column("quantity_boxes", sa.Integer(), nullable=True)
    )
    op.add_column(
        "prescription_lines", sa.Column("schedule", sa.String(100), nullable=True)
    )
    op.add_column(
        "prescription_lines", sa.Column("meal_timing", sa.String(20), nullable=True)
    )
    # Numérotation des ordonnances existantes (ordre de création).
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id FROM prescriptions ORDER BY id")
    ).fetchall()
    for i, (prescription_id,) in enumerate(rows, start=1):
        conn.execute(
            sa.text("UPDATE prescriptions SET number = :num WHERE id = :id"),
            {"num": f"ORD-{i:06d}", "id": prescription_id},
        )


def downgrade() -> None:
    with op.batch_alter_table("prescriptions", recreate="always") as batch_op:
        batch_op.drop_constraint("uq_prescriptions_number", type_="unique")
        batch_op.alter_column("consultation_id", nullable=False)
        batch_op.drop_column("next_appointment_date")
        batch_op.drop_column("renewal")
        batch_op.drop_column("advice")
        batch_op.drop_column("number")
    op.drop_column("prescription_lines", "meal_timing")
    op.drop_column("prescription_lines", "schedule")
    op.drop_column("prescription_lines", "quantity_boxes")
    op.drop_column("prescription_lines", "form")
    op.drop_column("prescription_lines", "dosage")
