"""integration secret and polling state

The old secret_hash column held an irreversible hash, which could never be used to authenticate, so it is
replaced by an encrypted credential. Integrations saved with a credential need it entered again.

Revision ID: a4d1c7e09b52
Revises: 73fb86fcfcb7
Create Date: 2026-12-21
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = 'a4d1c7e09b52'
down_revision = '73fb86fcfcb7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('integrations') as t:
        t.add_column(sa.Column('secret_encrypted', sa.Text(), nullable=True))
        t.add_column(sa.Column('state', sa.JSON(), nullable=True))
        t.drop_column('secret_hash')


def downgrade() -> None:
    with op.batch_alter_table('integrations') as t:
        t.add_column(sa.Column('secret_hash', sa.String(length=128), nullable=True))
        t.drop_column('state')
        t.drop_column('secret_encrypted')
