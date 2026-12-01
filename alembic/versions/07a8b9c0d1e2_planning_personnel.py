"""Planning du personnel : horaires, tâches du jour, congés / absences.

Trois nouvelles tables, aucune donnée existante modifiée ni supprimée :
- work_schedules : une ligne par (utilisateur, jour de semaine) avec les
  heures d'arrivée / de départ, ou jour de repos.
- staff_tasks : tâche attribuée à un employé pour un jour précis, faite ou
  à faire.
- staff_leaves : congé ou absence d'un employé (tous rôles, médecins
  compris) ; un médecin en congé est indisponible pour les rendez-vous.

Révision : 07a8b9c0d1e2
Révision précédente : f6a7b8c9d0e1
"""

import sqlalchemy as sa
from alembic import op

revision = "07a8b9c0d1e2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "work_schedules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(5), nullable=True),
        sa.Column("end_time", sa.String(5), nullable=True),
        sa.Column("is_off", sa.Boolean(), nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id", "weekday", name="uq_work_schedules_user_day"),
    )
    op.create_table(
        "staff_tasks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("assigned_to_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="a_faire"),
        sa.Column("done_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "staff_leaves",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="conge"),
        sa.Column("reason", sa.String(200), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("staff_leaves")
    op.drop_table("staff_tasks")
    op.drop_table("work_schedules")
