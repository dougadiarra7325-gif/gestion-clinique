"""Améliorations 43/44/48 : consentements (43), liste d'attente (44), forfaits (48).

Révision : a1b2c3d4e5f6
Révision précédente : f4a5b6c7d8e9
"""

import sqlalchemy as sa
from alembic import op

revision = "a1b2c3d4e5f6"
down_revision = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "consents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"),
                  nullable=False),
        sa.Column("practitioner_id", sa.Integer(),
                  sa.ForeignKey("practitioners.id"), nullable=True),
        sa.Column("consultation_id", sa.Integer(),
                  sa.ForeignKey("consultations.id"), nullable=True),
        sa.Column("act_type", sa.String(200), nullable=False),
        sa.Column("consent_text", sa.Text(), nullable=False),
        sa.Column("signer_name", sa.String(100), nullable=False),
        sa.Column("signed_at", sa.Date(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_table(
        "waiting_list",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"),
                  nullable=False),
        sa.Column("practitioner_id", sa.Integer(),
                  sa.ForeignKey("practitioners.id"), nullable=False),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("desired_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, default="en_attente"),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_index("ix_waiting_list_practitioner", "waiting_list",
                    ["practitioner_id"])
    op.create_table(
        "packages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("consultations_included", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("patient_id", sa.Integer(), sa.ForeignKey("patients.id"),
                  nullable=False),
        sa.Column("package_id", sa.Integer(), sa.ForeignKey("packages.id"),
                  nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("consultations_used", sa.Integer(), nullable=False, default=0),
        sa.Column("status", sa.String(20), nullable=False, default="active"),
        sa.Column("archived", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
    )
    op.create_index("ix_subscriptions_patient", "subscriptions", ["patient_id"])
    op.add_column("consultations",
                  sa.Column("covered_by_package", sa.Boolean(), default=False,
                            nullable=False))
    # Colonne vers l'abonnement (sans contrainte physique : voir
    # e3f4a5b6c7d8 — la clé étrangère reste déclarée au niveau ORM).
    op.add_column("consultations",
                  sa.Column("subscription_id", sa.Integer(), nullable=True))
    op.add_column("invoices",
                  sa.Column("covered_by_package", sa.Boolean(), default=False,
                            nullable=False))


def downgrade() -> None:
    op.drop_column("invoices", "covered_by_package")
    op.drop_column("consultations", "subscription_id")
    op.drop_column("consultations", "covered_by_package")
    op.drop_index("ix_subscriptions_patient", table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_table("packages")
    op.drop_index("ix_waiting_list_practitioner", table_name="waiting_list")
    op.drop_table("waiting_list")
    op.drop_table("consents")
