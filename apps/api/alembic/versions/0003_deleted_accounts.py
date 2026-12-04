"""Remember a deleted account id so a failed Auth delete can be retried.

Revision ID: 0003_deleted_accounts
Revises: 0002_admin_plan
Create Date: 2026-12-04
"""

from alembic import op

revision = "0003_deleted_accounts"
down_revision = "0002_admin_plan"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        create table deleted_accounts (
          id uuid primary key
        );

        alter table deleted_accounts enable row level security;
        alter table deleted_accounts force row level security;

        create policy deleted_accounts_select on deleted_accounts for select
          to boagent_app
          using (id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy deleted_accounts_insert on deleted_accounts for insert
          to boagent_app
          with check (id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy deleted_accounts_owner_read on deleted_accounts for select
          to boagent_owner
          using (true);

        grant select, insert on deleted_accounts to boagent_app;
        """
    )


def downgrade() -> None:
    op.execute("drop table if exists deleted_accounts")
