# Boagent database schema

Postgres 16. Names are lowercase. Timestamps are `timestamptz`. Transaction days are `date`. Child primary keys are `bigint generated always as identity`. `users.id` is the Supabase subject UUID.

The identity migration creates these tables. Transaction, budget, and goal screens come in later slices. `admin_set_plan` is still the entitlements slice; until then a trigger rejects plan changes unless `app.admin_request` is `on`.

## Roles and RLS

`boagent_owner` is `NOSUPERUSER NOBYPASSRLS` and owns the tables. `boagent_app` is `NOSUPERUSER NOBYPASSRLS` and is the runtime role. RLS is enabled and forced on `users`, `categories`, `transactions`, `budgets`, and `savings_goals`.

Policies compare `user_id` (or `users.id`) with:

```sql
nullif(current_setting('app.user_id', true), '')::uuid
```

An empty or missing setting matches no rows.

## users

- `id uuid` primary key
- `email text` not null
- `display_name text` not null default `''`
- `timezone text` not null default `'UTC'`
- `currency_code char(3)` null until onboarding, check null or in (`LKR`, `USD`)
- `savings_target_percent smallint` not null default 20, check 0 through 80
- `plan text` not null default `'free'`, check in (`free`, `pro`)
- `created_at`, `updated_at` timestamptz not null

`boagent_app` cannot `UPDATE` `plan`.

## admin_set_plan

`admin_set_plan(target uuid, new_plan text)` is `SECURITY DEFINER`, `search_path` is `public`, and the owner is `boagent_owner`. Forced RLS still applies because the owner is not a superuser.

The function requires `app.admin_request` to be `on` and `new_plan` to be `free` or `pro`. It sets transaction-local `app.user_id` to the target, updates that user's plan, and raises if the update count is not 1.

```sql
revoke all on function admin_set_plan(uuid, text) from public;
revoke execute on function admin_set_plan(uuid, text) from public;
grant execute on function admin_set_plan(uuid, text) to boagent_app;
```

## categories

- `user_id uuid` not null references `users(id)` on delete cascade
- `name text`, `kind text` check in (`income`, `expense`), `is_discretionary boolean`
- `archived_at timestamptz` null
- unique `(user_id, id, kind)` and unique `(user_id, kind, name)`
- `kind` is immutable

Seed: income Salary and Other income. Expense Housing, Utilities, and Health are not discretionary. Food, Transport, Personal, and Other are discretionary.

## transactions

- `user_id` references `users(id)` on delete cascade
- `amount_minor bigint` check greater than 0
- `currency_code` check in (`LKR`, `USD`) and must equal the user's currency
- foreign key `(user_id, category_id, kind)` references `categories (user_id, id, kind)` on delete no action
- index `(user_id, occurred_on desc, id desc)`

## budgets

- `user_id` references `users(id)` on delete cascade
- `kind` check equals `expense`
- `currency_code` check in (`LKR`, `USD`)
- unique `(user_id, category_id, year, month)`
- foreign key `(user_id, category_id, kind)` references `categories (user_id, id, kind)` on delete no action

`ON DELETE NO ACTION` is explicit. It is not `RESTRICT`. A direct delete of a referenced category fails. Deleting the user still cascades, because `NO ACTION` checks the category reference after the statement removes the dependent transaction and budget rows.

## savings_goals

- `user_id` references `users(id)` on delete cascade
- `currency_code` check in (`LKR`, `USD`)
- `target_amount_minor` greater than 0, `saved_amount_minor` at least 0

Creating a transaction, budget, or goal locks `users.currency_code`.

Dashboard totals, reports, and recommendations are computed. Category names are not copied onto child rows.
