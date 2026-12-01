"""Améliorations 20 : actes, hospitalisation, laboratoire, modèles
d'ordonnances, vaccinations, RDV récurrents, fournisseurs, charges,
congés praticiens + péremption médicaments + prise en charge assurance.

Revision ID: c4d5e6f7a8b9
Revises: 9f2c41d7a8e1
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4d5e6f7a8b9'
down_revision: Union[str, Sequence[str], None] = '9f2c41d7a8e1'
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
    op.add_column('medications', sa.Column('expiry_date', sa.Date(), nullable=True))
    op.add_column('invoices', sa.Column('insurance_name', sa.String(length=100), nullable=True))
    op.add_column(
        'invoices',
        sa.Column('insurance_amount', sa.Integer(), nullable=False,
                  server_default='0'),
    )

    _create_table(
        'actes',
        sa.Column('label', sa.String(length=200), nullable=False),
        sa.Column('category', sa.String(length=100), nullable=True),
        sa.Column('price', sa.Integer(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    _create_table(
        'admissions',
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('room', sa.String(length=50), nullable=False),
        sa.Column('bed', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False,
                  server_default='admis'),
        sa.Column('admitted_at', sa.DateTime(), nullable=False),
        sa.Column('discharged_at', sa.DateTime(), nullable=True),
        sa.Column('reason', sa.String(length=300), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id']),
    )
    _create_table(
        'lab_requests',
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('consultation_id', sa.Integer(), nullable=True),
        sa.Column('test_name', sa.String(length=200), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False,
                  server_default='demandee'),
        sa.Column('result', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id']),
        sa.ForeignKeyConstraint(['consultation_id'], ['consultations.id']),
    )
    _create_table(
        'prescription_templates',
        sa.Column('practitioner_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('lines_json', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['practitioner_id'], ['practitioners.id']),
    )
    _create_table(
        'vaccinations',
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('vaccine', sa.String(length=200), nullable=False),
        sa.Column('dose', sa.String(length=100), nullable=True),
        sa.Column('date_given', sa.Date(), nullable=True),
        sa.Column('next_due', sa.Date(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id']),
    )
    _create_table(
        'recurring_appointments',
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('practitioner_id', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=200), nullable=True),
        sa.Column('frequency_days', sa.Integer(), nullable=False),
        sa.Column('next_at', sa.DateTime(), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id']),
        sa.ForeignKeyConstraint(['practitioner_id'], ['practitioners.id']),
    )
    _create_table(
        'suppliers',
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('phone', sa.String(length=30), nullable=True),
        sa.Column('email', sa.String(length=120), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    _create_table(
        'supplier_orders',
        sa.Column('supplier_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False,
                  server_default='commandee'),
        sa.Column('total', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id']),
    )
    _create_table(
        'supplier_order_lines',
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('medication_id', sa.Integer(), nullable=True),
        sa.Column('label', sa.String(length=200), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], ['supplier_orders.id']),
        sa.ForeignKeyConstraint(['medication_id'], ['medications.id']),
    )
    _create_table(
        'expenses',
        sa.Column('label', sa.String(length=300), nullable=False),
        sa.Column('category', sa.String(length=100), nullable=True),
        sa.Column('amount', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
    )
    _create_table(
        'practitioner_leaves',
        sa.Column('practitioner_id', sa.Integer(), nullable=False),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('reason', sa.String(length=200), nullable=True),
        sa.ForeignKeyConstraint(['practitioner_id'], ['practitioners.id']),
    )


def downgrade() -> None:
    """Supprime les tables et colonnes ajoutées."""
    for table in (
        'practitioner_leaves', 'expenses', 'supplier_order_lines',
        'supplier_orders', 'suppliers', 'recurring_appointments',
        'vaccinations', 'prescription_templates', 'lab_requests',
        'admissions', 'actes',
    ):
        op.drop_table(table)
    op.drop_column('invoices', 'insurance_amount')
    op.drop_column('invoices', 'insurance_name')
    op.drop_column('medications', 'expiry_date')
