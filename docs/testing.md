# Boagent testing strategy

Slice 1 runs unit tests for money and health, frontend tests for amount formatting, and typecheck for both apps. Later slices add the database cases below. Those database tests connect as `boagent_owner` or `boagent_app`. Neither role is a superuser.

## Backend

- Money: zero income, 100/300 = 3333 basis points, -1/3 = -3333, -10000/10000 = -10000, LKR surplus minimum 100000, USD surplus minimum 1000. Floats are rejected.
- Health: `GET /health` returns `{"status": "ok"}`.
- RLS: reused pooled connection, a query after commit, and a cleared session-level `app.user_id`.
- Composite keys reject a category owned by someone else, an income budget, and a mismatched transaction kind.
- Account deletion of a user who has transactions and budgets removes those rows.
- Deleting a category that a transaction or budget still references fails and leaves the rows in place.
- `admin_set_plan` is called as `boagent_app` while `boagent_owner` owns the function. A missing target raises. `PUBLIC` cannot execute it.
- Free report and dashboard return one recommendation. Pro returns the full list. `?all=true` does not change the Free payload.
- Alembic upgrade on an empty database, then a dump/restore that preserves row counts, both roles, forced RLS, and `ON DELETE NO ACTION`.

## Frontend

- Vitest covers `LKR 1,000.00`, `USD 10.00`, and a negative amount.
- Later slices add the Colombo currency suggestion, plan-gated UI, and the API client test that a token is sent and `user_id` is not.

## Done for a slice

- `pytest` in `apps/api`
- `npm test` in `apps/web`
- Typecheck both apps
- A browser or server check when the slice has a page or a route

Green unit tests are not a production-ready claim.
