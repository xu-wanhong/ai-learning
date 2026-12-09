"""add password_hash to users

Revision ID: fa21bad8767d
Revises: 07526c299e4d
Create Date: 2026-11-29

⚠️ 手工审查过：删掉了 autogenerate 擅自加上的
   drop_index('idx_name') / drop_table('big') / drop_table('accounts')
   因为 big 和 accounts 不在 models.py 里，Alembic 误判为"应该删除"。
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "fa21bad8767d"
down_revision: Union[str, None] = "07526c299e4d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_hash", sa.String(length=100), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "password_hash")
