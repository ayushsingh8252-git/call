"""either AI provider can unblock a waiting workflow

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def _rename(old: str, new: str) -> None:
    op.execute(f"""update agent_runs set data = jsonb_set(data, '{{missing}}', '"{new}"') where data->>'missing' = '{old}'""")


def upgrade() -> None:
    _rename("gemini", "ai")


def downgrade() -> None:
    _rename("ai", "gemini")
