"""allow_pro_studio_plan

Revision ID: 3f73389d364c
Revises: 0ab8cc39d743
Create Date: 2026-12-28 00:26:37.816194

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '3f73389d364c'
down_revision: Union[str, Sequence[str], None] = '0ab8cc39d743'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f('ck_users_plan_allowed'), 'users', type_='check')
    op.create_check_constraint(
        op.f('ck_users_plan_allowed'),
        'users',
        "plan IN ('Free', 'Pro', 'Studio', 'Pro Studio')",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_users_plan_allowed'), 'users', type_='check')
    op.create_check_constraint(
        op.f('ck_users_plan_allowed'),
        'users',
        "plan IN ('Free', 'Pro', 'Studio')",
    )
