"""Améliorations 33-42 : clôtures de caisse (38), soins infirmiers (39).

Révision : f4a5b6c7d8e9
Révision précédente : e3f4a5b6c7d8
"""

import sqlalchemy as sa
from alembic import op

revision = "f4a5b6c7d8e9"
down_revision = "e3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cash_closings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("closing_date", sa.Date(), nullable=False, unique=True),
        sa.Column("total", sa.Integer(), nullable=False, default=0),
        sa.Column("payments_count", sa.Integer(), nullable=False, default=0),
        sa.Column("by_method", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_table(
        "nursing_cares",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"),
                  nullable=False),
        sa.Column("care_type", sa.String(30), nullable=False),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, default="a_faire"),
        sa.Column("nurse", sa.String(100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_index("ix_nursing_cares_patient", "nursing_cares", ["patient_id"])
    op.create_index("ix_nursing_cares_date", "nursing_cares", ["scheduled_date"])


def downgrade() -> None:
    op.drop_index("ix_nursing_cares_date", table_name="nursing_cares")
    op.drop_index("ix_nursing_cares_patient", table_name="nursing_cares")
    op.drop_table("nursing_cares")
    op.drop_table("cash_closings")
