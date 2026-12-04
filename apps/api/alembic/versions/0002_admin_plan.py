"""Security-definer plan changes for the non-superuser owner.

Revision ID: 0002_admin_plan
Revises: 0001_identity
Create Date: 2026-12-04
"""

from alembic import op

revision = "0002_admin_plan"
down_revision = "0001_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        create function admin_set_plan(target uuid, new_plan text)
        returns void
        language plpgsql
        security definer
        set search_path = public
        as $$
        declare
          updated_count integer;
        begin
          if current_setting('app.admin_request', true) is distinct from 'on' then
            raise exception 'plan is assigned by admin_set_plan';
          end if;
          if new_plan is distinct from 'free' and new_plan is distinct from 'pro' then
            raise exception 'plan must be free or pro';
          end if;
          perform set_config('app.user_id', target::text, true);
          update users set plan = new_plan, updated_at = now() where id = target;
          get diagnostics updated_count = row_count;
          if updated_count is distinct from 1 then
            raise exception 'user not found';
          end if;
        end;
        $$;

        revoke all on function admin_set_plan(uuid, text) from public;
        revoke execute on function admin_set_plan(uuid, text) from public;
        grant execute on function admin_set_plan(uuid, text) to boagent_app;
        """
    )


def downgrade() -> None:
    op.execute("drop function if exists admin_set_plan(uuid, text)")
