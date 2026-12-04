"""Drop extra deletion-marker columns from databases that already applied an earlier draft.

Revision ID: 0004_deleted_account_id_only
Revises: 0003_deleted_accounts
Create Date: 2026-12-04
"""

from alembic import op

revision = "0004_deleted_account_id_only"
down_revision = "0003_deleted_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        alter table deleted_accounts drop column if exists email;
        alter table deleted_accounts drop column if exists deleted_at;

        drop policy if exists deleted_accounts_owner_read on deleted_accounts;
        create policy deleted_accounts_owner_read on deleted_accounts for select
          to boagent_owner
          using (true);
        """
    )


def downgrade() -> None:
    op.execute("drop policy if exists deleted_accounts_owner_read on deleted_accounts")
