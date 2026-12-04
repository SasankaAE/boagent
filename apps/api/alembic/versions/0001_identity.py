"""Identity tables, forced RLS, and the currency-lock schema.

Revision ID: 0001_identity
Revises:
Create Date: 2026-12-04
"""

from alembic import op

revision = "0001_identity"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        create table users (
          id uuid primary key,
          email text not null,
          display_name text not null default '',
          timezone text not null default 'UTC',
          currency_code char(3),
          savings_target_percent smallint not null default 20,
          plan text not null default 'free',
          created_at timestamptz not null default now(),
          updated_at timestamptz not null default now(),
          constraint users_currency_code_check
            check (currency_code is null or currency_code in ('LKR', 'USD')),
          constraint users_savings_target_check
            check (savings_target_percent between 0 and 80),
          constraint users_plan_check check (plan in ('free', 'pro'))
        );

        create table categories (
          id bigint generated always as identity primary key,
          user_id uuid not null references users (id) on delete cascade,
          name text not null,
          kind text not null,
          is_discretionary boolean not null,
          archived_at timestamptz,
          constraint categories_kind_check check (kind in ('income', 'expense')),
          constraint categories_user_id_id_kind_key unique (user_id, id, kind),
          constraint categories_user_kind_name_key unique (user_id, kind, name)
        );
        create index categories_active_kind_idx
          on categories (user_id, kind)
          where archived_at is null;

        create function categories_kind_immutable() returns trigger
        language plpgsql as $$
        begin
          if new.kind is distinct from old.kind then
            raise exception 'category kind is immutable';
          end if;
          return new;
        end;
        $$;

        create trigger categories_kind_immutable
          before update on categories
          for each row execute function categories_kind_immutable();

        create function users_plan_guard() returns trigger
        language plpgsql as $$
        begin
          if tg_op = 'INSERT' then
            if new.plan is distinct from 'free' then
              raise exception 'plan is assigned by admin_set_plan';
            end if;
            return new;
          end if;
          if new.plan is distinct from old.plan
            and current_setting('app.admin_request', true) is distinct from 'on' then
            raise exception 'plan is assigned by admin_set_plan';
          end if;
          return new;
        end;
        $$;

        create trigger users_plan_guard
          before insert or update on users
          for each row execute function users_plan_guard();

        create table transactions (
          id bigint generated always as identity primary key,
          user_id uuid not null references users (id) on delete cascade,
          category_id bigint not null,
          kind text not null,
          amount_minor bigint not null,
          currency_code char(3) not null,
          occurred_on date not null,
          note text not null default '',
          created_at timestamptz not null default now(),
          updated_at timestamptz not null default now(),
          constraint transactions_kind_check check (kind in ('income', 'expense')),
          constraint transactions_amount_check
            check (amount_minor > 0 and amount_minor <= 100000000000),
          constraint transactions_currency_check
            check (currency_code in ('LKR', 'USD')),
          constraint transactions_note_check check (char_length(note) <= 500),
          constraint transactions_category_fkey
            foreign key (user_id, category_id, kind)
            references categories (user_id, id, kind)
            on delete no action
        );
        create index transactions_user_day_idx
          on transactions (user_id, occurred_on desc, id desc);

        create table budgets (
          id bigint generated always as identity primary key,
          user_id uuid not null references users (id) on delete cascade,
          category_id bigint not null,
          kind text not null default 'expense',
          currency_code char(3) not null,
          year smallint not null,
          month smallint not null,
          amount_minor bigint not null,
          constraint budgets_kind_check check (kind = 'expense'),
          constraint budgets_currency_check check (currency_code in ('LKR', 'USD')),
          constraint budgets_year_check check (year between 2000 and 2100),
          constraint budgets_month_check check (month between 1 and 12),
          constraint budgets_amount_check
            check (amount_minor >= 0 and amount_minor <= 100000000000),
          constraint budgets_user_category_month_key
            unique (user_id, category_id, year, month),
          constraint budgets_category_fkey
            foreign key (user_id, category_id, kind)
            references categories (user_id, id, kind)
            on delete no action
        );
        create index budgets_user_month_idx on budgets (user_id, year, month);

        create table savings_goals (
          id bigint generated always as identity primary key,
          user_id uuid not null references users (id) on delete cascade,
          name text not null,
          currency_code char(3) not null,
          target_amount_minor bigint not null,
          saved_amount_minor bigint not null default 0,
          target_date date,
          archived_at timestamptz,
          created_at timestamptz not null default now(),
          updated_at timestamptz not null default now(),
          constraint savings_goals_name_check check (char_length(name) between 1 and 80),
          constraint savings_goals_currency_check
            check (currency_code in ('LKR', 'USD')),
          constraint savings_goals_target_check check (target_amount_minor > 0),
          constraint savings_goals_saved_check check (saved_amount_minor >= 0)
        );
        create index savings_goals_active_idx
          on savings_goals (user_id)
          where archived_at is null;

        alter table users enable row level security;
        alter table users force row level security;
        alter table categories enable row level security;
        alter table categories force row level security;
        alter table transactions enable row level security;
        alter table transactions force row level security;
        alter table budgets enable row level security;
        alter table budgets force row level security;
        alter table savings_goals enable row level security;
        alter table savings_goals force row level security;

        create policy users_select on users for select
          using (id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy users_update on users for update
          using (id = nullif(current_setting('app.user_id', true), '')::uuid)
          with check (id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy users_delete on users for delete
          using (id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy users_insert on users for insert
          with check (id = nullif(current_setting('app.user_id', true), '')::uuid);

        create policy categories_select on categories for select
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy categories_update on categories for update
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy categories_delete on categories for delete
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy categories_insert on categories for insert
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

        create policy transactions_select on transactions for select
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy transactions_update on transactions for update
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy transactions_delete on transactions for delete
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy transactions_insert on transactions for insert
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

        create policy budgets_select on budgets for select
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy budgets_update on budgets for update
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy budgets_delete on budgets for delete
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy budgets_insert on budgets for insert
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

        create policy savings_goals_select on savings_goals for select
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy savings_goals_update on savings_goals for update
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid)
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy savings_goals_delete on savings_goals for delete
          using (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
        create policy savings_goals_insert on savings_goals for insert
          with check (user_id = nullif(current_setting('app.user_id', true), '')::uuid);

        grant usage on schema public to boagent_app;
        grant select, insert, delete on users to boagent_app;
        grant update (
          email, display_name, timezone, currency_code,
          savings_target_percent, created_at, updated_at
        ) on users to boagent_app;
        grant select, insert, update, delete on
          categories, transactions, budgets, savings_goals
          to boagent_app;
        grant usage, select on all sequences in schema public to boagent_app;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        drop table if exists savings_goals;
        drop table if exists budgets;
        drop table if exists transactions;
        drop table if exists categories;
        drop table if exists users;
        drop function if exists users_plan_guard();
        drop function if exists categories_kind_immutable();
        """
    )
