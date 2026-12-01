"""Améliorations 55/62 : interactions médicamenteuses (55), satisfaction (62).

Révision : b2c3d4e5f6a7
Révision précédente : a1b2c3d4e5f6
"""

import sqlalchemy as sa
from alembic import op

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drug_interactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("medication_a", sa.String(100), nullable=False),
        sa.Column("medication_b", sa.String(100), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_table(
        "satisfaction_surveys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("consultation_id", sa.Integer(),
                  sa.ForeignKey("consultations.id"), nullable=False, unique=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"),
                  nullable=False),
        sa.Column("practitioner_id", sa.Integer(),
                  sa.ForeignKey("practitioners.id"), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_index("ix_satisfaction_practitioner", "satisfaction_surveys",
                    ["practitioner_id"])


def downgrade() -> None:
    op.drop_index("ix_satisfaction_practitioner", table_name="satisfaction_surveys")
    op.drop_table("satisfaction_surveys")
    op.drop_table("drug_interactions")
