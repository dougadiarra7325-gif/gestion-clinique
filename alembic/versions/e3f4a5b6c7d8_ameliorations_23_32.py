"""Améliorations 23-32 : certificats médicaux, assurances conventionnées,
lots de médicaments (premier périmé premier sorti), visites à domicile,
urgences en salle d'attente.

Revision ID: e3f4a5b6c7d8
Revises: c4d5e6f7a8b9
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3f4a5b6c7d8'
down_revision: Union[str, Sequence[str], None] = 'c4d5e6f7a8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_table(name, *columns, **kwargs):
    """Crée une table avec les champs communs (id, dates, created_by)."""
    op.create_table(
        name,
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.Column('created_by', sa.Integer(), nullable=True),
        *columns,
        sa.ForeignKeyConstraint(['created_by'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        **kwargs,
    )


def upgrade() -> None:
    """Crée les nouvelles tables et ajoute les nouvelles colonnes."""
    # Colonnes ajoutées aux tables existantes.
    op.add_column('appointments', sa.Column(
        'is_home_visit', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('appointments', sa.Column(
        'home_address', sa.Text(), nullable=True))
    op.add_column('appointments', sa.Column(
        'travel_fee', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('appointments', sa.Column(
        'is_urgent', sa.Boolean(), nullable=False, server_default=sa.false()))

    _create_table(
        'certificates',
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('consultation_id', sa.Integer(), nullable=True),
        sa.Column('cert_type', sa.String(length=30), nullable=False),
        sa.Column('days', sa.Integer(), nullable=True),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id']),
        sa.ForeignKeyConstraint(['consultation_id'], ['consultations.id']),
    )
    _create_table(
        'insurances',
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint('name', name='uq_insurances_name'),
    )
    _create_table(
        'insurance_rates',
        sa.Column('insurance_id', sa.Integer(), nullable=False),
        sa.Column('acte_id', sa.Integer(), nullable=False),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['insurance_id'], ['insurances.id']),
        sa.ForeignKeyConstraint(['acte_id'], ['actes.id']),
        sa.UniqueConstraint('insurance_id', 'acte_id',
                            name='uq_insurance_rates_pair'),
    )
    _create_table(
        'medication_lots',
        sa.Column('medication_id', sa.Integer(), nullable=False),
        sa.Column('batch', sa.String(length=50), nullable=True),
        sa.Column('expiry_date', sa.Date(), nullable=True),
        sa.Column('quantity', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['medication_id'], ['medications.id']),
    )
    # Colonne vers l'assurance (sans contrainte physique : SQLite
    # n'accepte pas d'ajouter une clé étrangère par ALTER, et le mode
    # batch exige des noms que les contraintes initiales n'ont pas.
    # La clé étrangère reste déclarée au niveau ORM dans models.py).
    op.add_column('invoices', sa.Column(
        'insurance_id', sa.Integer(), nullable=True))


def downgrade() -> None:
    """Supprime les tables et colonnes ajoutées."""
    for table in (
        'medication_lots', 'insurance_rates', 'insurances', 'certificates',
    ):
        op.drop_table(table)
    op.drop_column('invoices', 'insurance_id')
    op.drop_column('appointments', 'is_urgent')
    op.drop_column('appointments', 'travel_fee')
    op.drop_column('appointments', 'home_address')
    op.drop_column('appointments', 'is_home_visit')
