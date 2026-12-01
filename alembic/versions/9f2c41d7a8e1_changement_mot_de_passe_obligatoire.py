"""Ajout du changement de mot de passe obligatoire à la 1re connexion

Revision ID: 9f2c41d7a8e1
Revises: 8e40401c655b
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9f2c41d7a8e1'
down_revision: Union[str, Sequence[str], None] = '8e40401c655b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Ajoute users.must_change_password (faux par défaut)."""
    op.add_column(
        'users',
        sa.Column('must_change_password', sa.Boolean(), nullable=False,
                  server_default=sa.false()),
    )


def downgrade() -> None:
    """Retire users.must_change_password."""
    op.drop_column('users', 'must_change_password')
