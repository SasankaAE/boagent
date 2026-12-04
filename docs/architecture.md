# Boagent architecture

Modular monolith. The browser talks to Supabase for authentication and to the FastAPI API for money. Render Postgres is the system of record. Supabase is not the ledger database.

```mermaid
flowchart LR
  browser[NextjsOnVercel]
  supabase[SupabaseAuth]
  api[FastAPIOnRender]
  db[RenderPostgres]
  browser -->|sign in and password reset| supabase
  browser -->|Bearer access token| api
  api -->|JWKS plus one-time user lookup| supabase
  api -->|SQLAlchemy user scoped| db
```

## Layout

- `apps/web` — Next.js, TypeScript, Tailwind, shadcn/ui
- `apps/api` — FastAPI
- `docs` — product, architecture, schema, tests, deployment
- `docker-compose.yml` — local Postgres 16

Slice 1 contains health, settings, and the money helpers. Business routes start in later slices.

## Backend boundaries

- `app/main.py` — HTTP and CORS. No money math in routers.
- `app/money.py` — minor units, toward-zero division, currency scales, surplus minimums.
- `app/settings.py` — environment configuration.
- Later slices add routers, services, repositories, models, optimization, and auth. Optimization stays free of database imports.

## Auth

The API accepts Supabase access tokens signed with asymmetric JWKS keys only. It checks issuer `{SUPABASE_URL}/auth/v1`, audience `authenticated`, and `exp`. `HS256` and `none` are rejected. Email must be confirmed before the first local user row.

The browser holds `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`. The API holds `SUPABASE_SECRET_KEY`, used only to delete the Auth user after local account deletion. The old anon and service-role env names are not used.

`app.user_id` is set in SQLAlchemy `after_begin` on every transaction. The hook clears session-level leftovers, then sets a transaction-local value. RLS policies use `nullif(current_setting('app.user_id', true), '')::uuid`.

## Roles

`boagent_owner` owns the tables and `admin_set_plan`. It is `NOSUPERUSER` and `NOBYPASSRLS`. `boagent_app` is the API role, with the same restrictions. `EXECUTE` on `admin_set_plan` is revoked from `PUBLIC` and granted only to `boagent_app`. Database tests use these two roles, not a superuser.

`admin_set_plan` runs as the non-superuser owner under forced RLS. It sets `app.user_id` to the target, updates that row, and raises unless exactly one row changed.

## API

Prefix for later routes: `/api/v1`. Health is `/health` and does not require auth. The client never sends `user_id`.
