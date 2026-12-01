"""Comptes avec e-mail : e-mail unique sans tenir compte de la casse.

La colonne « email » existe déjà (création initiale) : cette migration
ajoute seulement l'unicité, insensible à la casse (index unique sur
lower(email) ; les e-mails vides, NULL, ne sont jamais en double).
Les e-mails existants sont d'abord normalisés (espaces, minuscules).

Révision : 09b1c2d3e4f5
Révision précédente : 07a8b9c0d1e2
"""

import sqlalchemy as sa
from alembic import op

revision = "09b1c2d3e4f5"
down_revision = "07a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE users SET email = lower(trim(email)) "
        "WHERE email IS NOT NULL AND trim(email) != ''"
    )
    op.execute(
        "UPDATE users SET email = NULL "
        "WHERE email IS NOT NULL AND trim(email) = ''"
    )
    op.create_index(
        "uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_users_email_lower", table_name="users")
